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

import { afterEach, beforeEach, vi } from 'vitest'
import { bindArea, DataError, OPERATIONS } from '../../src/data'
import * as backend from '../../src/data/sources/backend'
import { onSessionRefused, request, TIMEOUT_MS } from '../../src/data/sources/backend/http'
import * as entitiesModule from '../../src/data/sources/backend/entities'
import { fromBackend, outboundFiles, toBackend } from '../../src/data/sources/backend/map'
import { RECONNECT_DELAYS_MS } from '../../src/data/sources/backend/runs'
import * as mock from '../../src/data/sources/mock'

/** A fake fetch answering from `routes` ("METHOD /path" → response); records each call. */
function fakeFetch(routes = {}) {
  const calls = []
  const inits = []
  const fn = vi.fn(async (url, init = {}) => {
    const { pathname, search } = new URL(url, 'http://ui.test')
    const key = `${init.method} ${pathname}`
    calls.push({ key, search, body: init.body === undefined ? undefined : JSON.parse(init.body) })
    inits.push(init)
    const route = routes[key] ?? { status: 404, body: { error: { kind: 'not_found', message: `No route ${key}` } } }
    if (route.reject) throw route.reject
    const text = route.body === undefined ? '' : typeof route.body === 'string' ? route.body : JSON.stringify(route.body)
    return new Response(route.status === 204 ? null : text, { status: route.status ?? 200, headers: route.headers })
  })
  fn.calls = calls
  fn.inits = inits
  vi.stubGlobal('fetch', fn)
  return fn
}

const runs = bindArea('runs', backend.runs)
const incidents = bindArea('incidents', backend.incidents)
const system = bindArea('system', backend.system)

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('key mapping', () => {
  test('backend answers become camelCase, recursively, without touching values', () => {
    const answer = {
      run_id: 'r1',
      data: { root_cause: 'Wear', rejected: [{ recommended_action: 'Replace', reason: 'see root_cause_x' }] },
      steps: [{ node: 'decide', output: { past_incidents: [{ incident_id: '7' }] } }],
      'urn:ngsi-ld:Machine:press-01': { latency_ms: 4 },
    }
    expect(fromBackend(answer)).toEqual({
      runId: 'r1',
      data: { rootCause: 'Wear', rejected: [{ recommendedAction: 'Replace', reason: 'see root_cause_x' }] },
      steps: [{ node: 'decide', output: { pastIncidents: [{ incidentId: '7' }] } }],
      'urn:ngsi-ld:Machine:press-01': { latencyMs: 4 },
    })
  })

  test('requests become snake_case', () => {
    expect(toBackend({ machineId: 'm', issue: 'Text with machineId inside' })).toEqual({
      machine_id: 'm',
      issue: 'Text with machineId inside',
    })
  })

  test('files keep name, type, size and the data URL', () => {
    const file = { name: 'a.png', type: 'image/png', size: 3, dataUrl: 'data:image/png;base64,AAA=', extra: 1 }
    expect(outboundFiles([file])).toEqual([{ name: 'a.png', type: 'image/png', size: 3, data_url: 'data:image/png;base64,AAA=' }])
  })
})

describe('errors', () => {
  test.each([
    [404, 'not_found'],
    [409, 'conflict'],
    [422, 'invalid'],
    [503, 'unavailable'],
  ])('a refusal with HTTP %i keeps the backend kind and message', async (status, kind) => {
    fakeFetch({ 'GET /api/agent/status/r1': { status, body: { error: { kind, message: `Refused as ${kind}.` } } } })
    const error = await runs.getRun('r1').catch((e) => e)
    expect(error).toBeInstanceOf(DataError)
    expect(error).toMatchObject({ area: 'runs', kind, message: `Refused as ${kind}.` })
  })

  test('conflict: the operation rejects with the backend message', async () => {
    const message = 'The run is running; confirming or rejecting is possible only when it is awaiting_confirmation.'
    fakeFetch({ 'POST /api/agent/confirm-resolution/r1': { status: 409, body: { error: { kind: 'conflict', message } } } })
    await expect(runs.confirmResolution('r1', { confirmed: true })).rejects.toMatchObject({ kind: 'conflict', message })
  })

  test.each([
    [401, 'unauthorized'],
    [403, 'unauthorized'],
    [404, 'not_found'],
    [409, 'conflict'],
    [422, 'invalid'],
    [500, 'unavailable'],
    [502, 'unavailable'],
  ])('HTTP %i without an error body maps to %s', async (status, kind) => {
    fakeFetch({ 'GET /api/agent/runs': { status, body: '<html>proxy error</html>' } })
    await expect(runs.listActiveRuns()).rejects.toMatchObject({ kind, message: `The backend answered HTTP ${status}.` })
  })

  test('a network failure is unavailable', async () => {
    fakeFetch({ 'GET /api/incidents': { reject: new TypeError('Failed to fetch') } })
    await expect(incidents.listIncidents({})).rejects.toMatchObject({
      area: 'incidents',
      kind: 'unavailable',
      message: 'The backend cannot be reached.',
    })
  })

  test('a backend that does not answer times out as unavailable', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('fetch', vi.fn((_url, { signal }) => new Promise((_resolve, reject) => {
      signal.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' })))
    })))
    const pending = system.getHealth().catch((e) => e)
    await vi.advanceTimersByTimeAsync(TIMEOUT_MS)
    expect(await pending).toMatchObject({ kind: 'unavailable', message: 'The backend did not answer within 15 s.' })
  })
})

