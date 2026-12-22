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

// The data-interface shape tests, run against the backend source with answers
// recorded from a real backend (scripts/record-backend-fixtures.mjs).
import { readdirSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, vi } from 'vitest'
import { bindArea } from '../../src/data'
import { SHAPES } from '../../src/data/interface'
import { checkShape } from '../../src/data/shape'
import * as backend from '../../src/data/sources/backend'

const DIR = resolve(__dirname, 'backend-fixtures')
const fixtures = Object.fromEntries(
  readdirSync(DIR).map((file) => [file.replace(/\.json$/, ''), JSON.parse(readFileSync(resolve(DIR, file), 'utf8'))]),
)

/** Arguments per operation; identifiers come from the recorded requests. */
const ARGS = {
  'runs.listActiveRuns': () => [],
  'runs.startRun': () => [{ machineId: 'laser-cutter-01', issue: 'Cut edges show burrs since this morning' }],
  'runs.getRun': (f) => [f.body.run_id],
  'runs.clarify': () => ['r', { text: 'The nozzle was changed at 8:00.' }],
  'runs.confirmResolution': () => ['r', { confirmed: true }],
  'runs.escalationPreflight': () => ['r'],
  'runs.getRelatedEntities': () => ['r'],
  'runs.escalate': () => ['r'],
  'runs.getOutboxStatus': () => ['r'],
  'runs.sendConversationAct': () => ['r', { act: 'inform', text: 'Recorded' }],
  'runs.askAgent': () => ['r', 'A question'],
  'runs.approveDataRequest': () => ['r', { approved: true }],
  'runs.replyToRecommendation': () => ['r', { action: 'still_failing' }],
  'runs.refreshConversationStatus': () => ['r'],
  'runs.recordMachineBuilderClose': () => ['r', { outcome: 'resolved', reason: 'Recorded' }],
  'runs.reopenRun': () => ['r'],
  'runs.stopRun': () => ['r'],
  'runs.archiveRun': () => ['r'],
  'incidents.listIncidents': () => [{}],
  'incidents.getIncident': (f) => [f.body.id],
  'incidents.reopenIncident': () => ['1'],
  'system.getHealth': () => [{ fresh: true }],
  'system.getServiceSettings': () => [],
  'system.listAllowedContexts': () => [],
  'system.checkContext': () => ['http://example.org/c.jsonld'],
  'system.allowContext': () => ['https://example.org/c.jsonld'],
  'system.removeAllowedContext': () => ['https://example.org/c.jsonld'],
  'streaming.getFlinkOverview': () => [{ fresh: true }],
  'streaming.getJobBackpressure': (f) => [f.body.job_id],
  // Generated from the backend's routes with stand-ins for Flink's REST interface and the KMS deployer (no cluster).
  'streaming.getJobExceptions': (f) => [f.body.job_id, { fresh: true }],
  'streaming.getKafkaLag': () => [{ fresh: true }],
  'kms.getKmsState': () => [],
  'kms.removePackage': (f) => [f.path.split('/').pop()],
  'kms.uploadPackage': () => [{ name: 'example-1.0.0.kms.zip', dataUrl: 'data:application/zip;base64,UEsDBA==' }],
  'kms.startAction': (f) => [{ target: f.body.target, action: f.body.action, digest: f.body.package?.digest, dryRun: f.body.dry_run }],
  'kms.getAction': (f) => [f.body.job],
  'kms.listKmsHistory': () => [{ limit: 50 }],
  'session.getAuthConfig': () => [],
  'session.getSession': () => [],
  'session.signOut': () => [],
  'session.getFactory': () => [],
  'dataspace.resolveNames': () => [['urn:example:xana-builder']],
  'dataspace.resolveBuilders': () => [['urn:ngsi-ld:Machine:press-01']],
  'dataspace.getConnection': () => [],
  'dataspace.getConnectionConfig': () => [],
  'dataspace.getAccessLevels': () => [],
  'dataspace.resolveMachines': () => [['urn:ngsi-ld:Machine:laser-cutter-01']],
  'dataspace.connect': () => [{ secret: 'recorded' }],
  'dataspace.disconnect': () => [],
  'dataspace.listPeers': () => [],
  'dataspace.getPeerCapabilities': (f) => [f.body.peer_id],
  'dataspace.listCapabilityRequests': () => [],
  'dataspace.decideCapabilityRequest': (f) => [f.body.id, { approved: true, note: 'Recorded' }],
  'dataspace.setCapabilityPolicy': () => [{ peerId: 'p', capability: 'twin:history', action: 'reset' }],
  'alerts.listAlerts': () => [{}],
  'alerts.countAlerts': () => [{}],
  'alerts.getAlert': (f) => [f.body.id],
  'alerts.applyAlertAction': (f) => [f.body.id, { action: 'close', text: 'Done.' }],
  'alerts.listEnvironments': () => [],
  'alerts.listServices': () => [],
  'alerts.getAlertSettings': () => [],
  'entities.getLiveUpdateHealth': () => [],
  'entities.getPrefixes': () => [],
  'entities.getValueHints': () => [{ entityType: 'Machine', attribute: 'status' }],
  'entities.getUnits': () => [],
  'entities.getStats': () => [],
  'entities.listTypes': () => [],
  'entities.listAttributes': () => [],
  'entities.listReferrers': () => ['urn:ngsi-ld:Machine:laser-cutter-01'],
  'entities.queryEntities': () => [{ type: 'Machine', limit: 5 }],
  'entities.getEntity': (f) => [f.body.id],
  'entities.updateAttributes': () => ['urn:m', { a: { value: 1 } }],
  'entities.appendAttributes': () => ['urn:m', { a: { type: 'Property', value: 1 } }],
  'entities.deleteAttribute': () => ['urn:m', 'a'],
  'entities.deleteEntity': () => ['urn:m'],
  'entities.importEntities': () => [[]],
  'entities.fetchImportDocument': () => ['https://example.org/a.json'],
  'entities.deleteByTypes': () => [['T']],
  'entities.countByTypes': () => [['T']],
  'entities.listDeletions': () => [],
  'entities.getAttributeHistory': () => ['urn:m', 'value'],
  'entities.getAttributeStatus': () => ['urn:m'],
  'entities.listTypesAt': () => ['2026-01-01T00:00:00Z'],
  'entities.queryEntitiesAt': () => ['2026-01-01T00:00:00Z', { type: 'Machine' }],
  // Recorded with scripts/record-manuals-fixtures.mjs, as the local realm's operator.
  'knowledgeBase.listDocuments': () => [],
  'knowledgeBase.uploadDocument': () => [{ file: { name: 'manual.md', type: 'text/markdown', size: 10, dataUrl: 'data:text/markdown;base64,eA==' } }],
  'knowledgeBase.getIngestJob': (f) => [f.body.job_id],
  'knowledgeBase.updateDescription': () => ['manual.md', 'Hydraulic press P-200'],
  'knowledgeBase.deleteDocument': () => ['manual.md'],
  'knowledgeBase.query': () => [{ text: 'oil cooler temperature' }],
  // Recorded with scripts/record-users-fixtures.mjs, as the local realm's tenant superuser.
  'users.listUsers': () => [{ first: 0, max: 25 }],
  'users.createUser': () => [{ username: 'anna', firstName: 'Anna', lastName: 'Berg', email: 'anna@example.org', roleSets: ['factory-reader'] }],
  'users.setUserRoles': (f) => [f.path.split('/')[3], ['factory-admin', 'kms-deployer']],
  'users.disableUser': (f) => [f.path.split('/')[3]],
  'users.enableUser': (f) => [f.path.split('/')[3]],
  'users.resetUserPassword': (f) => [f.path.split('/')[3]],
  'users.deleteUser': (f) => [f.path.split('/')[3], { confirm: 'anna' }],
  'users.listUserActions': () => [],
}

