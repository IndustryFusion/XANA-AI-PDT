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
import { afterEach, vi } from 'vitest'
import { bindArea, users } from '../../src/data'
import * as backend from '../../src/data/sources/backend'
import { writeControls } from '../../src/data/sources/mock/controls'
import { NO_DATABASE, NO_RIGHT, NOT_SET_UP, PROVIDER_DOWN, READ_ONLY, ROLE_SETS, SIGN_IN_OFF } from '../../src/data/sources/mock/usersArea'
import { resetMock, signInMock } from '../helpers'

/** The mock as a tenant superuser, signed in. */
function asSuperuser(controls = {}) {
  resetMock({ controls: { authEnabled: true, ...controls } })
  signInMock()
}

const byName = async (username) => (await users.listUsers({ search: username })).users.find((u) => u.username === username)
const sets = (user) => Object.fromEntries(user.roleSets.map((s) => [s.set, s.status]))

describe('mock users: who may', () => {
  test('a tenant superuser lists the users, the role sets and the paging', async () => {
    asSuperuser()
    const answer = await users.listUsers()
    expect(answer).toMatchObject({ configured: true, total: 31, more: true, first: 0, max: 25 })
    expect(answer.users).toHaveLength(25)
    expect(answer.roleSets.map((s) => s.name)).toEqual(['Factory-Admin', 'Factory-Reader', 'KMS deployer'])
    expect(answer.roleSets[2].roles).toEqual([{ role: 'kms-admin', client: null, label: 'realm role kms-admin' }])
    const next = await users.listUsers({ first: 25 })
    expect(next).toMatchObject({ more: false, first: 25 })
    expect(next.users).toHaveLength(6)
    expect((await users.listUsers({ max: 500 })).max).toBe(100)
  })

  test('search covers username, names and e-mail', async () => {
    asSuperuser()
    expect((await users.listUsers({ search: 'smith' })).users.map((u) => u.username)).toEqual(['john.smith', 'mary.smith'])
    expect((await users.listUsers({ search: 'Ines' })).users.map((u) => u.username)).toEqual(['installer'])
    expect((await users.listUsers({ search: 'lena.weber@example' })).total).toBe(1)
  })

  test('without Tenant-Admin every operation is refused as unauthorized, naming the role, and the refusal is recorded', async () => {
    asSuperuser({ users: { notTenantAdmin: true } })
    await expect(users.listUsers()).rejects.toMatchObject({ kind: 'unauthorized', message: NO_RIGHT })
    await expect(users.createUser({ username: 'x' })).rejects.toMatchObject({ kind: 'unauthorized', message: NO_RIGHT })
    await expect(users.listUserActions()).rejects.toMatchObject({ kind: 'unauthorized' })
    writeControls({ users: {} })
    const { actions } = await users.listUserActions()
    expect(actions[0]).toMatchObject({ action: 'create', outcome: 'refused', message: NO_RIGHT, operatorUsername: 'operator' })
  })

  test('without a session it is unauthorized', async () => {
    resetMock({ controls: { authEnabled: true } })
    await expect(users.listUsers()).rejects.toMatchObject({ kind: 'unauthorized' })
    await expect(users.disableUser('u-john.smith')).rejects.toMatchObject({ kind: 'unauthorized' })
    await expect(users.listUserActions()).rejects.toMatchObject({ kind: 'unauthorized' })
  })

  test('not configured: the list says why and every change is a conflict', async () => {
    asSuperuser({ users: { notConfigured: true } })
    // As the backend: the role sets are named, the page is empty.
    expect(await users.listUsers()).toEqual({ configured: false, reason: NOT_SET_UP, roleSets: ROLE_SETS, users: [], total: 0, more: false, first: 0, max: 25 })
    expect(NOT_SET_UP).toBe('User management is not configured: the user management client is not set up.')
    await expect(users.disableUser('u-john.smith')).rejects.toMatchObject({ kind: 'conflict' })
  })

  test('sign-in off: not configured, and the session does not name a superuser', async () => {
    resetMock({ controls: { authEnabled: false } })
    expect(await users.listUsers()).toMatchObject({ configured: false, reason: SIGN_IN_OFF })
    expect(SIGN_IN_OFF).toBe('User management is not configured: sign-in is off.')
    await expect(users.createUser({})).rejects.toMatchObject({ kind: 'conflict' })
    const { areas } = await import('../../src/data')
    expect(await areas.session.getSession()).toMatchObject({ mayManageUsers: false, manageUsersRole: 'realm role Tenant-Admin' })
  })
})