describe('operations served by the backend', () => {
  const RUN = {
    run_id: 'r1', incident_id: 4, machine_id: 'urn:ngsi-ld:Machine:press-01', issue: 'Noise', status: 'awaiting_input',
    started_at: '2026-11-05T10:00:00+00:00', updated_at: '2026-11-05T10:01:00+00:00', escalation_ref: null,
  }

  test.each([
    ['listActiveRuns', [], 'GET /api/agent/runs', undefined, [RUN], [{ runId: 'r1', incidentId: 4, escalationRef: null }]],
    ['startRun', [{ machineId: 'press-01', issue: 'Noise' }], 'POST /api/agent/run', { machine_id: 'press-01', issue: 'Noise' }, { run_id: 'r1' }, { runId: 'r1' }],
    ['getRun', ['r/1'], 'GET /api/agent/status/r%2F1', undefined, { ...RUN, data: { question: 'When?' }, steps: [] }, { data: { question: 'When?' } }],
    ['clarify', ['r1', { text: 'Since Monday', files: [{ name: 'a.txt', type: 'text/plain', size: 1, dataUrl: 'data:,a' }] }], 'POST /api/agent/clarify/r1',
      { text: 'Since Monday', files: [{ name: 'a.txt', type: 'text/plain', size: 1, data_url: 'data:,a' }] }, { status: 'running' }, { status: 'running' }],
    ['confirmResolution', ['r1', { confirmed: false, text: 'Bearing was replaced last week' }], 'POST /api/agent/confirm-resolution/r1',
      { confirmed: false, text: 'Bearing was replaced last week', files: [] }, { status: 'running' }, { status: 'running' }],
    ['escalationPreflight', ['r1'], 'GET /api/agent/escalate-preflight/r1', undefined,
      { possible: false, reason: 'Not available.', recipient: null, data: [], sharing_tier: 'minimal' }, { possible: false, sharingTier: 'minimal' }],
    ['getRelatedEntities', ['r1'], 'GET /api/agent/related-entities/r1', undefined, { entities: ['urn:a'] }, { entities: ['urn:a'] }],
    ['stopRun', ['r1'], 'POST /api/agent/stop/r1', { reason: null }, { status: 'stopped' }, { status: 'stopped' }],
  ])('runs.%s', async (op, args, key, body, answer, expected) => {
    const fetch = fakeFetch({ [key]: { body: answer } })
    const result = await runs[op](...args)
    expect(fetch.calls).toEqual([{ key, search: '', body }])
    expect(result).toMatchObject(expected)
  })

  test('runs.archiveRun resolves with nothing on 204', async () => {
    const fetch = fakeFetch({ 'POST /api/agent/archive/r1': { status: 204 } })
    await expect(runs.archiveRun('r1')).resolves.toBeUndefined()
    expect(fetch.calls[0].key).toBe('POST /api/agent/archive/r1')
  })

  test('runs.sendConversationAct sends entities with the confirmation, and a refusal of their data carries what would go', async () => {
    const preview = { receiver: { id: 'b', name: 'B' }, capability: 'twin:direct', tier: 'minimal', entities: ['urn:m'], files: ['entities.json'], approval_needed: true, digest: 'd' }
    const message = 'Confirm which data goes to B first. Nothing was sent.'
    let fetch = fakeFetch({ 'POST /api/agent/conversation-act/r1': { status: 428, body: { error: { kind: 'conflict', message, details: { confirmation_needed: true, preview } } } } })
    const refused = runs.sendConversationAct('r1', { act: 'inform', text: 'Here.', entities: ['urn:m'] })
    await expect(refused).rejects.toMatchObject({ kind: 'conflict', message, details: { confirmationNeeded: true, preview: { approvalNeeded: true, digest: 'd' } } })
    expect(fetch.calls[0].body).toEqual({ act: 'inform', text: 'Here.', outcome: null, in_reply_to: null, entities: ['urn:m'] })
    fetch = fakeFetch({ 'POST /api/agent/conversation-act/r1': { body: { status: 'awaiting_machine_builder', conv_state: 'open' } } })
    await runs.sendConversationAct('r1', { act: 'inform', text: 'Here.', entities: ['urn:m'], confirmation: { digest: 'd', carryOver: true } })
    expect(fetch.calls[0].body.confirmation).toEqual({ digest: 'd', carry_over: true })
  })

  test('runs.sendConversationAct sends entities, an empty list when none are given', async () => {
    const key = 'POST /api/agent/conversation-act/r1'
    const fetch = fakeFetch({ [key]: { body: { status: 'awaiting_machine_builder', conv_state: 'open' } } })
    await runs.sendConversationAct('r1', { act: 'request', text: 'Which unit?', entities: ['urn:m', 'urn:p'] })
    await runs.sendConversationAct('r1', { act: 'inform', text: 'Noted.' })
    expect(fetch.calls.map((c) => c.body)).toEqual([
      { act: 'request', text: 'Which unit?', outcome: null, in_reply_to: null, entities: ['urn:m', 'urn:p'] },
      { act: 'inform', text: 'Noted.', outcome: null, in_reply_to: null, entities: [] },
    ])
  })

  test('runs.reopenRun reports the backend conflict', async () => {
    fakeFetch({ 'POST /api/agent/reopen/r1': { status: 409, body: { error: { kind: 'conflict', message: 'Not reopenable.' } } } })
    await expect(runs.reopenRun('r1')).rejects.toMatchObject({ kind: 'conflict', message: 'Not reopenable.' })
  })

  test('incidents.listIncidents sends the filters', async () => {
    const fetch = fakeFetch({ 'GET /api/incidents': { body: [{ id: '3', machine_id: 'm', reopened_run_id: null }] } })
    const list = await incidents.listIncidents({ machineId: 'urn:m', status: ['completed', 'stopped'], from: '2026-11-01', to: '2026-11-03' })
    expect(Object.fromEntries(new URLSearchParams(fetch.calls[0].search))).toEqual({
      machine_id: 'urn:m', status: 'completed,stopped', from: '2026-11-01', to: '2026-11-03',
    })
    expect(list).toEqual([{ id: '3', machineId: 'm', reopenedRunId: null }])
    await incidents.listIncidents({ status: 'failed' })
    await incidents.listIncidents()
    expect(fetch.calls.slice(1).map((c) => c.search)).toEqual(['?status=failed', ''])
  })

  test('incidents.getIncident and reopenIncident', async () => {
    fakeFetch({
      'GET /api/incidents/3': { body: { id: '3', trace: [{ node: 'act', output: { incident_logged: true } }] } },
      'POST /api/incidents/3/reopen': { status: 202, body: { run_id: 'r9' } },
    })
    expect(await incidents.getIncident('3')).toEqual({ id: '3', trace: [{ node: 'act', output: { incidentLogged: true } }] })
    expect(await incidents.reopenIncident('3')).toEqual({ runId: 'r9' })
  })

  test('session: an unreachable backend at load leaves the app open, and a later failure stays a failure', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('connection refused') }))
    expect(await backend.session.getAuthConfig()).toEqual({ enabled: false, provider: 'Keycloak', backendUnreachable: true })
    expect((await backend.session.getSession()).valid).toBe(false)

    fakeFetch({ 'GET /api/auth/config': { body: { enabled: true, provider: 'Keycloak' } } })
    expect((await backend.session.getAuthConfig()).enabled).toBe(true)
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('connection refused') }))
    await expect(backend.session.getSession()).rejects.toMatchObject({ kind: 'unavailable' })
    await expect(backend.session.getAuthConfig()).rejects.toMatchObject({ kind: 'unavailable' })
    await expect(backend.session.getSession()).rejects.toMatchObject({ kind: 'unavailable' })
  })

  test('system: a change refused for the role arrives as unauthorized, with the backend\'s message', async () => {
    const message = 'Only an operator with Factory-Admin on client scorpio can change the allowed contexts.'
    fakeFetch({ 'POST /api/ngsi/contexts': { status: 403, body: { error: { kind: 'unauthorized', message } } } })
    await expect(backend.system.allowContext('https://example.org/c.jsonld')).rejects.toMatchObject({ kind: 'unauthorized', message })
  })

  test('session: signing in is a navigation to the backend\'s sign-in, which returns to the given screen', async () => {
    const fetch = fakeFetch({})
    expect(await backend.session.signIn({ returnTo: '/alerts?status=open' })).toEqual({
      redirect: '/api/auth/login?return_to=%2Falerts%3Fstatus%3Dopen',
      session: null,
    })
    expect(await backend.session.signIn()).toEqual({ redirect: '/api/auth/login?return_to=%2F', session: null })
    expect(fetch.calls).toEqual([])
  })

  test('session: signing out answers the identity provider\'s end-session page, or none with sign-in off', async () => {
    const endSessionUrl = 'https://login.example.org/realms/iff/protocol/openid-connect/logout?id_token_hint=t'
    fakeFetch({ 'POST /api/auth/logout': { body: { end_session_url: endSessionUrl } } })
    expect(await backend.session.signOut()).toEqual({ endSessionUrl })
    fakeFetch({ 'POST /api/auth/logout': { body: { end_session_url: null } } })
    expect(await backend.session.signOut()).toEqual({ endSessionUrl: null })
  })

  test('system.getHealth, fresh or cached', async () => {
    const fetch = fakeFetch({
      'GET /api/diagnostics': { body: { overall: 'ok', checked_at: '2026-11-05T10:00:00+00:00', checks: [{ id: 'memory', latency_ms: 3 }] } },
    })
    expect(await system.getHealth()).toEqual({ overall: 'ok', checkedAt: '2026-11-05T10:00:00+00:00', checks: [{ id: 'memory', latencyMs: 3 }] })
    await system.getHealth({ fresh: true })
    expect(fetch.calls.map((c) => c.search)).toEqual(['', '?fresh=true'])
  })
})

