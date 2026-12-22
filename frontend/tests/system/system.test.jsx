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

import { vi } from 'vitest'
import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { areas } from '../../src/data'
import { store } from '../../src/data/sources/mock'
import { writeControls } from '../../src/data/sources/mock/controls'
import { renderApp, renderAppWith, signInMock } from '../helpers'

const open = (controls = {}) => renderApp({ path: '/system', controls: { authEnabled: false, ...controls } })
const region = (name) => screen.findByRole('region', { name })
const checkRow = (id) => document.querySelector(`.health-table tr[data-check="${id}"]`)
const settingField = (key) => document.querySelector(`[data-setting="${key}"]`)

async function healthTable() {
  const health = await region('Dependency health')
  await within(health).findByRole('table')
  return health
}

describe('dependency health', () => {
  test('a check shows where it looked, and a hint only if it needs one', async () => {
    const read = vi.spyOn(areas.system, 'getHealth').mockResolvedValue({
      overall: 'degraded',
      checkedAt: new Date().toISOString(),
      checks: [
        { id: 'alerta', label: 'Alert manager', status: 'error', latencyMs: 3, detail: 'Alerta refused the key (HTTP 401)', probe: 'http://alerta:8080/api/alerts/count', hint: 'Check ALERTA_API_KEY.' },
        { id: 'broker', label: 'Context broker', status: 'ok', latencyMs: 3, detail: 'Reachable', probe: 'http://broker:9090', hint: 'Check NGSI_URL.' },
        { id: 'gateway', label: 'Dataspace gateway', status: 'not_configured', latencyMs: null, detail: 'GATEWAY_URL is not set', hint: 'Check GATEWAY_URL.' },
      ],
      models: [],
    })
    open()
    await healthTable()
    expect(within(checkRow('alerta')).getByTestId('check-probe')).toHaveTextContent('http://alerta:8080/api/alerts/count')
    expect(within(checkRow('alerta')).getByTestId('check-hint')).toHaveTextContent('Check ALERTA_API_KEY.')
    expect(within(checkRow('broker')).queryByTestId('check-hint')).toBeNull()
    expect(within(checkRow('gateway')).queryByTestId('check-hint')).toBeNull()
    read.mockRestore()
  })

  test('all healthy: each dependency shows OK with its latency, and overall health is OK', async () => {
    open()
    const health = await healthTable()
    expect(within(health).getByText('Overall health: OK')).toBeVisible()
    const rows = within(health).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(store.get().health.length)
    for (const { id, label, latencyMs } of store.get().health) {
      expect(within(checkRow(id)).getByText(label)).toBeVisible()
      expect(within(checkRow(id)).getByText('OK')).toBeVisible()
      expect(within(checkRow(id)).getByText(`${latencyMs} ms`)).toBeVisible()
    }
    expect(within(checkRow('context-broker')).getByText(/Reached at http:\/\/context-broker\.example\.org/)).toBeVisible()
    expect(within(health).getByText(/Checked at/).querySelector('time')).toHaveAttribute('dateTime')
  })

  test('models: the agent\'s model is shown with its provider and availability', async () => {
    open()
    const health = await healthTable()
    const models = within(health).getByTestId('health-models')
    expect(within(models).getByText('llama3.1')).toBeVisible()
    expect(within(models).getByText(/Agent · Ollama/)).toBeVisible()
    expect(within(models.querySelector('[data-model-role="agent"]')).getByText('Available')).toBeVisible()
  })

  test('models: the RAG stages\' models are listed apart from the agent\'s, each with its role', async () => {
    open()
    const models = within(await healthTable()).getByTestId('health-models')
    const role = (r) => models.querySelector(`[data-model-role="${r}"]`)
    expect(role('rag_embedding')).toHaveTextContent(/bge-m3\s*Documents \(RAG\): embedding · Ollama/)
    expect(role('rag_vlm')).toHaveTextContent(/gemma4\s*Documents \(RAG\): figures and descriptions · Ollama/)
    expect(within(role('rag_vlm')).getByText('Available')).toBeVisible()
  })

  test('models: a RAG model whose endpoint has no model list is not checked, one that is missing is not available', async () => {
    const report = await areas.system.getHealth()
    const read = vi.spyOn(areas.system, 'getHealth').mockResolvedValue({
      ...report,
      models: [...report.models.filter((m) => m.role === 'agent'),
        { name: 'qwen3-emb', role: 'rag_embedding', provider: 'OVMS', available: null },
        { name: 'gemma4', role: 'rag_vlm', provider: 'Ollama', available: false }],
    })
    open()
    const models = within(await healthTable()).getByTestId('health-models')
    expect(within(models.querySelector('[data-model-role="rag_embedding"]')).getByText('Not checked')).toBeVisible()
    expect(within(models.querySelector('[data-model-role="rag_vlm"]')).getByText('Not available')).toBeVisible()
    read.mockRestore()
  })

  test('one dependency down: error with the detail, overall degraded, the others still shown', async () => {
    open({ gatewayReachable: false })
    const health = await healthTable()
    expect(within(health).getByText('Overall health: Degraded')).toBeVisible()
    expect(within(checkRow('gateway')).getByText('Error')).toBeVisible()
    expect(within(checkRow('gateway')).getByText('Not reachable (simulated failure).')).toBeVisible()
    expect(within(checkRow('timeseries')).getByText('OK')).toBeVisible()
    expect(within(health).getAllByText('OK')).toHaveLength(store.get().health.length - 1)
  })

  describe('check again', () => {
    afterEach(() => vi.useRealTimers())

    test('checks all dependencies anew and updates the time of the check', async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true })
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
      open()
      const health = await healthTable()
      const time = () => within(health).getByText(/Checked at/).querySelector('time').getAttribute('dateTime')
      const first = time()
      await act(() => vi.advanceTimersByTimeAsync(5000))
      act(() => { writeControls({ gatewayReachable: false }) })
      await user.click(within(health).getByRole('button', { name: 'Check again' }))
      await waitFor(() => expect(time()).not.toBe(first))
      expect(Date.parse(time()) - Date.parse(first)).toBeGreaterThanOrEqual(5000)
      expect(within(checkRow('gateway')).getByText('Error')).toBeVisible()
    })
  })
})