describe('mock users: role sets', () => {
  test('held, partial with the missing roles, and none', async () => {
    asSuperuser()
    const mary = await byName('mary.smith')
    expect(mary.roleSets[0]).toEqual({ set: 'factory-admin', status: 'partial', missing: ['Factory-Admin on fuseki'], inherited: [] })
    expect(sets(await byName('john.smith'))).toEqual({ 'factory-admin': 'none', 'factory-reader': 'held', 'kms-deployer': 'none' })
  })

  test('a change sets exactly the chosen sets and keeps roles outside them', async () => {
    asSuperuser()
    const { user: promoted, notice } = await users.setUserRoles('u-john.smith', ['factory-admin', 'kms-deployer'])
    expect(sets(promoted)).toEqual({ 'factory-admin': 'held', 'factory-reader': 'none', 'kms-deployer': 'held' })
    expect(notice).toBeNull()
    // Factory-Writer stays: Factory-Reader added, the partial Factory-Admin removed, the other role kept.
    const { user: mary } = await users.setUserRoles('u-mary.smith', ['factory-reader'])
    expect(sets(mary)).toEqual({ 'factory-admin': 'none', 'factory-reader': 'held', 'kms-deployer': 'none' })
    expect(sets((await users.setUserRoles('u-mary.smith', [])).user)).toEqual({ 'factory-admin': 'none', 'factory-reader': 'none', 'kms-deployer': 'none' })
    expect((await byName('mary.smith')).enabled).toBe(true)
    const { actions } = await users.listUserActions()
    expect(actions[2]).toMatchObject({ action: 'roles', targetUsername: 'john.smith', setsBefore: ['factory-reader'], setsAfter: ['factory-admin', 'kms-deployer'], outcome: 'succeeded' })
  })

  test.each(['Factory-Writer', 'Tenant-Admin', 'realm-admin', 'scorpio/Factory-Admin'])('%s is refused as invalid, and nothing changes', async (name) => {
    asSuperuser()
    await expect(users.setUserRoles('u-john.smith', [name])).rejects.toMatchObject({ kind: 'invalid', message: `There is no role set ${name}. The role sets are factory-admin, factory-reader and kms-deployer.` })
    await expect(users.createUser({ username: 'x', firstName: 'X', lastName: 'Y', email: 'x@example.org', roleSets: [name] })).rejects.toMatchObject({ kind: 'invalid' })
    expect(sets(await byName('john.smith'))['factory-reader']).toBe('held')
    expect((await users.listUserActions()).actions[0]).toMatchObject({ outcome: 'refused' })
  })
})

