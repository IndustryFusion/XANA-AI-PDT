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

import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { paneOf, SYSTEM_PANES } from '../../src/features/system/System'
import { renderApp, renderAppWith, signInMock } from '../helpers'

const open = (path = '/system', controls = {}) => renderApp({ path, controls: { authEnabled: false, ...controls } })
const openAs = (path, controls) => renderAppWith(signInMock, { path, controls: { authEnabled: true, ...controls } })
const tab = (name) => screen.findByRole('tab', { name })
const selected = () => screen.getAllByRole('tab').find((t) => t.getAttribute('aria-selected') === 'true').textContent

// What each pane shows, by a region of it.
const REGIONS = {
  health: ['Dependency health'],
  access: ['Session', 'Your access'],
  configuration: ['Service settings', 'Allowed contexts'],
  logs: ['Bulk deletions'],
  documents: ['Documents (RAG)'],
}

describe('System panes', () => {
  test('five panes in a keyboard-navigable tab list, Health first', async () => {
    open()
    const list = await screen.findByRole('tablist', { name: 'System panes' })
    expect(within(list).getAllByRole('tab').map((t) => t.textContent)).toEqual(['Health', 'Access', 'Configuration', 'Logs', 'Documents (RAG)'])
    expect(selected()).toBe('Health')
    expect(SYSTEM_PANES.map((p) => p.id)).toEqual(Object.keys(REGIONS))
  })

  test.each(Object.entries(REGIONS))('#%s opens its pane, and only its sections', async (id, regions) => {
    open(`/system#${id}`)
    for (const name of regions) expect(await screen.findByRole('region', { name })).toBeVisible()
    const others = Object.entries(REGIONS).filter(([other]) => other !== id).flatMap(([, names]) => names)
    for (const name of others) expect(screen.queryByRole('region', { name })).not.toBeInTheDocument()
    expect(screen.getByRole('tabpanel')).toHaveAttribute('aria-labelledby', (await tab(SYSTEM_PANES.find((p) => p.id === id).label)).id)
  })

  test('choosing a pane puts its name in the address; back returns to the one before', async () => {
    const user = userEvent.setup()
    open()
    await user.click(await tab('Logs'))
    expect(window.location.hash).toBe('#logs')
    expect(await screen.findByRole('region', { name: 'Bulk deletions' })).toBeVisible()
    await user.click(await tab('Documents (RAG)'))
    expect(window.location.hash).toBe('#documents')
    await act(async () => {
      window.history.back()
      await new Promise((resolve) => window.addEventListener('popstate', resolve, { once: true }))
    })
    expect(window.location.hash).toBe('#logs')
    expect(selected()).toBe('Logs')
  })

  test('arrow keys, Home and End move between the panes and update the address', async () => {
    const user = userEvent.setup()
    open('/system#access')
    ;(await tab('Access')).focus()
    await user.keyboard('{ArrowRight}')
    expect(selected()).toBe('Configuration')
    expect(document.activeElement).toBe(await tab('Configuration'))
    expect(window.location.hash).toBe('#configuration')
    await user.keyboard('{End}')
    expect(window.location.hash).toBe('#documents')
    await user.keyboard('{ArrowRight}')
    expect(selected()).toBe('Health')
    await user.keyboard('{ArrowLeft}{Home}')
    expect(selected()).toBe('Health')
  })

  test('an unknown pane name shows Health', () => {
    expect(paneOf('#nope')).toBe('health')
    expect(paneOf('')).toBe('health')
    expect(paneOf('#Documents')).toBe('documents')
    expect(paneOf('#manuals')).toBe('documents') // the address it had before
  })
})

describe('System panes keep the role rules', () => {
  test('a reader sees the manuals without the controls that change them', async () => {
    openAs('/system#documents', { noWriteRole: true, users: { notTenantAdmin: true } })
    const manuals = await screen.findByRole('region', { name: 'Documents (RAG)' })
    expect(await within(manuals).findByRole('button', { name: 'Run test query' })).toBeVisible()
    expect(within(manuals).queryByRole('group', { name: 'Add documents' })).not.toBeInTheDocument()
  })

  test('without a factory role or the tenant role the Manuals pane says so', async () => {
    openAs('/system#documents', { noReadRole: true, users: { notTenantAdmin: true } })
    const manuals = await screen.findByRole('region', { name: 'Documents (RAG)' })
    expect(within(manuals).getByText(/You may not see the documents \(RAG\)/)).toBeVisible()
  })

  test('without the admin role the allowed contexts in Configuration are read-only', async () => {
    openAs('/system#configuration', { contextAdmin: false })
    const contexts = await screen.findByRole('region', { name: 'Allowed contexts' })
    expect(await within(contexts).findByText(/Only an operator with Factory-Admin on client scorpio can change this list/)).toBeVisible()
    expect(within(contexts).queryByRole('form', { name: 'Allow a context' })).not.toBeInTheDocument()
  })

  test('Access shows the missing read role of the operator', async () => {
    openAs('/system#access', { noReadRole: true })
    const access = await screen.findByRole('region', { name: 'Your access' })
    await within(access).findByRole('table')
    const read = access.querySelector('[data-access="broker_read"]')
    expect(within(read).getByText('No access (role missing)')).toBeVisible()
  })
})
