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
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { users } from '../../src/data'
import { writeControls } from '../../src/data/sources/mock/controls'
import { NO_DATABASE, PROVIDER_DOWN, SESSIONS_LEFT } from '../../src/data/sources/mock/usersArea'
import { PasswordHandover } from '../../src/features/users/UserDialogs'
import { SEARCH_DELAY_MS } from '../../src/features/users/Users'
import { actionText, noRightText, notConfiguredText, setsText } from '../../src/features/users/roleSets'
import { renderApp, renderAppWith, signInMock } from '../helpers'

/** The app at `path`, signed in as the mock's operator, a tenant superuser unless the controls say otherwise. */
const openAs = (path = '/users', controls = {}) => renderAppWith(signInMock, { path, controls: { authEnabled: true, ...controls } })

const list = () => screen.findByRole('region', { name: 'Users of this factory' })
const row = async (username) => {
  await list()
  return within(await screen.findByRole('table', { name: 'Users with their state and role sets' })).findByRole('row', { name: new RegExp(`^${username.replace('.', '\\.')}\\b`) })
}
const record = () => screen.findByRole('region', { name: 'Record of user management' })

async function createAnna(user, { roleSets = ['Factory-Reader'] } = {}) {
  await user.click(await screen.findByRole('button', { name: 'New user…' }))
  const dialog = await screen.findByRole('dialog', { name: 'New user' })
  await user.type(within(dialog).getByLabelText(/^Username/), 'anna')
  await user.type(within(dialog).getByLabelText(/^First name/), 'Anna')
  await user.type(within(dialog).getByLabelText(/^Last name/), 'Berg')
  await user.type(within(dialog).getByLabelText(/^E-mail/), 'anna@example.org')
  for (const name of roleSets) await user.click(within(dialog).getByRole('checkbox', { name: new RegExp(`^${name}`) }))
  await user.click(within(dialog).getByRole('button', { name: 'Create user' }))
  return screen.findByRole('dialog', { name: 'User created' })
}

describe('main navigation: Users', () => {
  test('a tenant superuser selects Users and the Users area is shown at /users', async () => {
    const user = userEvent.setup()
    openAs('/')
    const nav = await screen.findByRole('navigation', { name: 'Main' })
    const entry = await within(nav).findByRole('link', { name: 'Users' })
    expect(entry).toHaveAttribute('href', '/users')
    await user.click(entry)
    expect(window.location.pathname).toBe('/users')
    expect(await screen.findByRole('heading', { level: 1, name: 'Users' })).toBeVisible()
    expect(within(nav).getByRole('link', { name: 'Users' })).toHaveAttribute('aria-current', 'page')
  })

  test.each([
    ['not a tenant superuser', { authEnabled: true, users: { notTenantAdmin: true } }],
    ['sign-in off', { authEnabled: false }],
  ])('no Users entry when %s', async (_name, controls) => {
    openAs('/', controls)
    const nav = await screen.findByRole('navigation', { name: 'Main' })
    expect(await within(nav).findByRole('link', { name: 'System' })).toBeVisible()
    expect(within(nav).queryByRole('link', { name: 'Users' })).not.toBeInTheDocument()
  })
})