describe('service settings', () => {
  const open = (controls = {}) => renderApp({ path: '/system#configuration', controls: { authEnabled: false, ...controls } })
  test('read-only settings show the addresses, and nothing to change them with', async () => {
    const read = vi.spyOn(areas.system, 'getServiceSettings').mockResolvedValue([
      { key: 'context_broker', label: 'Context broker', value: 'http://broker:9090', deploymentValue: 'http://broker:9090', changed: false, editable: false },
    ])
    open()
    const settings = await region('Service settings')
    expect(await within(settings).findByText('http://broker:9090')).toBeVisible()
    expect(within(settings).getByText(/set at deployment/)).toBeVisible()
    expect(within(settings).queryByRole('textbox')).toBeNull()
    expect(within(settings).queryByRole('button', { name: 'Save settings' })).toBeNull()
    read.mockRestore()
  })

  test('shows the addresses in use, all from the deployment', async () => {
    open()
    const settings = await region('Service settings')
    for (const label of ['Context broker', 'Time-series store', 'Message broker', 'Alert manager']) expect(await within(settings).findByLabelText(label)).toBeVisible()
    expect(within(settings).getByLabelText('Message broker')).toHaveValue('mqtt://message-broker.example.org:1883')
    expect(within(settings).getAllByText('Deployment value')).toHaveLength(4)
  })

  test('a valid address is saved, marked as changed, and used by the next health check', async () => {
    const user = userEvent.setup()
    open()
    const settings = await region('Service settings')
    const field = await within(settings).findByLabelText('Context broker')
    await user.clear(field)
    await user.type(field, 'https://broker-2.example.org/ngsi-ld/v1')
    await user.click(within(settings).getByRole('button', { name: 'Save settings' }))
    await waitFor(() => expect(within(settingField('contextBroker')).getByText('Changed')).toBeVisible())
    expect(within(settingField('contextBroker')).getByText('http://context-broker.example.org:9090/ngsi-ld/v1')).toBeVisible()
    expect(store.get().settings).toEqual({ contextBroker: 'https://broker-2.example.org/ngsi-ld/v1' })
    await user.click(screen.getByRole('tab', { name: 'Health' }))
    await waitFor(() => expect(within(checkRow('context-broker')).getByText('Reached at https://broker-2.example.org/ngsi-ld/v1')).toBeVisible())
  })

  test('an address that is not a valid URL is refused and the field shows the problem', async () => {
    const user = userEvent.setup()
    open()
    const settings = await region('Service settings')
    const field = await within(settings).findByLabelText('Alert manager')
    await user.clear(field)
    await user.type(field, 'alert manager on port 8080')
    await user.click(within(settings).getByRole('button', { name: 'Save settings' }))
    expect(field).toHaveAttribute('aria-invalid', 'true')
    expect(field).toHaveAccessibleDescription(/Not a valid URL/)
    expect(within(settings).getByRole('alert')).toHaveTextContent('Not saved')
    expect(store.get().settings).toEqual({})

    await user.clear(field)
    await user.type(field, 'ftp://alerts.example.org')
    await user.click(within(settings).getByRole('button', { name: 'Save settings' }))
    expect(field).toHaveAccessibleDescription('Use one of the schemes http, https, ws, wss, mqtt.')
    expect(store.get().settings).toEqual({})
  })

  test('resetting a changed setting uses the deployment value again', async () => {
    const user = userEvent.setup()
    renderAppWith(() => { store.update((s) => { s.settings.messageBroker = 'mqtt://other.example.org:1883'; return s }) }, { path: '/system#configuration', controls: { authEnabled: false } })
    const settings = await region('Service settings')
    expect(await within(settings).findByLabelText('Message broker')).toHaveValue('mqtt://other.example.org:1883')
    await user.click(within(settings).getByRole('button', { name: 'Reset to deployment value: Message broker' }))
    await waitFor(() => expect(within(settings).getByLabelText('Message broker')).toHaveValue('mqtt://message-broker.example.org:1883'))
    expect(within(settingField('messageBroker')).getByText('Deployment value')).toBeVisible()
    expect(store.get().settings).toEqual({})
    await user.click(screen.getByRole('tab', { name: 'Health' }))
    await waitFor(() => expect(within(checkRow('message-broker')).getByText('Reached at mqtt://message-broker.example.org:1883')).toBeVisible())
  })
})