describe('the session cookie and the request header', () => {
  const entities = bindArea('entities', backend.entities)

  test.each(['GET', 'POST', 'PUT', 'PATCH', 'DELETE'])('%s sends the session cookie of this origin', async (method) => {
    const fetch = fakeFetch({ [`${method} /api/x`]: { status: 204 } })
    await request('t', method, '/api/x')
    expect(fetch.inits[0].credentials).toBe('same-origin')
  })

  test.each(['POST', 'PUT', 'PATCH', 'DELETE'])('%s carries X-XANA-Request: 1', async (method) => {
    const fetch = fakeFetch({ [`${method} /api/x`]: { status: 204 } })
    await request('t', method, '/api/x', { body: { a: 1 } })
    expect(fetch.inits[0].headers['X-XANA-Request']).toBe('1')
  })

  test.each(['GET', 'HEAD'])('%s, which changes nothing, goes without it', async (method) => {
    const fetch = fakeFetch({ [`${method} /api/x`]: { status: 204 } })
    await request('t', method, '/api/x')
    expect(fetch.inits[0].headers['X-XANA-Request']).toBeUndefined()
  })

  test('the sign-out carries it, as every change does', async () => {
    const fetch = fakeFetch({ 'POST /api/auth/logout': { body: { end_session_url: null } } })
    await backend.session.signOut()
    expect(fetch.inits.map((i) => [i.headers['X-XANA-Request'], i.credentials])).toEqual([['1', 'same-origin']])
  })

  test('a 401 from a route that needs a session tells whoever listens, a 401 of the sign-out does not', async () => {
    const heard = vi.fn()
    const stop = onSessionRefused(heard)
    fakeFetch({
      'GET /api/agent/runs': { status: 401, body: { error: { kind: 'unauthorized', message: 'Sign in first: this needs a valid session.' } } },
      'POST /api/auth/logout': { status: 401, body: { error: { kind: 'unauthorized', message: 'Sign in first.' } } },
      'GET /api/incidents': { status: 404, body: { error: { kind: 'not_found', message: 'No.' } } },
    })
    await expect(runs.listActiveRuns()).rejects.toMatchObject({ kind: 'unauthorized' })
    expect(heard).toHaveBeenCalledTimes(1)
    await expect(backend.session.signOut()).rejects.toMatchObject({ kind: 'unauthorized' })
    await expect(incidents.listIncidents({})).rejects.toMatchObject({ kind: 'not_found' })
    expect(heard).toHaveBeenCalledTimes(1)
    stop()
    await runs.listActiveRuns().catch(() => {})
    expect(heard).toHaveBeenCalledTimes(1)
  })

  test('a 401 for an ended session tells whoever listens why it ended', async () => {
    const heard = vi.fn()
    const stop = onSessionRefused(heard)
    fakeFetch({
      'GET /api/agent/runs': { status: 401, body: { error: { kind: 'unauthorized', message: 'Ended.', details: { reason: 'session_idle', after_s: 28800 } } } },
    })
    await expect(runs.listActiveRuns()).rejects.toMatchObject({ kind: 'unauthorized' })
    stop()
    expect(heard).toHaveBeenCalledWith({ reason: 'session_idle', afterS: 28800 })
  })

  test('a missing request header arrives as a refusal, not as an outage', async () => {
    fakeFetch({ 'POST /api/agent/run': { status: 403, body: { error: { kind: 'forbidden', message: 'A change needs the request header X-XANA-Request: 1, which the UI sends.' } } } })
    await expect(runs.startRun({ machineId: 'm', issue: 'i' })).rejects.toMatchObject({ kind: 'unauthorized', message: expect.stringContaining('X-XANA-Request') })
  })

  describe('streams', () => {
    class Socket {
      static last = null
      constructor(url) { this.url = url; Socket.last = this }
      close() {}
      receive(message) { this.onmessage?.({ data: JSON.stringify(message) }) }
    }
    beforeEach(() => vi.stubGlobal('WebSocket', Socket))

    test('live updates closed for an ended session (4401) end as unauthorized and tell whoever listens', () => {
      const heard = vi.fn()
      const stop = onSessionRefused(heard)
      const events = []
      entities.subscribeEntities({}, (e) => events.push(e))
      Socket.last.onclose({ code: 4401 })
      stop()
      expect(events).toEqual([{ type: 'error', error: expect.objectContaining({ kind: 'unauthorized' }) }])
      expect(heard).toHaveBeenCalledTimes(1)
    })

    test('live updates refused for want of a read role say so, naming the roles', () => {
      const heard = vi.fn()
      const stop = onSessionRefused(heard)
      const events = []
      entities.subscribeEntities({}, (e) => events.push(e))
      const message = 'Live updates need Factory-Admin or Factory-Reader on client scorpio.'
      Socket.last.receive({ type: 'error', error: { kind: 'unauthorized', message } })
      Socket.last.onclose({ code: 4403 })
      stop()
      expect(events).toEqual([{ type: 'error', error: expect.objectContaining({ kind: 'unauthorized', message }) }])
      expect(heard).not.toHaveBeenCalled()
    })

    test('a run stream closed for an ended session (4401) ends as unauthorized, without reconnecting', () => {
      const heard = vi.fn()
      const stop = onSessionRefused(heard)
      const events = []
      backend.runs.subscribeRun('r1', (e) => events.push(e))
      const first = Socket.last
      first.receive({ type: 'snapshot', run: { run_id: 'r1', status: 'running', steps: [] } })
      first.onclose({ code: 4401 })
      stop()
      expect(events.at(-1)).toEqual({ type: 'error', error: expect.objectContaining({ kind: 'unauthorized' }) })
      expect(Socket.last).toBe(first)
      expect(heard).toHaveBeenCalledTimes(1)
    })
  })
})