describe('Users area', () => {
  test('the list: role sets, a disabled user, tenant superusers marked', async () => {
    openAs()
    expect(within(await row('john.smith')).getByText('Factory-Reader')).toBeVisible()
    const lena = await row('lena.weber')
    expect(within(lena).getByText('Disabled')).toBeVisible()
    expect(within(lena).getByText('Factory-Reader')).toBeVisible()
    expect(within(await row('installer')).getByText('Tenant superuser')).toBeVisible()
    expect(within(await row('tom.berg')).getByText('Password change pending')).toBeVisible()
    expect(within(await row('tom.berg')).getByText('No role sets')).toBeVisible()
    expect(within(await row('john.smith')).getByText('Enabled')).toBeVisible()
  })

  test('search: only matching users are listed', async () => {
    const user = userEvent.setup()
    openAs()
    await row('installer')
    await user.type(screen.getByRole('searchbox', { name: 'Search users' }), 'smith')
    await waitFor(() => expect(screen.queryByRole('row', { name: /^installer\b/ })).not.toBeInTheDocument())
    const names = within(screen.getByRole('table', { name: /Users with/ })).getAllByRole('rowheader').map((h) => h.textContent)
    expect(names).toEqual(['john.smith', 'mary.smith'])
    await user.clear(screen.getByRole('searchbox', { name: 'Search users' }))
    await user.type(screen.getByRole('searchbox', { name: 'Search users' }), 'nobody{Enter}')
    expect(await screen.findByText('No user matches.')).toBeVisible()
  })

  // #213: the search's pause, started when the area opened, set the first page again once it ran out,
  // so a page chosen before took the user back. Only a changed search starts from the first page.
  test('a page chosen before the search pause runs out stays, and a changed search starts from the first page', async () => {
    const user = userEvent.setup()
    openAs()
    await row('installer')
    await user.click(screen.getByRole('button', { name: 'Next page' }))
    expect(await screen.findByText('Users 26–31 of 31')).toBeVisible()
    await act(() => new Promise((resolve) => setTimeout(resolve, SEARCH_DELAY_MS + 200)))
    expect(screen.getByText('Users 26–31 of 31')).toBeVisible()
    await user.type(screen.getByRole('searchbox', { name: 'Search users' }), 'worker')
    // the changed search starts from the first page: here the matches fit on it
    await waitFor(() => expect(screen.queryByText('Users 26–31 of 31')).not.toBeInTheDocument(), { timeout: SEARCH_DELAY_MS + 2000 })
    const table = screen.getByRole('table', { name: 'Users with their state and role sets' })
    const names = within(table).getAllByRole('rowheader').map((h) => h.textContent)
    expect(names.length).toBeGreaterThan(0)
    expect(names.every((n) => n.includes('worker'))).toBe(true)
  })

  test('more than a page: the list offers the next page and back', async () => {
    const user = userEvent.setup()
    openAs()
    await row('installer')
    const paging = screen.getByRole('navigation', { name: 'Pages of users' })
    expect(within(paging).getByText('Users 1–25 of 31')).toBeVisible()
    expect(within(paging).getByRole('button', { name: 'Previous page' })).toBeDisabled()
    await user.click(within(paging).getByRole('button', { name: 'Next page' }))
    // The list renders again as the page arrives: each check waits for the settled list, not a replaced node.
    await waitFor(() => expect(screen.getByText('Users 26–31 of 31')).toBeVisible())
    expect(screen.getByRole('button', { name: 'Next page' })).toBeDisabled()
    await waitFor(() => {
      const table = screen.getByRole('table', { name: 'Users with their state and role sets' })
      expect(within(table).getByRole('row', { name: /^worker-24\b/ })).toBeVisible()
    })
    await user.click(screen.getByRole('button', { name: 'Previous page' }))
    await waitFor(() => expect(screen.getByText('Users 1–25 of 31')).toBeVisible())
  })

  test('without Tenant-Admin: no user is listed, and it says which role may', async () => {
    openAs('/users', { users: { notTenantAdmin: true } })
    expect(await screen.findByText('Only an operator with the realm role Tenant-Admin can manage users.')).toBeVisible()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'New user…' })).not.toBeInTheDocument()
  })

  test('sign-in off: the same note, nothing listed', async () => {
    renderApp({ path: '/users', controls: { authEnabled: false } })
    expect(await screen.findByText(/^Only an operator with the realm role Tenant-Admin/)).toBeVisible()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })

  test('not configured: says why, shows no list and offers nothing to change', async () => {
    openAs('/users', { users: { notConfigured: true } })
    expect(await screen.findByText('User management is not configured: the user management client is not set up.')).toBeVisible()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'New user…' })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Record of user management' })).not.toBeInTheDocument()
  })

  test('the list cannot be read: the error, with a retry', async () => {
    openAs('/users', { failure: { users: 'unavailable' } })
    expect(await screen.findByText('Could not load the users')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeVisible()
  })

  test('role sets: partial names what is missing; each set is described with its roles', async () => {
    openAs()
    const mary = await row('mary.smith')
    expect(within(mary).getByText('(partial)')).toBeVisible()
    expect(within(mary).getByText(/missing: Factory-Admin on fuseki/)).toBeVisible()
    expect(within(mary).getByText(/missing: Factory-Admin on fuseki/).closest('li')).toHaveAttribute('title', 'Factory-Admin on scorpio, Factory-Admin on fuseki')
    const legend = screen.getByRole('region', { name: 'Role sets' })
    expect(within(legend).getByText('Factory-Reader on scorpio, Factory-Reader on fuseki')).toBeVisible()
    expect(within(legend).getByText('realm role kms-admin')).toBeVisible()
  })

  test('tenant superusers, the signed-in one included, have no controls', async () => {
    openAs()
    for (const username of ['operator', 'installer']) {
      const own = await row(username)
      expect(within(own).getByText('Tenant superusers are managed by the installer.')).toBeVisible()
      expect(within(own).queryByRole('button')).not.toBeInTheDocument()
    }
    expect(within(await row('john.smith')).getAllByRole('button').map((b) => b.textContent)).toEqual([
      'Roles… (john.smith)', 'Disable (john.smith)', 'Reset password… (john.smith)', 'Delete… (john.smith)',
    ])
  })

  test('a user the backend lists as read-only, such as a realm administrator, has no controls', async () => {
    const listUsers = users.listUsers
    vi.spyOn(users, 'listUsers').mockImplementation(async (...args) => {
      const answer = await listUsers(...args)
      return { ...answer, users: answer.users.map((u) => (u.username === 'john.smith' ? { ...u, readOnly: true } : u)) }
    })
    openAs()
    const theirs = await row('john.smith')
    expect(within(theirs).getByText('Managed by the installer.')).toBeVisible()
    expect(within(theirs).queryByRole('button')).not.toBeInTheDocument()
    expect(within(await row('mary.smith')).getAllByRole('button')).toHaveLength(4)
  })
})