describe('session', () => {
  const open = (controls = {}) => renderApp({ path: '/system#access', controls: { authEnabled: false, ...controls } })
  test('shows the time left on the token', async () => {
    renderApp({ path: '/system#access', controls: { authEnabled: true } })
    await signInMock()
    const session = await region('Session')
    expect(await within(session).findByTestId('token-countdown')).toHaveTextContent(/[0-5]:\d\d left/)
  })

  test('shows the identity provider, the user and an active session', async () => {
    renderAppWith(signInMock, { path: '/system#access' })
    const session = await region('Session')
    expect(await within(session).findByText('Mock identity provider')).toBeVisible()
    expect(within(session).getByText('Alex Operator')).toBeVisible()
    expect(await within(session).findByText('Active')).toBeVisible()
  })

  test('the time left follows the backend renewing the token', async () => {
    renderApp({ path: '/system#access', controls: { authEnabled: true }, sessionCheckMs: 40 })
    await signInMock()
    const session = await region('Session')
    await within(session).findByTestId('token-countdown')
    const read = vi.spyOn(areas.session, 'getSession').mockResolvedValue({
      valid: true, user: { username: 'alex', name: 'Alex Operator', email: '' }, factoryId: null, companyId: null, tokenExpiresInS: 3599,
    })
    await waitFor(() => expect(within(session).getByTestId('token-countdown')).toHaveTextContent(/59:\d\d left/))
    expect(within(session).getByText('Active')).toBeVisible()
    read.mockRestore()
  })

  test('says the session is unknown while the backend cannot be reached', async () => {
    const config = vi.spyOn(areas.session, 'getAuthConfig').mockResolvedValue({ enabled: false, provider: 'Keycloak', backendUnreachable: true })
    renderApp({ path: '/system#access' })
    expect(await within(await region('Session')).findByText(/Unknown/)).toBeVisible()
    expect(screen.queryByText('Sign-in not required')).not.toBeInTheDocument()
    config.mockRestore()
  })

  test('shows when sign-in is not required', async () => {
    open()
    expect(await within(await region('Session')).findByText('Sign-in not required')).toBeVisible()
  })
})