describe('mock users: lifecycle', () => {
  test('create: enabled, with a password change pending, the sets, and a temporary password only in the answer', async () => {
    asSuperuser()
    const answer = await users.createUser({ username: 'Anna', firstName: 'Anna', lastName: 'Berg', email: 'anna@example.org', roleSets: ['factory-reader'] })
    expect(Object.keys(answer).sort()).toEqual(['temporaryPassword', 'user'])
    const { user, temporaryPassword } = answer
    expect(temporaryPassword).toMatch(/^[A-Za-z0-9]{20}$/)
    expect(user).toMatchObject({ username: 'anna', enabled: true, passwordChangePending: true })
    expect(sets(user)['factory-reader']).toBe('held')
    expect((await byName('anna')).id).toBe(user.id)
    const record = await users.listUserActions()
    expect(record.actions[0]).toMatchObject({ action: 'create', targetId: user.id, targetUsername: 'Anna', setsAfter: ['factory-reader'], outcome: 'succeeded' })
    expect(JSON.stringify(record)).not.toContain(temporaryPassword)
    expect(JSON.stringify(await users.listUsers())).not.toContain(temporaryPassword)
  })

  test.each([
    ['username', 'The username is required.'], ['firstName', 'The first name is required.'],
    ['lastName', 'The last name is required.'], ['email', 'The e-mail is required.'],
  ])('create without the %s is invalid, naming it', async (field, message) => {
    asSuperuser()
    const input = { username: 'anna', firstName: 'Anna', lastName: 'Berg', email: 'anna@example.org', [field]: ' ' }
    await expect(users.createUser(input)).rejects.toMatchObject({ kind: 'invalid', message, details: { field } })
  })

  test('create: an invalid e-mail, a taken username or e-mail', async () => {
    asSuperuser()
    const base = { username: 'anna', firstName: 'Anna', lastName: 'Berg', email: 'anna@example.org' }
    await expect(users.createUser({ ...base, email: 'anna' })).rejects.toMatchObject({ kind: 'invalid', message: 'The e-mail is not valid.', details: { field: 'email' } })
    await expect(users.createUser({ ...base, username: 'john.smith' })).rejects.toMatchObject({ kind: 'conflict', message: 'The username is taken.' })
    await expect(users.createUser({ ...base, email: 'JOHN.SMITH@example.org' })).rejects.toMatchObject({ kind: 'conflict', message: 'The e-mail is taken.' })
  })

  test('disable keeps the role sets, enable again, reset hands over a new password', async () => {
    asSuperuser()
    const { user: disabled } = await users.disableUser('u-john.smith')
    expect(disabled.enabled).toBe(false)
    expect(sets(disabled)['factory-reader']).toBe('held')
    expect((await users.enableUser('u-john.smith')).user.enabled).toBe(true)
    const reset = await users.resetUserPassword('u-john.smith')
    expect(Object.keys(reset).sort()).toEqual(['notice', 'temporaryPassword', 'user'])
    const { user, temporaryPassword } = reset
    expect(temporaryPassword).toHaveLength(20)
    expect(user).toMatchObject({ username: 'john.smith', passwordChangePending: true })
    expect((await byName('john.smith')).passwordChangePending).toBe(true)
    expect((await users.listUserActions()).actions.map((a) => a.action)).toEqual(['reset_password', 'enable', 'disable'])
  })

  test('delete only with the username confirmed', async () => {
    asSuperuser()
    await expect(users.deleteUser('u-john.smith', { confirm: 'mary.smith' })).rejects.toMatchObject({ kind: 'invalid' })
    await expect(users.deleteUser('u-john.smith')).rejects.toMatchObject({ kind: 'invalid' })
    expect(await byName('john.smith')).toBeDefined()
    await users.deleteUser('u-john.smith', { confirm: 'john.smith' })
    expect(await byName('john.smith')).toBeUndefined()
    await expect(users.disableUser('u-john.smith')).rejects.toMatchObject({ kind: 'not_found' })
  })

  test.each([
    ['disable oneself', () => users.disableUser('u-operator')],
    ['change another superuser', () => users.setUserRoles('u-installer', [])],
    ['reset a superuser', () => users.resetUserPassword('u-installer')],
    ['delete a superuser', () => users.deleteUser('u-installer', { confirm: 'installer' })],
  ])('tenant superusers are read-only: %s', async (_name, call) => {
    asSuperuser()
    await expect(call()).rejects.toMatchObject({ kind: 'conflict', message: READ_ONLY })
    expect((await users.listUserActions()).actions[0]).toMatchObject({ outcome: 'refused', message: READ_ONLY })
  })

  test('identity provider down: refused as unavailable, nothing changed, recorded as failed', async () => {
    asSuperuser()
    writeControls({ users: { providerDown: true } })
    await expect(users.setUserRoles('u-john.smith', ['factory-admin'])).rejects.toMatchObject({ kind: 'unavailable', message: PROVIDER_DOWN })
    await expect(users.deleteUser('u-john.smith', { confirm: 'john.smith' })).rejects.toMatchObject({ kind: 'unavailable' })
    await expect(users.createUser({ username: 'anna', firstName: 'A', lastName: 'B', email: 'a@example.org' })).rejects.toMatchObject({ kind: 'unavailable' })
    await expect(users.listUsers()).rejects.toMatchObject({ kind: 'unavailable' })
    expect((await users.listUserActions()).actions[0]).toMatchObject({ outcome: 'failed', message: PROVIDER_DOWN })
    writeControls({ users: {} })
    expect(sets(await byName('john.smith'))['factory-reader']).toBe('held')
  })

  test('without a memory database the record says why', async () => {
    asSuperuser({ users: { noRecord: true } })
    expect(await users.listUserActions()).toEqual({ actions: [], detail: NO_DATABASE })
  })

  test('the record keeps the latest 50, newest first', async () => {
    asSuperuser()
    for (let i = 0; i < 26; i++) {
      await users.disableUser('u-john.smith')
      await users.enableUser('u-john.smith')
    }
    const { actions } = await users.listUserActions()
    expect(actions).toHaveLength(50)
    expect(actions[0].action).toBe('enable')
    expect(actions.map((a) => a.at)).toEqual([...actions.map((a) => a.at)].sort().reverse())
  })
})

