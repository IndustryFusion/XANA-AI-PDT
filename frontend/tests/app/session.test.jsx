//
// Copyright (c) 2026 IndustryFusion Foundation
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//   http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.
//

import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, vi } from 'vitest'
import SignInScreen, { SIGN_IN_ERRORS } from '../../src/app/SignInScreen'
import { navigation } from '../../src/app/navigation'
import { writeControls } from '../../src/data/sources/mock/controls'
import { renderApp } from '../helpers'

const signInButton = () => screen.findByRole('button', { name: 'Sign in' })

async function signIn(user) {
  await user.click(await signInButton())
}

beforeEach(() => window.sessionStorage.clear())
afterEach(() => vi.restoreAllMocks())

test('without a session the sign-in screen is shown and names the provider', async () => {
  renderApp({ path: '/alerts' })
  expect(await screen.findByRole('heading', { name: 'XANA AI PDT' })).toBeVisible()
  expect(screen.getByText('Sign in with Mock identity provider')).toBeVisible()
  expect(screen.queryByRole('navigation', { name: 'Main' })).not.toBeInTheDocument()
})

test('the sign-in screen asks for no password: one button, no form fields, no link', async () => {
  renderApp({ path: '/alerts' })
  const screenOf = within((await signInButton()).closest('main'))
  expect(screenOf.queryAllByRole('textbox')).toHaveLength(0)
  expect(screenOf.getByRole('button')).toHaveAccessibleName('Sign in')
  expect(screenOf.queryByLabelText('Password')).not.toBeInTheDocument()
  expect(screenOf.queryByRole('link')).not.toBeInTheDocument()
})

test('signing in opens the requested screen (the mock signs in in place)', async () => {
  const user = userEvent.setup()
  const assign = vi.spyOn(navigation, 'assign').mockImplementation(() => {})
  renderApp({ path: '/alerts' })
  await signIn(user)
  expect(await screen.findByRole('heading', { name: 'Alerts', level: 1 })).toBeVisible()
  expect(window.location.pathname).toBe('/alerts')
  expect(assign).not.toHaveBeenCalled()
})

test.each(Object.entries(SIGN_IN_ERRORS))('a failed sign-in (%s) says why, and the address forgets it', async (kind, message) => {
  renderApp({ path: `/alerts?status=open&signin_error=${kind}#top` })
  expect(await screen.findByRole('alert')).toHaveTextContent(message)
  expect(await signInButton()).toBeVisible()
  expect(`${window.location.pathname}${window.location.search}${window.location.hash}`).toBe('/alerts?status=open#top')
})

test('an unknown reason is shown as a failed sign-in, never as the address had it', async () => {
  renderApp({ path: '/?signin_error=%3Cb%3Ehacked%3C%2Fb%3E' })
  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent(SIGN_IN_ERRORS.failed)
  expect(alert).not.toHaveTextContent('hacked')
  expect(window.location.search).toBe('')
})

test('the message of a failed sign-in goes once the operator signs in', async () => {
  const user = userEvent.setup()
  renderApp({ path: '/alerts?signin_error=state' })
  await screen.findByRole('alert')
  await signIn(user)
  expect(await screen.findByRole('heading', { name: 'Alerts', level: 1 })).toBeVisible()
  expect(screen.queryByText(SIGN_IN_ERRORS.state)).not.toBeInTheDocument()
})

test('a sign-in that cannot start says the identity provider could not be reached', async () => {
  const user = userEvent.setup()
  renderApp()
  await signInButton()
  writeControls({ failure: { session: 'unavailable' } })
  await signIn(user)
  expect(await screen.findByRole('alert')).toHaveTextContent(SIGN_IN_ERRORS.unavailable)
  expect(await signInButton()).toBeEnabled()
})