describe('allowed contexts', () => {
  const open = (controls = {}) => renderApp({ path: '/system#configuration', controls: { authEnabled: false, ...controls } })
  const card = () => screen.findByRole('list', { name: 'Allowed contexts' })
  // Only a signed-in operator with the role may change the list, as on the backend.
  const openSignedIn = (controls = {}) => renderAppWith(signInMock, { path: '/system#configuration', controls: { authEnabled: true, ...controls } })

  test('lists each allowed context with where it comes from', async () => {
    openSignedIn()
    const list = await card()
    const lines = within(list).getAllByRole('listitem').map((li) => li.textContent)
    expect(lines[0]).toMatch(/ngsi-ld-core-context.*NGSI-LD core/)
    expect(lines[1]).toMatch(/industryfusion\.github\.io\/contexts\/.*Built in: IndustryFusion/)
    expect(lines.some((l) => /schema\.org\/.*Built in: schema\.org/.test(l))).toBe(true)
    expect(lines.at(-1)).toMatch(/contexts\.example\.org\/factory\/.*Added here.*Remove/)
    // Only added contexts can be removed.
    expect(within(list).getAllByRole('button', { name: /^Remove / })).toHaveLength(1)
  })

  test('allowing a context warns about the risk first, and a plain-http one says more', async () => {
    const user = userEvent.setup()
    openSignedIn()
    await card()
    const form = screen.getByRole('form', { name: 'Allow a context' })
    await user.click(within(form).getByRole('button', { name: 'Allow…' }))
    expect(within(form).getByRole('alert')).toHaveTextContent('Enter the context’s URL.')
    await user.type(within(form).getByLabelText('Context URL'), 'http://contexts.example.net/c.jsonld')
    await user.click(within(form).getByRole('button', { name: 'Allow…' }))
    const dialog = await screen.findByRole('dialog', { name: 'Allow this context?' })
    expect(dialog).toHaveTextContent('the context broker fetches it from inside the platform, without checks')
    expect(within(dialog).getByRole('alert')).toHaveTextContent('It is plain http')
    await user.click(within(dialog).getByRole('button', { name: 'Allow anyway' }))
    await waitFor(async () => expect(within(await card()).getByText('http://contexts.example.net/c.jsonld')).toBeVisible())
    expect(await screen.findByText('Allowed: http://contexts.example.net/c.jsonld')).toBeVisible()
  })

  test('an https context without other risks is allowed with the general warning only', async () => {
    const user = userEvent.setup()
    openSignedIn()
    await card()
    const form = screen.getByRole('form', { name: 'Allow a context' })
    await user.type(within(form).getByLabelText('Context URL'), 'https://contexts.example.net/c.jsonld')
    await user.click(within(form).getByRole('button', { name: 'Allow…' }))
    const dialog = await screen.findByRole('dialog', { name: 'Allow this context?' })
    expect(within(dialog).queryByRole('alert')).toBeNull()
    await user.click(within(dialog).getByRole('button', { name: 'Allow' }))
    await waitFor(async () => expect(within(await card()).getByText('https://contexts.example.net/c.jsonld')).toBeVisible())
  })

  test('a context added here is removed after confirmation', async () => {
    const user = userEvent.setup()
    openSignedIn()
    const list = await card()
    await user.click(within(list).getByRole('button', { name: 'Remove https://contexts.example.org/factory/' }))
    const dialog = screen.getByRole('dialog', { name: 'Remove this allowed context?' })
    expect(dialog).toHaveTextContent('Entities already in the broker stay as they are.')
    await user.click(within(dialog).getByRole('button', { name: 'Remove' }))
    await waitFor(async () => expect(within(await card()).queryByText('https://contexts.example.org/factory/')).toBeNull())
  })
  test('an operator without the admin role sees the list read-only and who may change it', async () => {
    openSignedIn({ contextAdmin: false })
    const list = await card()
    expect(within(list).getByText('https://schema.org/')).toBeVisible()
    expect(within(list).queryByRole('button', { name: /^Remove / })).toBeNull()
    expect(screen.queryByRole('form', { name: 'Allow a context' })).toBeNull()
    expect(screen.getByText('Only an operator with Factory-Admin on client scorpio can change this list.')).toBeVisible()
  })

  test('the mock refuses changes from an operator without the admin role, as the backend does', async () => {
    writeControls({ authEnabled: true, contextAdmin: false })
    signInMock()
    await expect(areas.system.allowContext('https://contexts.example.net/c.jsonld')).rejects.toMatchObject({ kind: 'unauthorized' })
    await expect(areas.system.checkContext('https://contexts.example.net/c.jsonld')).rejects.toMatchObject({ kind: 'unauthorized' })
    await expect(areas.system.removeAllowedContext('https://contexts.example.org/factory/')).rejects.toMatchObject({ kind: 'unauthorized' })
  })

  test('with sign-in off, nobody may change the list', async () => {
    open()
    await card()
    expect(screen.getByText('Only an operator with Factory-Admin on client scorpio can change this list.')).toBeVisible()
    expect(screen.queryByRole('form', { name: 'Allow a context' })).toBeNull()
    await expect(areas.system.allowContext('https://contexts.example.net/c.jsonld')).rejects.toMatchObject({ kind: 'unauthorized' })
  })

  test('without a memory database, the list says so whatever the role', async () => {
    const read = vi.spyOn(areas.system, 'listAllowedContexts').mockResolvedValue({
      contexts: [{ url: 'https://schema.org/', source: 'built_in', removable: false, label: 'schema.org' }],
      editable: false, mayChange: false, changeRole: 'Factory-Admin on client scorpio', detail: null,
    })
    openSignedIn()
    await card()
    expect(screen.getByText(/Contexts can be added on a backend with a memory database/)).toBeVisible()
    expect(screen.queryByText(/Only an operator with/)).toBeNull()
    read.mockRestore()
  })
})