describe('backend users source', () => {
  afterEach(() => vi.unstubAllGlobals())

  function fake(answer = {}, status = 200) {
    const calls = []
    vi.stubGlobal('fetch', vi.fn(async (url, init) => {
      calls.push({ url, method: init.method, headers: init.headers, body: init.body && JSON.parse(init.body) })
      return new Response(status === 204 ? null : JSON.stringify(answer), { status })
    }))
    return calls
  }
  const area = bindArea('users', backend.users)

  // As the backend answers (backend/app/users/service.py): camelCase, a user's role sets keyed by set id.
  const anna = (extra = {}) => ({
    id: '1', username: 'anna', firstName: 'Anna', lastName: 'Berg', email: 'anna@example.org', enabled: true,
    passwordChangePending: true, tenantAdmin: false, readOnly: false,
    roleSets: { 'factory-admin': { state: 'none', missing: ['Factory-Admin on scorpio', 'Factory-Admin on fuseki'] }, 'factory-reader': { state: 'held', missing: [] } },
    ...extra,
  })
  const annaSets = [
    { set: 'factory-admin', status: 'none', missing: ['Factory-Admin on scorpio', 'Factory-Admin on fuseki'], inherited: [] },
    { set: 'factory-reader', status: 'held', missing: [], inherited: [] },
  ]

  test('list: search and paging as query parameters, the answer in interface terms', async () => {
    const calls = fake({
      configured: true, reason: null,
      roleSets: [{ id: 'kms-deployer', name: 'KMS deployer', roles: [{ client: null, role: 'kms-admin', label: 'realm role kms-admin' }] }],
      users: [anna({ id: '1', username: 'a', firstName: null, lastName: null, email: null, enabled: false, tenantAdmin: true, readOnly: true, roleSets: { 'kms-deployer': { state: 'held', missing: [] } } })],
      first: 25, max: 25, total: 26, more: false,
    })
    const answer = await area.listUsers({ search: 'smith', first: 25, max: 25 })
    expect(calls[0]).toMatchObject({ url: '/api/users?search=smith&first=25&max=25', method: 'GET' })
    expect(answer).toEqual({
      configured: true, reason: null,
      roleSets: [{ id: 'kms-deployer', name: 'KMS deployer', roles: [{ role: 'kms-admin', client: null, label: 'realm role kms-admin' }] }],
      users: [{
        id: '1', username: 'a', firstName: null, lastName: null, email: null, enabled: false, passwordChangePending: true, tenantAdmin: true,
        readOnly: true, roleSets: [{ set: 'kms-deployer', status: 'held', missing: [], inherited: [] }],
      }],
      first: 25, max: 25, total: 26, more: false,
    })
  })

  test('read-only as the backend says; an older answer without it takes a tenant superuser as read-only', async () => {
    fake({ configured: true, reason: null, roleSets: [], users: [anna({ readOnly: true }), anna({ id: '2', readOnly: undefined, tenantAdmin: true }), anna({ id: '3', readOnly: undefined })], first: 0, max: 25, total: 3, more: false })
    expect((await area.listUsers()).users.map((u) => [u.id, u.readOnly])).toEqual([['1', true], ['2', true], ['3', false]])
  })

  test('a partial role set names the missing roles as the backend labels them', async () => {
    fake({ configured: true, reason: null, roleSets: [], users: [anna({ roleSets: { 'factory-admin': { state: 'partial', missing: ['Factory-Admin on fuseki'] } } })], first: 0, max: 25, total: 1, more: false })
    expect((await area.listUsers()).users[0].roleSets).toEqual([{ set: 'factory-admin', status: 'partial', missing: ['Factory-Admin on fuseki'], inherited: [] }])
  })

  test('not configured: the backend still names the role sets', async () => {
    const reason = 'User management is not configured: the user management client is not set up.'
    fake({ configured: false, reason, roleSets: [{ id: 'kms-deployer', name: 'KMS deployer', roles: [] }], users: [], first: 0, max: 25, total: 0, more: false })
    expect(await area.listUsers()).toEqual({ configured: false, reason, roleSets: [{ id: 'kms-deployer', name: 'KMS deployer', roles: [] }], users: [], total: 0, more: false, first: 0, max: 25 })
  })

  test('the record as the backend sends it', async () => {
    const entry = { at: '2026-12-10T10:00:00+00:00', operatorId: 'o', operatorUsername: 'tenant-admin', action: 'delete', targetId: '1', targetUsername: 'anna', setsBefore: ['factory-reader'], setsAfter: null, outcome: 'failed', message: 'The identity provider could not be reached.' }
    fake({ actions: [entry], detail: null })
    expect(await area.listUserActions()).toEqual({ actions: [entry], detail: null })
    fake({ actions: [], detail: "There is no memory database: user management is only written to the backend's log." })
    expect((await area.listUserActions()).detail).toMatch(/no memory database/)
  })

  test('changes send the request header and camelCase, and read the backend names', async () => {
    const calls = fake({ user: anna(), temporaryPassword: 'secret-once' }, 201)
    const created = await area.createUser({ username: 'anna', firstName: 'Anna', lastName: 'Berg', email: 'anna@example.org', roleSets: ['factory-reader'] })
    expect(created).toEqual({ user: { ...anna(), roleSets: annaSets }, temporaryPassword: 'secret-once' })
    expect(calls[0]).toMatchObject({ url: '/api/users', method: 'POST', body: { username: 'anna', firstName: 'Anna', lastName: 'Berg', email: 'anna@example.org', roleSets: ['factory-reader'] } })
    expect(calls[0].headers['X-XANA-Request']).toBe('1')

    // Role sets, disable and enable answer `{user}`.
    const more = fake({ user: anna({ enabled: false }) })
    expect(await area.setUserRoles('a/b', ['kms-deployer'])).toEqual({ user: { ...anna({ enabled: false }), roleSets: annaSets }, notice: null })
    expect((await area.disableUser('a/b')).user.enabled).toBe(false)
    expect((await area.enableUser('a/b')).user.username).toBe('anna')
    expect(more.map((c) => [c.method, c.url, c.body])).toEqual([
      ['PUT', '/api/users/a%2Fb/roles', { roleSets: ['kms-deployer'] }],
      ['POST', '/api/users/a%2Fb/disable', undefined],
      ['POST', '/api/users/a%2Fb/enable', undefined],
    ])
    const reset = fake({ user: anna(), temporaryPassword: 'again', notice: 'Sessions are left.' })
    expect(await area.resetUserPassword('7')).toEqual({ user: { ...anna(), roleSets: annaSets }, temporaryPassword: 'again', notice: 'Sessions are left.' })
    expect(reset[0]).toMatchObject({ method: 'POST', url: '/api/users/7/reset-password' })
    const removed = fake(null, 204)
    expect(await area.deleteUser('7', { confirm: 'anna' })).toBeUndefined()
    expect(removed[0]).toMatchObject({ method: 'DELETE', url: '/api/users/7', body: { confirm: 'anna' } })
  })

  test('snake_case names are not read: the backend sends none', async () => {
    fake({ user: { id: '9', username: 'anna', role_sets: { 'factory-reader': { state: 'held', missing: [] } } }, temporary_password: 'guessed' })
    const created = await area.createUser({ username: 'anna' })
    expect(created.temporaryPassword).toBeUndefined()
    expect(created.user.roleSets).toEqual([])
  })

  test('an invalid field: the backend names it in the details', async () => {
    fake({ error: { kind: 'invalid', message: 'The e-mail is required.', details: { field: 'email' } } }, 422)
    await expect(area.createUser({ username: 'anna' })).rejects.toMatchObject({ kind: 'invalid', message: 'The e-mail is required.', details: { field: 'email' } })
  })

  test('the session status says whether the operator may manage users, in the backend names', async () => {
    fake({ valid: true, user: { username: 'tenant-admin' }, may_manage_users: true, manage_users_role: 'realm role Tenant-Admin' })
    expect(await bindArea('session', backend.session).getSession()).toMatchObject({ valid: true, mayManageUsers: true, manageUsersRole: 'realm role Tenant-Admin' })
  })

  test('a refusal keeps the backend kind and message', async () => {
    fake({ error: { kind: 'conflict', message: 'The username is taken.' } }, 409)
    await expect(area.createUser({ username: 'anna' })).rejects.toMatchObject({ area: 'users', kind: 'conflict', message: 'The username is taken.' })
  })
})