test('the button leaves for the address the source names, and stays busy meanwhile', async () => {
  const user = userEvent.setup()
  const onSignIn = vi.fn(() => new Promise(() => {}))
  render(<SignInScreen provider="Keycloak" onSignIn={onSignIn} />)
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
  expect(onSignIn).toHaveBeenCalledTimes(1)
  expect(screen.getByRole('button', { name: 'Signing in…' })).toBeDisabled()
})

test('with authentication disabled the application opens directly', async () => {
  renderApp({ controls: { authEnabled: false } })
  expect(await screen.findByRole('heading', { name: 'Dashboard' })).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Sign out' })).not.toBeInTheDocument()
})

test('an expired session returns to sign-in and then to the same screen', async () => {
  const user = userEvent.setup()
  renderApp({ path: '/dataspace', sessionCheckMs: 50 })
  await signInButton()
  await signIn(user)
  expect(await screen.findByRole('heading', { name: 'Dataspace', level: 1 })).toBeVisible()

  writeControls({ sessionRevision: 1 })
  await act(() => new Promise((r) => setTimeout(r, 120)))
  expect(await signInButton()).toBeVisible()

  await signIn(user)
  expect(await screen.findByRole('heading', { name: 'Dataspace', level: 1 })).toBeVisible()
  expect(window.location.pathname).toBe('/dataspace')
})

test('signing out ends the session and shows the sign-in screen, which says so', async () => {
  const user = userEvent.setup()
  const assign = vi.spyOn(navigation, 'assign').mockImplementation(() => {})
  renderApp()
  await signIn(user)
  await user.click(await screen.findByRole('button', { name: /account and factory details/ }))
  await user.click(screen.getByRole('button', { name: 'Sign out' }))
  expect(await signInButton()).toBeVisible()
  expect(screen.getByText('You signed out.')).toHaveAttribute('role', 'status')
  expect(assign).not.toHaveBeenCalled() // the mock has no end-session page
})

test('signing out forgets what the data explorer kept, so the next operator starts afresh', async () => {
  const user = userEvent.setup()
  renderApp({ path: '/explorer?type=Machine' })
  await signInButton()
  await signIn(user)
  expect(await screen.findByRole('button', { name: 'Press brake 01' })).toBeVisible()
  await user.click(screen.getByRole('link', { name: 'Alerts' }))
  expect(screen.getByRole('link', { name: 'Data explorer' })).toHaveAttribute('href', '/explorer?type=Machine')
  await user.click(await screen.findByRole('button', { name: /account and factory details/ }))
  await user.click(screen.getByRole('button', { name: 'Sign out' }))
  await signInButton()
  await signIn(user)
  expect(await screen.findByRole('link', { name: 'Data explorer' })).toHaveAttribute('href', '/explorer')
  await user.click(screen.getByRole('link', { name: 'Data explorer' }))
  expect(await screen.findByText('No query yet.')).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Press brake 01' })).not.toBeInTheDocument()
})

test('a session service that cannot be reached at start offers retry', async () => {
  const user = userEvent.setup()
  renderApp({ controls: { failure: { session: 'unavailable' } } })
  expect(await screen.findByRole('alert')).toHaveTextContent('Cannot check your session')
  writeControls({ failure: {} })
  await user.click(screen.getByRole('button', { name: 'Retry' }))
  expect(await signInButton()).toBeVisible()
})

test('a failed sign-out says so and keeps the session, and it can be tried again', async () => {
  const user = userEvent.setup()
  renderApp()
  await signInButton()
  await signIn(user)
  await user.click(await screen.findByRole('button', { name: /account and factory details/ }))
  writeControls({ failure: { session: 'unavailable' } })
  await user.click(screen.getByRole('button', { name: 'Sign out' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Could not sign out')
  expect(screen.queryByRole('button', { name: 'Sign in' })).not.toBeInTheDocument()

  writeControls({ failure: {} })
  await user.click(screen.getByRole('button', { name: 'Sign out' }))
  expect(await signInButton()).toBeVisible()
})