describe('bulk deletions', () => {
  const open = (controls = {}) => renderApp({ path: '/system#logs', controls: { authEnabled: false, ...controls } })
  const card = () => screen.findByRole('region', { name: 'Bulk deletions' })

  test('says when there were none', async () => {
    open()
    expect(await within(await card()).findByText('No entities were deleted by type.')).toBeVisible()
  })

  test('lists who deleted which types, how many per type and in total, and the outcome, newest first', async () => {
    const user = userEvent.setup()
    const { entities } = areas
    open()
    await within(await card()).findByText('No entities were deleted by type.')
    await entities.deleteByTypes(['Sensor'], { Sensor: 12 })
    await entities.deleteByTypes(['Component'], { Component: 18 })
    await user.click(within(await card()).getByRole('button', { name: 'Refresh' }))
    const rows = await within(await card()).findAllByRole('row')
    const [first, second] = rows.slice(1)
    expect(first).toHaveTextContent('operator')
    expect(first).toHaveTextContent('Component: 18 of 18')
    expect(first).toHaveTextContent('18')
    expect(first).toHaveTextContent('Succeeded')
    expect(second).toHaveTextContent('Sensor: 13 of 12 (changed)')
  })

  test('shows why the record has no entries', async () => {
    const { entities } = areas
    const listing = vi.spyOn(entities, 'listDeletions').mockResolvedValue({ deletions: [], detail: 'There is no memory database: bulk deletions are only written to the backend\'s log.' })
    try {
      open()
      expect(await within(await card()).findByRole('status')).toHaveTextContent('only written to the backend')
    } finally {
      listing.mockRestore()
    }
  })
})

describe('a dataspace that is not configured', () => {
  test('shows Not configured, neutral, and leaves the overall health OK', async () => {
    open({ connection: 'not_configured' })
    const health = await healthTable()
    const badge = within(checkRow('gateway')).getByText('Not configured')
    expect(badge.closest('.badge')).toHaveClass('badge--neutral')
    expect(within(health).getByText('Overall health: OK')).toBeVisible()
  })

  test('configured but unreachable stays degraded', async () => {
    open({ gatewayReachable: false })
    const health = await healthTable()
    expect(within(health).getByText('Overall health: Degraded')).toBeVisible()
  })
})