describe('without the mock', () => {
  test('what the backend serves', () => {
    expect(backend.SERVED).toEqual({
      session: ['getAuthConfig', 'getSession', 'signIn', 'signOut', 'getFactory'],
      runs: ['listActiveRuns', 'startRun', 'getRun', 'subscribeRun', 'clarify', 'confirmResolution', 'getRelatedEntities', 'escalationPreflight', 'escalate', 'getOutboxStatus', 'sendConversationAct', 'askAgent', 'approveDataRequest', 'replyToRecommendation', 'refreshConversationStatus', 'recordMachineBuilderClose', 'reopenRun', 'stopRun', 'archiveRun'],
      incidents: ['listIncidents', 'getIncident', 'reopenIncident'],
      entities: [
        'getStats', 'listTypes', 'listAttributes', 'queryEntities', 'getEntity', 'listReferrers', 'updateAttributes', 'appendAttributes',
        'deleteAttribute', 'deleteEntity', 'importEntities', 'fetchImportDocument', 'deleteByTypes', 'countByTypes', 'listDeletions',
        'getAttributeHistory', 'getAttributeStatus', 'listTypesAt', 'queryEntitiesAt', 'subscribeEntities', 'getLiveUpdateHealth', 'getPrefixes', 'getValueHints', 'getUnits',
      ],
      alerts: ['listAlerts', 'countAlerts', 'getAlert', 'applyAlertAction', 'listEnvironments', 'listServices', 'getAlertSettings'],
      dataspace: ['getConnection', 'getConnectionConfig', 'getAccessLevels', 'connect', 'disconnect', 'listPeers', 'getPeerCapabilities', 'listCapabilityRequests', 'decideCapabilityRequest', 'setCapabilityPolicy', 'resolveNames', 'resolveBuilders', 'resolveMachines'],
      knowledgeBase: ['listDocuments', 'uploadDocument', 'getIngestJob', 'updateDescription', 'deleteDocument', 'query'],
      system: ['getHealth', 'getServiceSettings', 'saveServiceSettings', 'listAllowedContexts', 'checkContext', 'allowContext', 'removeAllowedContext'],
      streaming: ['getFlinkOverview', 'getJobBackpressure', 'getJobExceptions', 'getKafkaLag'],
      kms: ['getKmsState', 'uploadPackage', 'removePackage', 'startAction', 'getAction', 'listKmsHistory'],
      users: ['listUsers', 'createUser', 'setUserRoles', 'disableUser', 'enableUser', 'resetUserPassword', 'deleteUser', 'listUserActions'],
    })
    expect(backend.info.signInHint).toBeUndefined()
    expect(backend.session.signIn).not.toBe(mock.session.signIn)
    expect(backend.runs.startRun).not.toBe(mock.runs.startRun)
  })

  test('every operation of the interface is served, none by the mock', () => {
    const expected = Object.fromEntries(Object.entries(OPERATIONS).map(([area, ops]) => [area, [...ops].sort()]))
    const served = Object.fromEntries(Object.entries(backend.SERVED).map(([area, ops]) => [area, [...ops].sort()]))
    expect(served).toEqual(expected)
    for (const [area, ops] of Object.entries(backend.SERVED)) {
      for (const op of ops) expect(backend[area][op], `${area}.${op}`).not.toBe(mock[area][op])
    }
  })

  test('nothing in the backend source imports the mock source', () => {
    const files = Object.entries(import.meta.glob('../../src/data/sources/backend/*.js', { query: '?raw', import: 'default', eager: true }))
    expect(files.length).toBeGreaterThan(5)
    for (const [file, text] of files) expect(text, file).not.toMatch(/from\s+['"][^'"]*mock/)
  })

  test('no development controls', async () => {
    expect(backend.DevControls).toBeUndefined()
    await expect(bindArea('system', { ...backend.system, getHealth: undefined }).getHealth()).rejects.toMatchObject({ kind: 'unavailable' })
  })

  test('the machine manuals come from /api/manuals, in camelCase, without a realm or pipeline', async () => {
    fakeFetch({
      'GET /api/manuals': { status: 200, body: [{ name: 'a.pdf', status: 'done', uploaded_at: '2026-12-19T10:00:00Z', chunks: 4, description: '', error: null, job_id: 'j1', progress: null }] },
      'POST /api/manuals': { status: 202, body: { job_id: 'j2', name: 'b.pdf', status: 'queued' } },
      'GET /api/manuals/jobs/j2': { status: 200, body: { job_id: 'j2', name: 'b.pdf', status: 'processing', progress: 0.5, error: null, chunks: null } },
      'PUT /api/manuals/a%20b.pdf/description': { status: 204 },
      'DELETE /api/manuals/a%20b.pdf': { status: 204 },
      'POST /api/manuals/search': { status: 200, body: [{ document: 'a.pdf', location: 'p. 1', text: 'Oil', score: 0.9 }] },
    })
    const kb = bindArea('knowledgeBase', backend.knowledgeBase)
    expect(await kb.listDocuments()).toEqual([{ name: 'a.pdf', status: 'done', uploadedAt: '2026-12-19T10:00:00Z', chunks: 4, description: '', error: null, jobId: 'j1', progress: null }])
    expect(await kb.uploadDocument({ file: { name: 'b.pdf', type: 'application/pdf', size: 3, dataUrl: 'data:application/pdf;base64,eA==' } })).toMatchObject({ jobId: 'j2' })
    expect(await kb.getIngestJob('j2')).toMatchObject({ jobId: 'j2', status: 'processing', progress: 0.5 })
    await kb.updateDescription('a b.pdf', 'Press P-200')
    await kb.deleteDocument('a b.pdf')
    expect(await kb.query({ text: 'oil' })).toEqual([{ document: 'a.pdf', location: 'p. 1', text: 'Oil', score: 0.9 }])
    const sent = fetch.mock.calls.map(([url, init]) => [init.method, url, init.body && JSON.parse(init.body)])
    expect(sent).toContainEqual(['POST', '/api/manuals', { name: 'b.pdf', data_url: 'data:application/pdf;base64,eA==' }])
    expect(sent).toContainEqual(['PUT', '/api/manuals/a%20b.pdf/description', { description: 'Press P-200' }])
    expect(sent).toContainEqual(['POST', '/api/manuals/search', { text: 'oil', limit: 8 }])
    expect(JSON.stringify(sent)).not.toMatch(/realm|pipeline/)
  })

  test('service settings come from the backend, read-only', async () => {
    fakeFetch({ 'GET /api/config': { status: 200, body: [{ key: 'context_broker', label: 'Context broker', value: 'http://b', deployment_value: 'http://b', changed: false, editable: false }] } })
    const system = bindArea('system', backend.system)
    const [setting] = await system.getServiceSettings()
    expect(setting).toMatchObject({ key: 'context_broker', deploymentValue: 'http://b', editable: false })
    expect(fetch).toHaveBeenCalledTimes(1)
    await expect(system.saveServiceSettings({ context_broker: 'http://other' })).rejects.toMatchObject({ kind: 'conflict' })
    expect(fetch).toHaveBeenCalledTimes(1)
  })
})

describe('a decision names what the operator looked at', () => {
  const body = () => JSON.parse(fetch.mock.calls.at(-1)[1].body)

  test('a data request', async () => {
    fakeFetch({ 'POST /api/agent/approve-data-request/r': { status: 200, body: { status: 'awaiting_machine_builder' } } })
    await bindArea('runs', backend.runs).approveDataRequest('r', { approved: true, note: 'n', requestId: 'm-1' })
    expect(body()).toEqual({ approved: true, note: 'n', request_id: 'm-1' })
  })

  test('a recommendation', async () => {
    fakeFetch({ 'POST /api/agent/recommendation-reply/r': { status: 200, body: { status: 'completed' } } })
    await bindArea('runs', backend.runs).replyToRecommendation('r', { action: 'resolved', recommendationId: 'm-2' })
    expect(body()).toEqual({ action: 'resolved', message: '', recommendation_id: 'm-2' })
  })
})

describe('the incident agent\'s answer', () => {
  test.each([['outbox', 'outbox'], ['inbox', 'inbox'], [null, null]])('show_messages %s becomes showMessages %s', async (shown, expected) => {
    const fetch = fakeFetch({ 'POST /api/agent/ask/r': { body: { reply: 'Here they are.', show_messages: shown } } })
    const answer = await runs.askAgent('r', 'Show me what we sent')
    expect(fetch.calls).toEqual([{ key: 'POST /api/agent/ask/r', search: '', body: { message: 'Show me what we sent' } }])
    expect(answer).toEqual({ reply: 'Here they are.', showMessages: expected })
  })
})

describe('dataspace', () => {
  const dataspace = bindArea('dataspace', backend.dataspace)
  const lastCall = () => {
    const [url, options] = fetch.mock.calls.at(-1)
    return { url, method: options.method, body: options.body && JSON.parse(options.body) }
  }

  test('a policy is sent in the gateway\'s words', async () => {
    for (const [action, sent] of [['grant', 'approve'], ['deny', 'deny'], ['reset', 'reset']]) {
      fakeFetch({ 'POST /api/gateway/capabilities/policy': { status: 200, body: { status: 'default' } } })
      await dataspace.setCapabilityPolicy({ peerId: 'urn:p', capability: 'twin:history', action })
      expect(lastCall().body).toEqual({ consumer_id: 'urn:p', capability: 'twin:history', action: sent })
    }
  })

  test('an unknown policy action is refused without a request', async () => {
    fakeFetch({})
    await expect(dataspace.setCapabilityPolicy({ peerId: 'p', capability: 'c', action: 'maybe' })).rejects.toMatchObject({ kind: 'invalid' })
    expect(fetch).not.toHaveBeenCalled()
  })

  test('a decision is sent as approve or deny, with a peer identifier encoded', async () => {
    fakeFetch({
      'PATCH /api/gateway/capabilities/requests/a%2Fb': { status: 200, body: { id: 'a/b', status: 'denied' } },
    })
    await dataspace.decideCapabilityRequest('a/b', { approved: false, note: 'No' })
    expect(lastCall().body).toEqual({ action: 'deny', note: 'No' })
  })

  test('answers keyed by an identifier keep the identifier', async () => {
    fakeFetch({
      'POST /api/ifric/resolve': { status: 200, body: { urn_with_under_score: 'Name' } },
      'POST /api/ifric/resolve-builders': { status: 200, body: { machine_1_a: 'Builder' } },
    })
    expect(await dataspace.resolveNames(['urn_with_under_score'])).toEqual({ urn_with_under_score: 'Name' })
    expect(lastCall().body).toEqual({ ids: ['urn_with_under_score'] })
    expect(await dataspace.resolveBuilders(['machine_1_a'])).toEqual({ machine_1_a: 'Builder' })
    expect(lastCall().body).toEqual({ machine_ids: ['machine_1_a'] })
  })

  test('connecting without a secret sends none, and a refusal keeps its kind', async () => {
    fakeFetch({
      'POST /api/gateway/connect': { status: 401, body: { error: { kind: 'unauthorized', message: 'The dataspace rejected the credential.' } } },
    })
    await expect(dataspace.connect()).rejects.toMatchObject({ kind: 'unauthorized', message: 'The dataspace rejected the credential.' })
    expect(lastCall().body).toEqual({ secret: null })
  })
})

describe('entities', () => {
  const entities = bindArea('entities', backend.entities)

  test('attribute names reach the screen exactly as the broker gave them', async () => {
    const entity = { id: 'urn:m', type: 'T', max_temp: { type: 'Property', value: 1, sub_attr: { type: 'Property', value: 2 } }, 'https://x.example/a_b': { type: 'Property', value: 3 } }
    fakeFetch({ 'GET /api/ngsi/entities/urn%3Am': { body: entity }, 'GET /api/ngsi/entities': { body: [entity] } })
    expect(await entities.getEntity('urn:m')).toEqual(entity)
    expect(await entities.queryEntities({ type: 'T' })).toEqual([entity])
  })

  test('entities asked for in the same task are read in one request; one alone by its own', async () => {
    const a = { id: 'urn:a', type: 'T' }
    const b = { id: 'urn:b', type: 'T' }
    const fn = fakeFetch({ 'POST /api/ngsi/entities-by-id': { body: { 'urn:a': a, 'urn:b': b } }, 'GET /api/ngsi/entities/urn%3Aa': { body: a } })
    const [gotA, gotB, gotAAgain, missing] = await Promise.allSettled([
      entities.getEntity('urn:a'), entities.getEntity('urn:b'), entities.getEntity('urn:a'), entities.getEntity('urn:none'),
    ])
    expect([gotA.value, gotB.value, gotAAgain.value]).toEqual([a, b, a])
    expect(missing.reason).toMatchObject({ kind: 'not_found' })
    expect(fn.calls[0]).toMatchObject({ key: 'POST /api/ngsi/entities-by-id', body: { ids: ['urn:a', 'urn:b', 'urn:none'] } })
    // the one the answer left out was read on its own, and said not found there
    expect(fn.calls.slice(1).map((c) => c.key)).toEqual(['GET /api/ngsi/entities/urn%3Anone'])
    expect(await entities.getEntity('urn:a')).toEqual(a)
    expect(fn.calls.at(-1).key).toBe('GET /api/ngsi/entities/urn%3Aa')
  })

  test('an entity the answer for many latest states leaves out has no states, as when read alone', async () => {
    const fn = fakeFetch({
      'POST /api/ngsi/attr-status-by-id': { body: { 'urn:a': { x: { deleted: false } } } },
      'GET /api/ngsi/attr-status': { body: {} },
    })
    const [a, b] = await Promise.all([entities.getAttributeStatus('urn:a'), entities.getAttributeStatus('urn:b')])
    expect(a).toEqual({ x: { deleted: false } })
    expect(b).toEqual({})
    expect(fn.calls.at(-1)).toMatchObject({ key: 'GET /api/ngsi/attr-status', search: '?entity_id=urn%3Ab' })
  })

  test('many entities go in requests of at most 100 IDs, and a prototype name is not taken for an answer', async () => {
    const ids = Array.from({ length: 150 }, (_, i) => `urn:n:${i}`)
    const fn = fakeFetch({ 'POST /api/ngsi/entities-by-id': { body: {} } })
    const answers = await Promise.allSettled([...ids, 'toString'].map((id) => entities.getEntity(id)))
    expect(fn.calls.filter((c) => c.key.startsWith('POST')).map((c) => c.body.ids.length)).toEqual([100, 51])
    expect(answers.at(-1).reason).toMatchObject({ kind: 'not_found' })
  })

  test('an entity the broker refuses among others gets the reason of the broker, as when read alone', async () => {
    const a = { id: 'urn:a', type: 'T' }
    fakeFetch({
      'POST /api/ngsi/entities-by-id': { body: { 'urn:a': a } },
      'GET /api/ngsi/entities/not%20a%20uri': { status: 422, body: { error: { kind: 'invalid', message: 'id is not a URI' } } },
    })
    const [gotA, refused] = await Promise.allSettled([entities.getEntity('urn:a'), entities.getEntity('not a uri')])
    expect(gotA.value).toEqual(a)
    expect(refused.reason).toMatchObject({ kind: 'invalid', message: 'id is not a URI' })
  })

  test('a request for many that fails or does not answer in time fails no caller its single read would not', async () => {
    const a = { id: 'urn:a', type: 'T' }
    const b = { id: 'urn:b', type: 'T' }
    const fn = fakeFetch({
      'POST /api/ngsi/entities-by-id': { reject: new DOMException('The operation was aborted.', 'AbortError') },
      'GET /api/ngsi/entities/urn%3Aa': { body: a },
      'GET /api/ngsi/entities/urn%3Ab': { body: b },
    })
    const [gotA, gotB, gotNone] = await Promise.allSettled([entities.getEntity('urn:a'), entities.getEntity('urn:b'), entities.getEntity('urn:none')])
    expect([gotA.value, gotB.value]).toEqual([a, b])
    expect(gotNone.reason).toMatchObject({ kind: 'not_found' })
    expect(fn.calls.map((c) => c.key)).toEqual([
      'POST /api/ngsi/entities-by-id', 'GET /api/ngsi/entities/urn%3Aa', 'GET /api/ngsi/entities/urn%3Ab', 'GET /api/ngsi/entities/urn%3Anone',
    ])
  })

  test('an answer for many that is no object of answers is no answer: each is read on its own', async () => {
    const a = { id: 'urn:a', type: 'T' }
    for (const answer of [{ body: '' }, { status: 204 }, { body: 'null' }]) {
      fakeFetch({ 'POST /api/ngsi/entities-by-id': answer, 'GET /api/ngsi/entities/urn%3Aa': { body: a } })
      const settled = Promise.allSettled([entities.getEntity('urn:a'), entities.getEntity('urn:b')])
      const result = await Promise.race([settled, new Promise((resolve) => setTimeout(() => resolve('hung'), 500))])
      expect(result).not.toBe('hung')
      expect(result[0].value).toEqual(a)
      expect(result[1].reason).toMatchObject({ kind: 'not_found' })
    }
  })

  test('the reads again on their own go a few at once', async () => {
    let running = 0
    let most = 0
    const fn = vi.fn(async (url, init = {}) => {
      if (init.method === 'POST') return new Response(JSON.stringify({ error: { kind: 'unavailable', message: 'down' } }), { status: 502 })
      running += 1
      most = Math.max(most, running)
      await new Promise((resolve) => setTimeout(resolve, 5))
      running -= 1
      const id = decodeURIComponent(new URL(url, 'http://ui.test').pathname.split('/').pop())
      return new Response(JSON.stringify({ id, type: 'T' }), { status: 200 })
    })
    vi.stubGlobal('fetch', fn)
    const ids = Array.from({ length: 30 }, (_, i) => `urn:n:${i}`)
    const answers = await Promise.all(ids.map((id) => entities.getEntity(id)))
    expect(answers.map((x) => x.id)).toEqual(ids)
    expect(most).toBe(entitiesModule.SINGLE_READS)
  })

  test('a refusal of the whole request reaches every caller without reading each again', async () => {
    const fn = fakeFetch({ 'POST /api/ngsi/entities-by-id': { status: 401, body: { error: { kind: 'unauthorized', message: 'Sign in again.' } } } })
    const answers = await Promise.allSettled([entities.getEntity('urn:a'), entities.getEntity('urn:b')])
    expect(answers.map((x) => x.reason?.kind)).toEqual(['unauthorized', 'unauthorized'])
    expect(fn.calls.map((c) => c.key)).toEqual(['POST /api/ngsi/entities-by-id'])
  })

  test('the bound on reads at once is shared by entities and latest states and by every task', async () => {
    let running = 0
    let most = 0
    const fn = vi.fn(async (url, init = {}) => {
      if (init.method === 'POST') return new Response(JSON.stringify({ error: { kind: 'unavailable', message: 'down' } }), { status: 502 })
      running += 1
      most = Math.max(most, running)
      await new Promise((resolve) => setTimeout(resolve, 5))
      running -= 1
      return new Response(JSON.stringify(url.includes('attr-status') ? {} : { id: 'x', type: 'T' }), { status: 200 })
    })
    vi.stubGlobal('fetch', fn)
    const ids = Array.from({ length: 20 }, (_, i) => `urn:n:${i}`)
    const first = Promise.all([...ids.map((id) => entities.getEntity(id)), ...ids.map((id) => entities.getAttributeStatus(id))])
    await new Promise((resolve) => setTimeout(resolve, 0))
    const second = Promise.all(ids.map((id) => entities.getEntity(`${id}:b`)))
    await Promise.all([first, second])
    expect(most).toBe(entitiesModule.SINGLE_READS)
  })

  test('searches for referring entities go out two at once, and a failed one frees its place', async () => {
    let running = 0
    let most = 0
    vi.stubGlobal('fetch', vi.fn(async (url) => {
      running += 1
      most = Math.max(most, running)
      await new Promise((resolve) => setTimeout(resolve, 5))
      running -= 1
      const failing = url.includes('urn%3An%3A0')
      return new Response(JSON.stringify(failing ? { error: { kind: 'unavailable', message: 'down' } } : []), { status: failing ? 502 : 200 })
    }))
    const answers = await Promise.allSettled(Array.from({ length: 6 }, (_, i) => entities.listReferrers(`urn:n:${i}`)))
    expect(answers.map((a) => a.status)).toEqual(['rejected', ...Array(5).fill('fulfilled')])
    expect(most).toBe(entitiesModule.REFERRER_SEARCHES)
  })

  test('a malformed ID among others fails only itself', async () => {
    const a = { id: 'urn:a', type: 'T' }
    fakeFetch({
      'POST /api/ngsi/entities-by-id': { status: 422, body: { error: { kind: 'invalid', message: 'ids.1: Input should be a valid string' } } },
      'GET /api/ngsi/entities/urn%3Aa': { body: a },
      'GET /api/ngsi/entities/42': { status: 404, body: { error: { kind: 'not_found', message: 'There is no entity 42.' } } },
    })
    const [gotA, bad] = await Promise.allSettled([entities.getEntity('urn:a'), entities.getEntity(42)])
    expect(gotA.value).toEqual(a)
    expect(bad.status).toBe('rejected')
  })

  test('once a read again on its own gets no answer, the ones still waiting fail with it', async () => {
    const fn = vi.fn(async (url, init = {}) => {
      if (init.method === 'POST') return new Response(JSON.stringify({ error: { kind: 'unavailable', message: 'down' } }), { status: 502 })
      throw new DOMException('The operation was aborted.', 'AbortError')
    })
    vi.stubGlobal('fetch', fn)
    const ids = Array.from({ length: 30 }, (_, i) => `urn:n:${i}`)
    const answers = await Promise.allSettled(ids.map((id) => entities.getEntity(id)))
    expect(answers.every((x) => x.status === 'rejected' && x.reason.kind === 'unavailable')).toBe(true)
    // the batch, and no more single reads than were already on their way
    expect(fn.mock.calls.length).toBeLessThanOrEqual(1 + entitiesModule.SINGLE_READS)
  })

  test('a failure answered for one entity fails no other', async () => {
    const fn = vi.fn(async (url, init = {}) => {
      if (init.method === 'POST') return new Response(JSON.stringify({ error: { kind: 'unavailable', message: 'down' } }), { status: 502 })
      const id = decodeURIComponent(new URL(url, 'http://ui.test').pathname.split('/').pop())
      if (id === 'urn:bad') return new Response(JSON.stringify({ error: { kind: 'unavailable', message: 'Context broker failed (HTTP 500).' } }), { status: 502 })
      return new Response(JSON.stringify({ id, type: 'T' }), { status: 200 })
    })
    vi.stubGlobal('fetch', fn)
    const ids = ['urn:bad', ...Array.from({ length: 10 }, (_, i) => `urn:n:${i}`)]
    const answers = await Promise.allSettled(ids.map((id) => entities.getEntity(id)))
    expect(answers[0].reason).toMatchObject({ message: 'Context broker failed (HTTP 500).' })
    expect(answers.slice(1).map((x) => x.value?.id)).toEqual(ids.slice(1))
  })

  test('attribute states asked for together are read in one request, and a failure reaches every caller', async () => {
    const fn = fakeFetch({ 'POST /api/ngsi/attr-status-by-id': { body: { 'urn:a': { x: { deleted: false } }, 'urn:b': {} } } })
    const [a, b] = await Promise.all([entities.getAttributeStatus('urn:a'), entities.getAttributeStatus('urn:b')])
    expect(a).toEqual({ x: { deleted: false } })
    expect(b).toEqual({})
    expect(fn).toHaveBeenCalledTimes(1)
    // the request for many fails, and so do the single reads: every caller gets the error of its single read
    fakeFetch({
      'POST /api/ngsi/attr-status-by-id': { status: 502, body: { error: { kind: 'unavailable', message: 'down' } } },
      'GET /api/ngsi/attr-status': { status: 502, body: { error: { kind: 'unavailable', message: 'still down' } } },
    })
    const failed = await Promise.allSettled([entities.getAttributeStatus('urn:a'), entities.getAttributeStatus('urn:b')])
    expect(failed.map((r) => r.status)).toEqual(['rejected', 'rejected'])
    expect(failed[0].reason).toMatchObject({ kind: 'unavailable', message: 'still down' })
  })

  test('edits send attribute names unchanged, to the entity encoded as one path segment', async () => {
    const fn = fakeFetch({ 'PATCH /api/ngsi/entities/urn%3Am%2Fx/attrs': { status: 204 } })
    await entities.updateAttributes('urn:m/x', { maxTemp_a: { value: 1 } })
    expect(fn.calls[0].body).toEqual({ maxTemp_a: { value: 1 } })
  })

  test('query parameters', async () => {
    const fn = fakeFetch({ 'GET /api/ngsi/entities': { body: [] }, 'GET /api/ngsi/timeshift/entities': { body: [] } })
    await entities.queryEntities({ type: 'T', idPattern: 'urn:.*', q: 'a==1', limit: 5 })
    expect(new URLSearchParams(fn.calls[0].search).get('id_pattern')).toBe('urn:.*')
    await entities.queryEntitiesAt('2026-01-01T00:00:00Z', { type: 'T' })
    expect(new URLSearchParams(fn.calls[1].search).get('at')).toBe('2026-01-01T00:00:00Z')
  })

  test('paging, attributes and has-attribute go to the backend, and the total comes back', async () => {
    const fn = fakeFetch({ 'GET /api/ngsi/entities': { body: [{ id: 'urn:a', type: 'T' }], headers: { 'X-Total-Count': '23' } } })
    const found = await entities.queryEntities({ type: 'T', limit: 5, offset: 10, attrs: 'a,b', hasAttr: 'c' })
    const params = new URLSearchParams(fn.calls[0].search)
    expect([params.get('offset'), params.get('attrs'), params.get('has_attr'), params.get('limit')]).toEqual(['10', 'a,b', 'c', '5'])
    expect(found.total).toBe(23)
  })

  test('without a total header there is no total', async () => {
    fakeFetch({ 'GET /api/ngsi/entities': { body: [] } })
    expect((await entities.queryEntities({ type: 'T' })).total).toBeUndefined()
  })

  test('the past keeps its limit: no paging or attributes are sent', async () => {
    const fn = fakeFetch({ 'GET /api/ngsi/timeshift/entities': { body: [] } })
    await entities.queryEntitiesAt('2026-01-01T00:00:00Z', { type: 'T', offset: 10, attrs: 'a', hasAttr: 'c' })
    const params = new URLSearchParams(fn.calls[0].search)
    expect([params.get('offset'), params.get('attrs'), params.get('has_attr')]).toEqual([null, null, null])
  })

  test('deleting names the attribute as a parameter, as it may be an IRI', async () => {
    const fn = fakeFetch({ 'DELETE /api/ngsi/entities/urn%3Am/attrs': { status: 204 } })
    await entities.deleteAttribute('urn:m', 'https://x.example/a', { subAttribute: 'https://x.example/b' })
    const params = new URLSearchParams(fn.calls[0].search)
    expect(params.get('name')).toBe('https://x.example/a')
    expect(params.get('sub_attribute')).toBe('https://x.example/b')
  })

  test('edits at a path of sub-attributes send name and one path parameter per level, with the fragment as body', async () => {
    const fn = fakeFetch({
      'PATCH /api/ngsi/entities/urn%3Am/attrs': { status: 204 },
      'POST /api/ngsi/entities/urn%3Am/attrs': { status: 204 },
      'DELETE /api/ngsi/entities/urn%3Am/attrs': { status: 204 },
      'GET /api/ngsi/history': { body: [] },
    })
    await entities.updateAttributes('urn:m', { 'https://x.example/a': { value: 1 } }, { path: ['b', 'c'] })
    await entities.appendAttributes('urn:m', { 'https://x.example/a': { d: { type: 'Property', value: 2 } } }, { path: ['b'] })
    await entities.deleteAttribute('urn:m', 'https://x.example/a', { path: ['b', 'c'] })
    await entities.getAttributeHistory('urn:m', 'https://x.example/a', { path: ['b', 'c'] })
    const params = fn.calls.map((c) => new URLSearchParams(c.search))
    expect(params.map((p) => [p.get('name') ?? p.get('attribute'), p.getAll('path')])).toEqual([
      ['https://x.example/a', ['b', 'c']], ['https://x.example/a', ['b']], ['https://x.example/a', ['b', 'c']], ['https://x.example/a', ['b', 'c']],
    ])
    expect(fn.calls[0].body).toEqual({ 'https://x.example/a': { value: 1 } })
    expect(params[2].get('sub_attribute')).toBeNull()
  })

  test('a sub-attribute added to an attribute itself sends its name and no path parameter', async () => {
    const fn = fakeFetch({ 'POST /api/ngsi/entities/urn%3Am/attrs': { status: 204 } })
    await entities.appendAttributes('urn:m', { 'https://x.example/a': { d: { type: 'Property', value: 2 } } }, { sub: true })
    const params = new URLSearchParams(fn.calls[0].search)
    expect([params.get('name'), params.getAll('path')]).toEqual(['https://x.example/a', []])
    expect(fn.calls[0].body).toEqual({ 'https://x.example/a': { d: { type: 'Property', value: 2 } } })
  })

  test('without a path, edits send no path parameter', async () => {
    const fn = fakeFetch({ 'PATCH /api/ngsi/entities/urn%3Am/attrs': { status: 204 } })
    await entities.updateAttributes('urn:m', { a: { value: 1 } })
    expect(fn.calls[0].search).toBe('')
  })

  test('the configured context\'s prefixes', async () => {
    fakeFetch({ 'GET /api/ngsi/prefixes': { body: { prefixes: [{ prefix: 'pumps', namespace: 'http://opcfoundation.org/UA/Pumps/' }], detail: null } } })
    expect(await entities.getPrefixes()).toEqual({ prefixes: [{ prefix: 'pumps', namespace: 'http://opcfoundation.org/UA/Pumps/' }], detail: null })
  })

  test('delete by type: the count first, then the delete with the confirmed counts, type names untouched', async () => {
    const type = 'https://example.org/types/Snake_case_Type'
    const { calls } = fakeFetch({
      'POST /api/ngsi/count-by-types': { body: { types: [{ type, count: 2 }], total: 2 } },
      'POST /api/ngsi/delete-by-types': { body: [{ type, count: 2, expected: 2 }] },
      'GET /api/ngsi/deletions': { body: { deletions: [{ at: '2026-12-07T23:00:00+00:00', requestedBy: 'op', types: [{ type, expected: 2, count: 2 }], total: 2, outcome: 'succeeded', message: null }], detail: null } },
    })
    expect(await entities.countByTypes(type)).toEqual({ types: [{ type, count: 2 }], total: 2 })
    expect(calls.at(-1).body).toEqual({ types: [type] })
    expect(await entities.deleteByTypes([type], { [type]: 2 })).toEqual([{ type, count: 2, expected: 2 }])
    expect(calls.at(-1).body).toEqual({ types: [type], expected: { [type]: 2 } })
    await entities.deleteByTypes([type])
    expect(calls.at(-1).body).toEqual({ types: [type] })
    expect((await entities.listDeletions()).deletions[0].requestedBy).toBe('op')
  })

  test('a partial import (207) is a result, not an error', async () => {
    const rows = [{ id: 'urn:a', result: 'failed', reason: 'no' }, { id: 'urn:b', result: 'created', reason: null }]
    fakeFetch({ 'POST /api/ngsi/import': { status: 207, body: rows } })
    expect(await entities.importEntities([{}, {}])).toEqual(rows)
  })

  test('a stopped service keeps the backend kind and message', async () => {
    fakeFetch({ 'GET /api/ngsi/history': { status: 502, body: { error: { kind: 'unavailable', message: 'The history service (PostgREST) cannot be reached (ConnectError).' } } } })
    await expect(entities.getAttributeHistory('urn:a', 'b')).rejects.toMatchObject({ kind: 'unavailable', message: expect.stringContaining('PostgREST') })
  })
})

describe('alerts', () => {
  const alerts = bindArea('alerts', backend.alerts)

  test('filters go as parameters, and keys under attributes stay', async () => {
    const answer = { alerts: [{ id: 'a', attributes: { ip_address: 'x' } }], total: 1, bySeverity: { major: 1 }, page: 1, pageSize: 50 }
    const fn = fakeFetch({ 'GET /api/alerta/alerts': { body: answer } })
    expect(await alerts.listAlerts({ status: ['open', 'ack'], severity: 'major', text: 'urn:x', pageSize: 50 })).toEqual(answer)
    const params = new URLSearchParams(fn.calls[0].search)
    expect(params.get('status')).toBe('open,ack')
    expect(params.get('text')).toBe('urn:x')
    expect(params.get('page_size')).toBe('50')
  })

  test('an action goes to the alert, and a conflict keeps its message', async () => {
    const fn = fakeFetch({ 'PUT /api/alerta/alert/a%2Fb/action': { status: 409, body: { error: { kind: 'conflict', message: 'alert is already in ack status' } } } })
    await expect(alerts.applyAlertAction('a/b', { action: 'ack', text: 'n' })).rejects.toMatchObject({ kind: 'conflict', message: 'alert is already in ack status' })
    expect(fn.calls[0].body).toEqual({ action: 'ack', text: 'n' })
  })

  test('the refresh interval comes from the backend', async () => {
    fakeFetch({ 'GET /api/alerta/config': { body: { refresh_interval_s: 45 } } })
    expect(await alerts.getAlertSettings()).toEqual({ refreshIntervalS: 45 })
  })
})

describe('live updates', () => {
  class Socket {
    static last = null
    constructor(url) { this.url = url; this.closed = false; Socket.last = this }
    close() { this.closed = true; this.onclose?.({ code: 1000 }) }
    receive(message) { this.onmessage?.({ data: typeof message === 'string' ? message : JSON.stringify(message) }) }
  }
  const entities = bindArea('entities', backend.entities)
  beforeEach(() => vi.stubGlobal('WebSocket', Socket))

  test('a change becomes an update event, with attribute names unchanged', () => {
    const events = []
    entities.subscribeEntities({ ids: ['urn:a', 'urn:b'] }, (e) => events.push(e))
    expect(decodeURIComponent(Socket.last.url)).toContain('/api/ngsi/ws?ids=urn:a,urn:b')
    Socket.last.receive({ type: 'keepalive' })
    Socket.last.receive('not json')
    Socket.last.receive({ type: 'update', entity_id: 'urn:a', attributes: { max_temp: { value: 1 } } })
    expect(events).toEqual([{ type: 'update', entityId: 'urn:a', attributes: { max_temp: { value: 1 } } }])
  })

  test('a lost stream gives one error event, and then nothing', () => {
    const events = []
    entities.subscribeEntities({}, (e) => events.push(e))
    Socket.last.onerror({})
    Socket.last.onclose({ code: 1006 })
    Socket.last.receive({ type: 'update', entity_id: 'urn:a', attributes: {} })
    expect(events).toHaveLength(1)
    expect(events[0]).toMatchObject({ type: 'error', error: { kind: 'unavailable' } })
  })

  test('unsubscribing closes the stream, with no events after it', () => {
    const events = []
    const stop = entities.subscribeEntities({ type: 'T' }, (e) => events.push(e))
    expect(Socket.last.url).toContain('type=T')
    stop()
    expect(Socket.last.closed).toBe(true)
    expect(events).toEqual([])
  })

  test('hints come from the backend, in interface terms', async () => {
    const fn = fakeFetch({ 'GET /api/shacl/hints': { body: { hint_type: 'range', values: [], minimum: 1, maximum: 2, minimum_exclusive: false, maximum_exclusive: true, datatype: null, detail: null } } })
    expect(await entities.getValueHints({ entityType: 'https://x/T', attribute: 'a' })).toMatchObject({ hintType: 'range', maximumExclusive: true })
    expect(new URLSearchParams(fn.calls[0].search).get('entity_type')).toBe('https://x/T')
  })

  test('health keeps the status and detail', async () => {
    fakeFetch({ 'GET /api/ngsi/subscription-health': { body: { status: 'unavailable', state: 'refused', detail: 'No role', expires_at: null } } })
    expect(await entities.getLiveUpdateHealth()).toMatchObject({ status: 'unavailable', detail: 'No role' })
  })
})

// ── Run stream ────────────────────────────────────────────────────────────

class FakeSocket {
  static instances = []
  constructor(url) {
    this.url = url
    this.closed = false
    FakeSocket.instances.push(this)
  }
  close() {
    this.closed = true
  }
  receive(event) {
    this.onmessage?.({ data: JSON.stringify(event) })
  }
  drop(code = 1006) {
    this.onclose?.({ code })
  }
}

describe('run stream', () => {
  let events
  const SNAPSHOT = { type: 'snapshot', run: { run_id: 'r1', status: 'running', steps: [] } }

  beforeEach(() => {
    vi.useFakeTimers()
    FakeSocket.instances = []
    vi.stubGlobal('WebSocket', FakeSocket)
    events = []
  })

  const socket = () => FakeSocket.instances.at(-1)
  const subscribe = () => backend.runs.subscribeRun('r1', (e) => events.push(e))

  test('opens the run stream on the page host and forwards snapshot, steps and status in order', () => {
    subscribe()
    expect(socket().url).toBe(`ws://${location.host}/ws/run/r1`)
    socket().receive(SNAPSHOT)
    socket().receive({ type: 'step', node: 'observe', input: {}, output: { machine_found: true }, at: '2026-11-05T10:00:00Z', round: 1 })
    socket().receive({ type: 'keepalive', at: '2026-11-05T10:00:20Z' })
    socket().receive({ type: 'status', status: 'awaiting_input', data: { question: 'When?' }, summary: { incident_id: 5 } })
    expect(events).toEqual([
      { type: 'snapshot', run: { runId: 'r1', status: 'running', steps: [] } },
      { type: 'step', node: 'observe', input: {}, output: { machineFound: true }, at: '2026-11-05T10:00:00Z', round: 1 },
      { type: 'status', status: 'awaiting_input', data: { question: 'When?' }, summary: { incidentId: 5 } },
    ])
  })

  test('a dropped connection reports reconnecting and recovers with a fresh snapshot', () => {
    subscribe()
    socket().receive(SNAPSHOT)
    socket().drop()
    expect(events.at(-1)).toEqual({ type: 'connection', state: 'reconnecting' })
    expect(FakeSocket.instances).toHaveLength(1)
    vi.advanceTimersByTime(RECONNECT_DELAYS_MS[0])
    expect(FakeSocket.instances).toHaveLength(2)
    socket().receive({ type: 'snapshot', run: { run_id: 'r1', status: 'awaiting_input', steps: [{ node: 'observe' }] } })
    expect(events.at(-1)).toEqual({ type: 'snapshot', run: { runId: 'r1', status: 'awaiting_input', steps: [{ node: 'observe' }] } })
  })

  test('reconnects with increasing delays while the backend is away, then resets them', () => {
    subscribe()
    socket().receive(SNAPSHOT)
    const waits = []
    for (let i = 0; i < 7; i++) {
      const before = FakeSocket.instances.length
      socket().drop()
      let waited = 0
      while (FakeSocket.instances.length === before) {
        vi.advanceTimersByTime(100)
        waited += 100
      }
      waits.push(waited)
    }
    expect(waits).toEqual([500, 1000, 2000, 4000, 8000, 8000, 8000])
    socket().receive(SNAPSHOT)
    socket().drop()
    vi.advanceTimersByTime(500)
    expect(FakeSocket.instances).toHaveLength(9)
  })

  test('an archived run ends the stream with not_found and no reconnect', () => {
    subscribe()
    socket().receive(SNAPSHOT)
    socket().receive({ type: 'error', error: { kind: 'not_found', message: 'Run r1 was archived.' } })
    socket().drop(4404)
    expect(events.at(-1)).toEqual({ type: 'error', error: expect.objectContaining({ kind: 'not_found', message: 'Run r1 was archived.' }) })
    expect(events.at(-1).error).toBeInstanceOf(DataError)
    expect(events.filter((e) => e.type === 'error')).toHaveLength(1)
    vi.advanceTimersByTime(60_000)
    expect(FakeSocket.instances).toHaveLength(1)
  })

  test('close code 4404 alone also ends the stream as not_found', () => {
    subscribe()
    socket().drop(4404)
    expect(events).toEqual([{ type: 'error', error: expect.objectContaining({ kind: 'not_found' }) }])
  })

  test('a stream that never opens reports unavailable instead of waiting forever', () => {
    subscribe()
    socket().drop(1006)
    expect(events).toEqual([{ type: 'error', error: expect.objectContaining({ kind: 'unavailable' }) }])
    vi.advanceTimersByTime(60_000)
    expect(FakeSocket.instances).toHaveLength(1)
  })

  test('unsubscribe closes the socket and cancels a pending reconnect', () => {
    const unsubscribe = subscribe()
    socket().receive(SNAPSHOT)
    socket().drop()
    unsubscribe()
    vi.advanceTimersByTime(60_000)
    expect(FakeSocket.instances).toHaveLength(1)
    const again = subscribe()
    again()
    expect(socket().closed).toBe(true)
  })
})