/** Answers every request with the recorded response; records the request method. */
function replay(fixture) {
  const methods = []
  vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
    methods.push(init.method)
    const body = fixture.status === 204 ? null : JSON.stringify(fixture.body)
    return new Response(body, { status: fixture.status })
  }))
  return methods
}

afterEach(() => vi.unstubAllGlobals())

describe('backend source matches the documented shapes (recorded backend)', () => {
  test('every operation the backend serves has a recording, except the streams, a save refused without a call and the sign-in, a navigation', () => {
    const served = Object.entries(backend.SERVED).flatMap(([area, ops]) => ops.map((op) => `${area}.${op}`))
    const unrecorded = ['runs.subscribeRun', 'entities.subscribeEntities', 'system.saveServiceSettings', 'session.signIn']
    const expected = served.filter((op) => !unrecorded.includes(op)).sort()
    expect(Object.keys(ARGS).sort()).toEqual(expected)
    for (const op of expected) expect(fixtures[op], op).toBeDefined()
  })

  test.each(Object.keys(ARGS))('%s', async (key) => {
    const [area, op] = key.split('.')
    const fixture = fixtures[key]
    const methods = replay(fixture)
    const result = await bindArea(area, backend[area])[op](...ARGS[key](fixture))
    expect(methods).toEqual([fixture.method])
    expect(checkShape(result, SHAPES[area][op])).toEqual([])
  })

  test('runs.reopenRun: the recorded refusal is a conflict with the backend message', async () => {
    const fixture = fixtures['runs.reopenRun.refused']
    replay(fixture)
    await expect(bindArea('runs', backend.runs).reopenRun('r')).rejects.toMatchObject({
      kind: 'conflict',
      message: fixture.body.error.message,
    })
  })

  test('users.listUsers: not configured says why and lists nothing', async () => {
    const fixture = fixtures['users.listUsers.notConfigured']
    replay(fixture)
    const answer = await bindArea('users', backend.users).listUsers()
    expect(checkShape(answer, SHAPES.users.listUsers)).toEqual([])
    expect(answer).toMatchObject({ configured: false, reason: fixture.body.reason, users: [] })
    expect(answer.roleSets.map((s) => s.id)).toEqual(['factory-admin', 'factory-reader', 'kms-deployer'])
  })

  test('users.listUsers: a partial role set names the missing roles', async () => {
    replay(fixtures['users.listUsers'])
    const { users } = await bindArea('users', backend.users).listUsers()
    // The local realm's operator holds Factory-Admin on scorpio only.
    expect(users.find((u) => u.username === 'operator').roleSets[0]).toEqual({ set: 'factory-admin', status: 'partial', missing: ['Factory-Admin on fuseki'], inherited: [] })
    expect(users.find((u) => u.username === 'tenant-admin')).toMatchObject({ tenantAdmin: true })
  })

  test('users: a recorded temporary password is a placeholder, never a real one', () => {
    for (const key of ['users.createUser', 'users.resetUserPassword']) {
      expect(fixtures[key].body.temporaryPassword, key).toBe('TEMPORARY-PASSWORD-PLACEHOLDER')
      expect(fixtures[key].note, key).toMatch(/placeholder/i)
    }
  })

  test('users: creating and resetting answer the user, the temporary password and, for a reset, the notice only', async () => {
    for (const [key, op] of [['users.createUser', 'createUser'], ['users.resetUserPassword', 'resetUserPassword']]) {
      const fixture = fixtures[key]
      replay(fixture)
      const answer = await bindArea('users', backend.users)[op](...ARGS[key](fixture))
      expect(Object.keys(answer).sort(), key).toEqual(op === 'createUser' ? ['temporaryPassword', 'user'] : ['notice', 'temporaryPassword', 'user'])
    }
  })

  test('session.signIn: a navigation to the backend\'s sign-in with the screen to return to, without a request', async () => {
    const methods = replay(fixtures['session.getSession'])
    const answer = await bindArea('session', backend.session).signIn({ returnTo: '/explorer?type=Machine#a' })
    expect(methods).toEqual([])
    expect(checkShape(answer, SHAPES.session.signIn)).toEqual([])
    expect(answer).toEqual({ redirect: '/api/auth/login?return_to=%2Fexplorer%3Ftype%3DMachine%23a', session: null })
  })

  test('session.signOut: the identity provider\'s end-session page, recorded with a placeholder for the ID token', async () => {
    replay(fixtures['session.signOut'])
    const { endSessionUrl } = await bindArea('session', backend.session).signOut()
    expect(new URL(endSessionUrl).searchParams.get('id_token_hint')).toBe('ID-TOKEN-PLACEHOLDER')
  })

  test('users: role sets, disable and enable answer the changed user', async () => {
    for (const [key, op] of [['users.setUserRoles', 'setUserRoles'], ['users.disableUser', 'disableUser'], ['users.enableUser', 'enableUser']]) {
      const fixture = fixtures[key]
      replay(fixture)
      const { user, notice } = await bindArea('users', backend.users)[op](...ARGS[key](fixture))
      expect(notice, key).toBeNull()
      expect(user, key).toMatchObject({ id: fixture.body.user.id, username: fixture.body.user.username, enabled: fixture.body.user.enabled })
    }
  })

  test('a recorded run carries steps of every analysis node and the state data the run view reads', async () => {
    const fixture = fixtures['incidents.getIncident']
    replay(fixture)
    const incident = await bindArea('incidents', backend.incidents).getIncident(fixture.body.id)
    expect(new Set(incident.trace.map((s) => s.node))).toEqual(
      new Set(['observe', 'hypothesize', 'validate', 'decide', 'clarification', 'resolution', 'act']),
    )
    expect(incident.decision).toMatchObject({ rootCause: expect.any(String), recommendedAction: expect.any(String), confidence: expect.any(Number) })
  })
})