describe('create a user', () => {
  test('created: the temporary password once, with Copy and the note; the list shows the new user', async () => {
    const user = userEvent.setup()
    openAs()
    const done = await createAnna(user)
    const password = within(done).getByTestId('temporary-password').textContent
    expect(password).toMatch(/^[A-Za-z0-9]{20}$/)
    expect(within(done).getByText('anna signs in with this temporary password and sets a new password at their first sign-in.')).toBeVisible()
    expect(within(done).queryByRole('link')).not.toBeInTheDocument()
    await user.click(within(done).getByRole('button', { name: 'Copy' }))
    expect(await within(done).findByText('Copied to the clipboard.')).toBeVisible()
    expect(await navigator.clipboard.readText()).toBe(password)
    const anna = await row('anna')
    expect(within(anna).getByText('Factory-Reader')).toBeInTheDocument()
    expect(within(anna).getByText('Password change pending')).toBeInTheDocument()

    await user.click(within(done).getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.queryByText(password)).not.toBeInTheDocument()
    expect(document.body.textContent).not.toContain(password)
  })

  test('the copy fails: says how to copy by hand', async () => {
    const user = userEvent.setup()
    openAs()
    const done = await createAnna(user)
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValueOnce(new Error('denied'))
    await user.click(within(done).getByRole('button', { name: 'Copy' }))
    expect(await within(done).findByText(/Could not copy/)).toBeVisible()
  })

  test('a field empty: the form is not sent and names the e-mail as required', async () => {
    const user = userEvent.setup()
    openAs()
    await user.click(await screen.findByRole('button', { name: 'New user…' }))
    const dialog = await screen.findByRole('dialog', { name: 'New user' })
    await user.type(within(dialog).getByLabelText(/^Username/), 'anna')
    await user.type(within(dialog).getByLabelText(/^First name/), 'Anna')
    await user.type(within(dialog).getByLabelText(/^Last name/), 'Berg')
    await user.click(within(dialog).getByRole('button', { name: 'Create user' }))
    const email = within(dialog).getByLabelText(/^E-mail/)
    expect(email).toHaveAttribute('aria-invalid', 'true')
    expect(email).toHaveAccessibleDescription('The e-mail is required.')
    expect(email).toHaveFocus()
    expect(screen.getByRole('dialog', { name: 'New user' })).toBeVisible()
    expect((await users.listUserActions()).actions).toEqual([])
    await user.type(email, 'a')
    expect(email).not.toHaveAttribute('aria-invalid')
  })

  test('every field empty: each is named', async () => {
    const user = userEvent.setup()
    openAs()
    await user.click(await screen.findByRole('button', { name: 'New user…' }))
    const dialog = await screen.findByRole('dialog', { name: 'New user' })
    await user.click(within(dialog).getByRole('button', { name: 'Create user' }))
    for (const text of ['The username is required.', 'The first name is required.', 'The last name is required.', 'The e-mail is required.']) {
      expect(within(dialog).getByText(text)).toBeVisible()
    }
    expect(within(dialog).getByLabelText(/^Username/)).toHaveFocus()
  })

  test('taken: the form stays open and says that the username is taken', async () => {
    const user = userEvent.setup()
    openAs()
    await user.click(await screen.findByRole('button', { name: 'New user…' }))
    const dialog = await screen.findByRole('dialog', { name: 'New user' })
    await user.type(within(dialog).getByLabelText(/^Username/), 'john.smith')
    await user.type(within(dialog).getByLabelText(/^First name/), 'John')
    await user.type(within(dialog).getByLabelText(/^Last name/), 'Smith')
    await user.type(within(dialog).getByLabelText(/^E-mail/), 'john2@example.org')
    await user.click(within(dialog).getByRole('button', { name: 'Create user' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Not created: The username is taken.')
    expect(within(dialog).getByLabelText(/^Username/)).toHaveValue('john.smith')
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})

describe('change, disable, enable, reset and delete', () => {
  test('promote: Factory-Admin and KMS deployer instead of Factory-Reader', async () => {
    const user = userEvent.setup()
    openAs()
    await user.click(within(await row('john.smith')).getByRole('button', { name: 'Roles… (john.smith)' }))
    const dialog = await screen.findByRole('dialog', { name: 'Role sets of john.smith' })
    expect(within(dialog).getByRole('checkbox', { name: /^Factory-Reader/ })).toBeChecked()
    await user.click(within(dialog).getByRole('checkbox', { name: /^Factory-Reader/ }))
    await user.click(within(dialog).getByRole('checkbox', { name: /^Factory-Admin/ }))
    await user.click(within(dialog).getByRole('checkbox', { name: /^KMS deployer/ }))
    await user.click(within(dialog).getByRole('button', { name: 'Save role sets' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    await waitFor(async () => {
      const sets = within(await row('john.smith')).getAllByRole('listitem').map((li) => li.textContent)
      expect(sets).toEqual(['Factory-Admin', 'KMS deployer'])
    })
  })

  test('a partial set says what is missing in the dialog', async () => {
    const user = userEvent.setup()
    openAs()
    await user.click(within(await row('mary.smith')).getByRole('button', { name: 'Roles… (mary.smith)' }))
    const dialog = await screen.findByRole('dialog', { name: 'Role sets of mary.smith' })
    expect(within(dialog).getByRole('checkbox', { name: /^Factory-Admin/ })).not.toBeChecked()
    expect(within(dialog).getByText(/held partially, missing: Factory-Admin on fuseki/)).toBeVisible()
  })

  test('provider down while saving roles: the dialog says so, the list keeps the roles from before', async () => {
    const user = userEvent.setup()
    openAs()
    await user.click(within(await row('john.smith')).getByRole('button', { name: 'Roles… (john.smith)' }))
    const dialog = await screen.findByRole('dialog', { name: 'Role sets of john.smith' })
    writeControls({ users: { providerDown: true } })
    await user.click(within(dialog).getByRole('checkbox', { name: /^KMS deployer/ }))
    await user.click(within(dialog).getByRole('button', { name: 'Save role sets' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(`Not saved: ${PROVIDER_DOWN}`)
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(within(await row('john.smith')).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['Factory-Reader'])
  })

  test('a set from a group is shown as such, and taking the roles away says that the group still gives them', async () => {
    const user = userEvent.setup()
    openAs()
    const rosa = await row('rosa.team')
    const through = 'through a group or another role: Factory-Reader on scorpio, Factory-Reader on fuseki'
    expect(within(rosa).getByRole('listitem')).toHaveTextContent(`Factory-Reader ${through}`)
    await user.click(within(rosa).getByRole('button', { name: 'Roles… (rosa.team)' }))
    const dialog = await screen.findByRole('dialog', { name: 'Role sets of rosa.team' })
    // Not one of the user's own role sets, so not chosen.
    expect(within(dialog).getByRole('checkbox', { name: /^Factory-Reader/ })).not.toBeChecked()
    expect(within(dialog).getByText(new RegExp(`${through}. XANA can’t take this away`))).toBeVisible()
    await user.click(within(dialog).getByRole('button', { name: 'Save role sets' }))
    const saved = await screen.findByRole('dialog', { name: 'Role sets of rosa.team saved' })
    expect(within(saved).getByRole('status')).toHaveTextContent('A group or another role still gives this user Factory-Reader on scorpio, Factory-Reader on fuseki')
    await user.click(within(saved).getAllByRole('button', { name: 'Close' }).at(-1))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })

  test('sessions the provider did not end: disable and reset stand and say so', async () => {
    const user = userEvent.setup()
    openAs()
    await row('john.smith')
    writeControls({ users: { sessionsLeft: true } })
    await user.click(within(await row('john.smith')).getByRole('button', { name: 'Disable (john.smith)' }))
    expect(await within(await row('john.smith')).findByRole('status')).toHaveTextContent(SESSIONS_LEFT)
    await waitFor(async () => expect(within(await row('john.smith')).getByText('Disabled')).toBeVisible())
    await user.click(within(await row('john.smith')).getByRole('button', { name: 'Reset password… (john.smith)' }))
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Reset password' }))
    const done = await screen.findByRole('dialog', { name: 'Password reset' })
    expect(within(done).getByText(SESSIONS_LEFT)).toBeVisible()
  })

  test('disable: shown as disabled with the role sets kept; enable again', async () => {
    const user = userEvent.setup()
    openAs()
    await user.click(within(await row('john.smith')).getByRole('button', { name: 'Disable (john.smith)' }))
    await waitFor(async () => expect(within(await row('john.smith')).getByText('Disabled')).toBeVisible())
    expect(within(await row('john.smith')).getByText('Factory-Reader')).toBeVisible()
    await user.click(within(await row('john.smith')).getByRole('button', { name: 'Enable (john.smith)' }))
    await waitFor(async () => expect(within(await row('john.smith')).getByText('Enabled')).toBeVisible())
  })

  test('a refused disable is shown in the row, and the list stays', async () => {
    const user = userEvent.setup()
    openAs()
    const john = await row('john.smith')
    writeControls({ users: { providerDown: true } })
    await user.click(within(john).getByRole('button', { name: 'Disable (john.smith)' }))
    expect(await within(john).findByRole('alert')).toHaveTextContent(`Not disabled: ${PROVIDER_DOWN}`)
    expect(within(john).getByText('Enabled')).toBeVisible()
  })

  test('delete: Delete stays disabled with another name typed; with the username the user is gone', async () => {
    const user = userEvent.setup()
    openAs()
    await user.click(within(await row('john.smith')).getByRole('button', { name: 'Delete… (john.smith)' }))
    const dialog = await screen.findByRole('dialog', { name: 'Delete john.smith?' })
    const input = within(dialog).getByLabelText('Type the username john.smith to confirm')
    await user.type(input, 'mary.smith')
    expect(within(dialog).getByRole('button', { name: 'Delete' })).toBeDisabled()
    await user.clear(input)
    await user.type(input, 'john.smith')
    await user.click(within(dialog).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(screen.queryByRole('row', { name: /^john\.smith\b/ })).not.toBeInTheDocument())
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  test('a refused delete is shown in the dialog', async () => {
    const user = userEvent.setup()
    openAs()
    await user.click(within(await row('john.smith')).getByRole('button', { name: 'Delete… (john.smith)' }))
    const dialog = await screen.findByRole('dialog', { name: 'Delete john.smith?' })
    await user.type(within(dialog).getByLabelText(/^Type the username/), 'john.smith')
    writeControls({ users: { providerDown: true } })
    await user.click(within(dialog).getByRole('button', { name: 'Delete' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(`Not deleted: ${PROVIDER_DOWN}`)
  })

  test('reset: the new temporary password is shown once with Copy', async () => {
    const user = userEvent.setup()
    openAs()
    await user.click(within(await row('john.smith')).getByRole('button', { name: 'Reset password… (john.smith)' }))
    const ask = await screen.findByRole('dialog', { name: 'Reset the password of john.smith?' })
    await user.click(within(ask).getByRole('button', { name: 'Reset password' }))
    const done = await screen.findByRole('dialog', { name: 'Password reset' })
    const password = within(done).getByTestId('temporary-password').textContent
    expect(password).toHaveLength(20)
    expect(within(done).getByRole('button', { name: 'Copy' })).toBeVisible()
    expect(within(done).getByText('john.smith signs in with this temporary password and sets a new password at their next sign-in.')).toBeVisible()
    expect(within(done).queryByRole('link')).not.toBeInTheDocument()
    await user.click(within(done).getByRole('button', { name: 'Close' }))
    expect(document.body.textContent).not.toContain(password)
    expect(within(await row('john.smith')).getByText('Password change pending')).toBeVisible()
  })

  test('a refused reset is shown in the dialog', async () => {
    const user = userEvent.setup()
    openAs()
    await user.click(within(await row('john.smith')).getByRole('button', { name: 'Reset password… (john.smith)' }))
    const ask = await screen.findByRole('dialog', { name: 'Reset the password of john.smith?' })
    writeControls({ users: { providerDown: true } })
    await user.click(within(ask).getByRole('button', { name: 'Reset password' }))
    expect(await within(ask).findByRole('alert')).toHaveTextContent(`Not reset: ${PROVIDER_DOWN}`)
  })
})

describe('the password handover', () => {
  test('says when the user sets a new password, and links nowhere', () => {
    render(<PasswordHandover username="anna" password="x" />)
    expect(screen.getByText('anna signs in with this temporary password and sets a new password at their first sign-in.')).toBeVisible()
    expect(screen.queryByRole('link')).not.toBeInTheDocument()
  })
})

describe('the record', () => {
  test('none yet', async () => {
    openAs()
    expect(await within(await record()).findByText('No users were managed in XANA yet.')).toBeVisible()
  })

  test('without a memory database it says why', async () => {
    openAs('/users', { users: { noRecord: true } })
    expect(await within(await record()).findByText(NO_DATABASE)).toBeVisible()
  })

  test('a change: the newest entry names the superuser, the user, the role sets before and after, and Succeeded', async () => {
    const user = userEvent.setup()
    openAs()
    const done = await createAnna(user)
    await user.click(within(done).getByRole('button', { name: 'Close' }))
    await user.click(within(await row('anna')).getByRole('button', { name: 'Roles… (anna)' }))
    const dialog = await screen.findByRole('dialog', { name: 'Role sets of anna' })
    await user.click(within(dialog).getByRole('checkbox', { name: /^KMS deployer/ }))
    await user.click(within(dialog).getByRole('button', { name: 'Save role sets' }))
    const section = await record()
    await within(section).findByText('Roles: Factory-Reader → Factory-Reader, KMS deployer')
    const [, newest, older] = within(section).getAllByRole('row')
    expect(within(newest).getByText('operator')).toBeVisible()
    expect(within(newest).getByText('anna')).toBeVisible()
    expect(within(newest).getByText('Roles: Factory-Reader → Factory-Reader, KMS deployer')).toBeVisible()
    expect(within(newest).getByText('Succeeded')).toBeVisible()
    expect(within(older).getByText('Created with Factory-Reader')).toBeVisible()
  })

  test('a refusal is on record with its message', async () => {
    openAs()
    await record()
    await act(async () => { await users.disableUser('u-installer').catch(() => {}) })
    const user = userEvent.setup()
    await user.click(within(await record()).getByRole('button', { name: 'Refresh' }))
    expect(await within(await record()).findByText('Refused')).toBeVisible()
    expect(within(await record()).getByText('Tenant superusers are managed by the installer.')).toBeVisible()
  })
})

describe('texts', () => {
  const sets = [{ id: 'a', name: 'Factory-Admin' }, { id: 'r', name: 'Factory-Reader' }, { id: 'k', name: 'KMS deployer' }]

  test.each([
    ['the user management client is not set up.', 'User management is not configured: the user management client is not set up.'],
    ['The user management client is not set up', 'User management is not configured: the user management client is not set up.'],
    ['User management is not configured: sign-in is off.', 'User management is not configured: sign-in is off.'],
    [null, 'User management is not configured.'],
  ])('not configured: %s', (reason, text) => expect(notConfiguredText(reason)).toBe(text))

  test.each([
    ['realm role Tenant-Admin', 'Only an operator with the realm role Tenant-Admin can manage users.'],
    ['Tenant-Admin', 'Only an operator with the realm role Tenant-Admin can manage users.'],
    [undefined, 'Only an operator with the realm role Tenant-Admin can manage users.'],
  ])('who may: %s', (role, text) => expect(noRightText(role)).toBe(text))

  test('role sets by name, in the list\'s order; unknown ones as they are', () => {
    expect(setsText(sets, ['k', 'r'])).toBe('Factory-Reader, KMS deployer')
    expect(setsText(sets, ['KMS deployer', 'x'])).toBe('KMS deployer, x')
    expect(setsText(sets, [])).toBe('none')
    expect(actionText(sets, { action: 'roles', setsBefore: [], setsAfter: ['a'] })).toBe('Roles: none → Factory-Admin')
    expect(actionText(sets, { action: 'reset_password' })).toBe('Password reset')
    expect(actionText(sets, { action: 'create', setsAfter: null })).toBe('Created')
    expect(actionText(sets, { action: 'other' })).toBe('other')
  })
})
