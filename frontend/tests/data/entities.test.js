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

import { rangeText } from '../../src/features/explorer/ValueEditor'
import { areas } from '../../src/data'
import { store } from '../../src/data/sources/mock'
import { writeControls } from '../../src/data/sources/mock/controls'
import { LIVE_UPDATE_MS, SAMPLE_DOCUMENTS } from '../../src/data/sources/mock/entitiesArea'
import { matches, parseQuery } from '../../src/data/sources/mock/ngsiQuery'
import { resetMock } from '../helpers'

const { entities } = areas
const SENSOR = 'urn:ngsi-ld:Sensor:chiller-01-flow'
const MACHINE = 'urn:ngsi-ld:Machine:press-brake-01'
const HOUR = 3600_000
const ago = (ms) => new Date(Date.now() - ms).toISOString()

beforeEach(() => resetMock())

describe('query', () => {
  test('types and attributes of the seed', async () => {
    expect(await entities.listTypes()).toEqual(['Component', 'Factory', 'Machine', 'ProductionLine', 'Sensor'])
    expect(await entities.listAttributes()).toEqual(expect.arrayContaining(['name', 'status', 'value', 'partOf', 'location', 'configuration']))
  })

  test('by type, ID, ID pattern and limit', async () => {
    expect((await entities.queryEntities({ type: 'Machine' })).map((e) => e.type)).toEqual(Array(8).fill('Machine'))
    expect((await entities.queryEntities({ id: MACHINE })).map((e) => e.id)).toEqual([MACHINE])
    expect((await entities.queryEntities({ idPattern: 'laser-cutter-0[12]$' })).map((e) => e.id)).toEqual([
      'urn:ngsi-ld:Machine:laser-cutter-01', 'urn:ngsi-ld:Machine:laser-cutter-02',
    ])
    expect(await entities.queryEntities({ type: 'Sensor', limit: 3 })).toHaveLength(3)
  })

  test.each([
    ['status=="running"|status=="idle"', (e) => ['running', 'idle'].includes(e.status.value)],
    ['machineType=="PressBrake";partOf=="urn:ngsi-ld:ProductionLine:line-b"', (e) => e.machineType.value === 'PressBrake'],
    ['operatingMode=="setup"', (e) => e.id.endsWith('coating-01')],
    ['configuration[firmware]=="5.4.2"', (e) => e.machineType.value === 'LaserCutter'],
    ['name~="^Laser"', (e) => e.name.value.startsWith('Laser')],
  ])('q %s on machines', async (q, expected) => {
    const all = await entities.queryEntities({ type: 'Machine' })
    const result = await entities.queryEntities({ type: 'Machine', q })
    expect(result.length).toBeGreaterThan(0)
    expect(result.map((e) => e.id)).toEqual(all.filter(expected).map((e) => e.id))
  })

  test('numeric, sub-attribute, list, language and existence conditions', async () => {
    const sensors = await entities.queryEntities({ type: 'Sensor', q: 'value>100' })
    expect(sensors.length).toBeGreaterThan(0)
    expect(sensors.every((e) => e.value.value > 100)).toBe(true)
    expect((await entities.queryEntities({ q: 'value.accuracy>=1;value<300' })).every((e) => e.value.accuracy.value >= 1)).toBe(true)
    expect((await entities.queryEntities({ q: 'shifts=="night"' })).map((e) => e.id)).toEqual(['urn:ngsi-ld:ProductionLine:line-a'])
    expect((await entities.queryEntities({ q: 'description~="Blech"' })).map((e) => e.type)).toEqual(['Factory'])
    expect((await entities.queryEntities({ q: 'location' })).map((e) => e.type)).toEqual(['Factory'])
    expect((await entities.queryEntities({ type: 'Sensor', q: '!installedOn' }))).toEqual([])
  })

  test('nothing matches', async () => {
    expect(await entities.queryEntities({ type: 'Machine', q: 'status=="exploded"' })).toEqual([])
  })

  test.each([
    [{ q: 'status==' }, /not valid/],
    [{ q: '(status=="x"' }, /missing "\)"/],
    [{ idPattern: '[' }, /not a valid regular expression/],
    [{ q: 'name~="("' }, /not a valid pattern/],
    [{ type: 'Machine', limit: 0 }, /limit/],
  ])('invalid query %j', async (query, message) => {
    await expect(entities.queryEntities(query)).rejects.toMatchObject({ kind: 'invalid', message: expect.stringMatching(message) })
  })

  test('parser keeps precedence: and binds tighter than or', () => {
    expect(parseQuery('a==1|b==2;c==3')).toMatchObject({ op: 'or', terms: [{ op: '==' }, { op: 'and' }] })
  })

  test('unknown entity is not found', async () => {
    await expect(entities.getEntity('urn:ngsi-ld:Machine:nope')).rejects.toMatchObject({ kind: 'not_found' })
  })
})

describe('edit', () => {
  test('updates a value and its observation time', async () => {
    await entities.updateAttributes(MACHINE, { status: { value: 'maintenance' } })
    const machine = await entities.getEntity(MACHINE)
    expect(machine.status.value).toBe('maintenance')
    expect(Date.now() - Date.parse(machine.status.observedAt)).toBeLessThan(5000)
  })

  test('keeps an observation time the fragment names', async () => {
    const observedAt = '2026-01-02T03:04:05.000Z'
    await entities.updateAttributes(MACHINE, { status: { value: 'idle', observedAt } })
    expect((await entities.getEntity(MACHINE)).status).toMatchObject({ value: 'idle', observedAt })
  })

  test('rejects a text for a numeric value unless forced, and unknown attributes', async () => {
    const live = { datasetId: 'urn:ngsi-ld:Dataset:live' }
    await expect(entities.updateAttributes(SENSOR, { value: { value: 'high', ...live } })).rejects.toMatchObject({ kind: 'invalid', message: 'value must be a number.' })
    await entities.updateAttributes(SENSOR, { value: { value: 'high', ...live } }, { force: true })
    expect((await entities.getEntity(SENSOR)).value.value).toBe('high')
    await expect(entities.updateAttributes(SENSOR, { nope: { value: 1 } })).rejects.toMatchObject({ kind: 'not_found' })
  })

  test('an update names its instance by its dataset; without it, the instance of a dataset is not found', async () => {
    await expect(entities.updateAttributes(SENSOR, { value: { value: 21 } })).rejects.toMatchObject({ kind: 'not_found' })
    await entities.updateAttributes(SENSOR, { value: { value: 21, datasetId: 'urn:ngsi-ld:Dataset:live' } })
    const value = (await entities.getEntity(SENSOR)).value
    expect(Array.isArray(value)).toBe(false)
    expect(value).toMatchObject({ value: 21, datasetId: 'urn:ngsi-ld:Dataset:live' })
  })

  test('appends attributes, refusing existing names and invalid input', async () => {
    await entities.appendAttributes(MACHINE, { location: { type: 'Property', value: 'Hall 2' }, servicedBy: { type: 'Relationship', object: 'urn:ngsi-ld:Machine:chiller-01' } })
    expect((await entities.getEntity(MACHINE)).location.value).toBe('Hall 2')
    await expect(entities.appendAttributes(MACHINE, { status: { type: 'Property', value: 'x' } })).rejects.toMatchObject({ kind: 'conflict' })
    await expect(entities.appendAttributes(MACHINE, { 'bad name': { type: 'Property', value: 'x' } })).rejects.toMatchObject({ kind: 'invalid' })
    await expect(entities.appendAttributes(MACHINE, { owner: { type: 'Relationship', object: 'not an id' } })).rejects.toMatchObject({ kind: 'invalid' })
  })

  test('adds a sub-attribute to an attribute itself, refusing an existing name and the attribute\'s own members', async () => {
    await entities.appendAttributes(MACHINE, { status: { reason: { type: 'Property', value: 'Planned' } } }, { sub: true })
    const status = (await entities.getEntity(MACHINE)).status
    expect(status.reason).toEqual({ type: 'Property', value: 'Planned' })
    expect(status.value).toBeDefined()
    await expect(entities.appendAttributes(MACHINE, { status: { reason: { type: 'Property', value: 'x' } } }, { sub: true })).rejects.toMatchObject({ kind: 'conflict' })
    for (const member of ['unitCode', 'value', 'observedAt']) {
      await expect(entities.appendAttributes(MACHINE, { status: { [member]: { type: 'Property', value: 'x' } } }, { sub: true })).rejects.toMatchObject({ kind: 'invalid' })
    }
    expect((await entities.getEntity(MACHINE)).status.unitCode).toBeUndefined()
  })

  test('deletes a sub-attribute only, then the attribute, then the entity', async () => {
    await entities.deleteAttribute(SENSOR, 'value', { subAttribute: 'accuracy' })
    let sensor = await entities.getEntity(SENSOR)
    expect(sensor.value.accuracy).toBeUndefined()
    expect(sensor.value.calibratedAt).toBeDefined()
    await entities.deleteAttribute(SENSOR, 'installedOn')
    sensor = await entities.getEntity(SENSOR)
    expect(sensor.installedOn).toBeUndefined()
    await entities.deleteEntity(SENSOR)
    await expect(entities.getEntity(SENSOR)).rejects.toMatchObject({ kind: 'not_found' })
    await expect(entities.deleteAttribute(MACHINE, 'value', { subAttribute: 'x' })).rejects.toMatchObject({ kind: 'not_found' })
  })

  test('value hints from the data model', async () => {
    const status = await entities.getValueHints({ entityType: 'Machine', attribute: 'status' })
    expect(status).toMatchObject({ hintType: 'enum', minimum: null })
    expect(status.values).toContain('maintenance')
    const value = await entities.getValueHints({ entityType: 'Sensor', attribute: 'value' })
    expect(value).toMatchObject({ hintType: 'range', values: [], minimum: -40, maximum: 1000, maximumExclusive: true })
    expect(await entities.getValueHints({ entityType: 'Sensor', attribute: 'name' })).toMatchObject({ hintType: 'none', values: [] })
    expect(await entities.getValueHints({ entityType: 'Machine', attribute: 'manufacturer' })).toMatchObject({ hintType: 'datatype', datatype: expect.stringContaining('string') })
  })
})

describe('sub-attributes at any depth (as the backend serves them)', () => {
  const deep = () => store.update((s) => {
    s.entities.find((e) => e.id === MACHINE).status.check = {
      type: 'Property', value: 'ok', observedAt: ago(HOUR), source: { type: 'Property', value: 'plc', observedAt: ago(HOUR) },
    }
    return s
  })
  const status = async () => (await entities.getEntity(MACHINE)).status

  test('changes, adds and deletes at depth 2, keeping the rest', async () => {
    deep()
    await entities.updateAttributes(MACHINE, { status: { value: 'manual' } }, { path: ['check', 'source'] })
    expect((await status()).check.source.value).toBe('manual')
    expect((await status()).check.value).toBe('ok')
    await entities.appendAttributes(MACHINE, { status: { note: { type: 'Property', value: 'x' } } }, { path: ['check', 'source'] })
    expect((await status()).check.source.note.value).toBe('x')
    await expect(entities.appendAttributes(MACHINE, { status: { note: { type: 'Property', value: 'y' } } }, { path: ['check', 'source'] })).rejects.toMatchObject({ kind: 'conflict' })
    await entities.deleteAttribute(MACHINE, 'status', { path: ['check', 'source'] })
    expect((await status()).check.source).toBeUndefined()
    expect((await status()).check.value).toBe('ok')
  })

  test('a missing level is not found, naming it, and nothing changes', async () => {
    deep()
    const before = await status()
    await expect(entities.updateAttributes(MACHINE, { status: { value: 1 } }, { path: ['check', 'nope'] })).rejects.toMatchObject({ kind: 'not_found', message: expect.stringContaining('nope') })
    expect(await status()).toEqual(before)
  })

  test('history of a sub-attribute; the old sub-attribute parameter still deletes', async () => {
    deep()
    expect(await entities.getAttributeHistory(MACHINE, 'status', { path: ['check', 'source'] })).toEqual([{ at: expect.any(String), value: 'plc' }])
    await entities.deleteAttribute(MACHINE, 'status', { subAttribute: 'check' })
    expect((await status()).check).toBeUndefined()
  })

  test('the configured context\'s prefixes', async () => {
    expect(await entities.getPrefixes()).toEqual({ prefixes: [{ prefix: 'samples', namespace: 'https://samples.example.org/ngsi-ld/' }], detail: null })
  })
})

describe('import and bulk delete', () => {
  test('creates, updates and reports failures per entity', async () => {
    const results = await entities.importEntities([
      ...SAMPLE_DOCUMENTS['https://samples.example.org/ngsi-ld/line-d.json'],
      { id: MACHINE, type: 'Machine', name: { type: 'Property', value: 'Press brake 01 (new)' } },
      { id: 'urn:ngsi-ld:Machine:no-type' },
      { id: MACHINE, type: 'Sensor' },
    ])
    expect(results.map((r) => r.result)).toEqual(['created', 'created', 'created', 'updated', 'failed', 'failed'])
    expect(results[4].reason).toBe('The entity has no type.')
    expect((await entities.getEntity(MACHINE)).name.value).toBe('Press brake 01 (new)')
    await expect(entities.importEntities({})).rejects.toMatchObject({ kind: 'invalid' })
  })

  test('imports an attribute with several instances, checking each one', async () => {
    const line = 'urn:ngsi-ld:ProductionLine:line-two'
    const instances = [
      { type: 'Relationship', object: MACHINE, datasetId: 'urn:ngsi-ld:Dataset:first' },
      { type: 'Relationship', object: 'urn:ngsi-ld:Machine:chiller-01', datasetId: 'urn:ngsi-ld:Dataset:second' },
    ]
    const [ok, bad] = await entities.importEntities([
      { id: line, type: 'ProductionLine', hasMachine: instances },
      { id: `${line}-bad`, type: 'ProductionLine', hasMachine: [instances[0], { type: 'Relationship', datasetId: 'urn:ngsi-ld:Dataset:x' }] },
    ])
    expect(ok.result).toBe('created')
    expect((await entities.getEntity(line)).hasMachine.map((i) => i.object)).toEqual([MACHINE, 'urn:ngsi-ld:Machine:chiller-01'])
    expect(bad).toMatchObject({ result: 'failed', reason: 'Enter the target entity of hasMachine.' })
    const [twice] = await entities.importEntities([
      { id: `${line}-twice`, type: 'ProductionLine', hasMachine: [{ ...instances[0], datasetId: undefined }, { ...instances[1], datasetId: undefined }] },
    ])
    expect(twice).toMatchObject({ result: 'failed', reason: 'Each instance of hasMachine needs its own dataset.' })
    const [nested] = await entities.importEntities([{ id: `${line}-nested`, type: 'ProductionLine', hasMachine: [instances] }])
    expect(nested).toMatchObject({ result: 'failed', reason: 'Attribute hasMachine needs a type and a value.' })
    await expect(entities.appendAttributes(line, { hasOperator: [{ type: 'Relationship', datasetId: 'urn:ngsi-ld:Dataset:a' }] }))
      .rejects.toMatchObject({ kind: 'invalid', message: 'Enter the target entity of hasOperator.' })
  })

  test('fetches only sample documents and makes no network requests', async () => {
    const { document } = await entities.fetchImportDocument('https://samples.example.org/ngsi-ld/line-d.json')
    expect(document).toHaveLength(3)
    await expect(entities.fetchImportDocument('https://elsewhere.example.org/x.json')).rejects.toMatchObject({ kind: 'unavailable' })
    await expect(entities.fetchImportDocument('not a url')).rejects.toMatchObject({ kind: 'invalid' })
  })

  test('deletes all entities of the selected types with counts per type', async () => {
    expect(await entities.deleteByTypes(['Sensor', 'Component'])).toEqual([{ type: 'Sensor', count: 13 }, { type: 'Component', count: 18 }])
    expect(await entities.listTypes()).toEqual(['Factory', 'Machine', 'ProductionLine'])
  })

  test('counts the entities of the types before deleting them, each type once', async () => {
    expect(await entities.countByTypes(['Sensor', 'Component', 'Sensor', 'Unknown'])).toEqual({
      types: [{ type: 'Sensor', count: 13 }, { type: 'Component', count: 18 }, { type: 'Unknown', count: 0 }],
      total: 31,
    })
    expect(await entities.listTypes()).toContain('Sensor')
  })

  test('names the confirmed count beside the count deleted, and records the deletion', async () => {
    expect(await entities.deleteByTypes(['Sensor'], { Sensor: 12 })).toEqual([{ type: 'Sensor', count: 13, expected: 12 }])
    const { deletions, detail } = await entities.listDeletions()
    expect(detail).toBeNull()
    expect(deletions[0]).toMatchObject({
      requestedBy: 'operator', types: [{ type: 'Sensor', expected: 12, count: 13 }], total: 13, outcome: 'succeeded', message: null,
    })
  })

  test('lists the bulk deletions newest first', async () => {
    await entities.deleteByTypes(['Sensor'])
    await entities.deleteByTypes(['Component'])
    const { deletions } = await entities.listDeletions()
    expect(deletions.map((d) => d.types[0].type)).toEqual(['Component', 'Sensor'])
    expect(deletions[1].types).toEqual([{ type: 'Sensor', expected: null, count: 13 }])
  })
})

describe('history', () => {
  test('5-minute sensor values within the range, oldest first', async () => {
    const points = await entities.getAttributeHistory(SENSOR, 'value', { from: ago(HOUR), to: ago(0) })
    expect(points.length).toBeGreaterThanOrEqual(11)
    expect(points.length).toBeLessThanOrEqual(13)
    expect(points.every((p) => typeof p.value === 'number')).toBe(true)
    expect([...points].sort((a, b) => a.at.localeCompare(b.at))).toEqual(points)
  })

  test('machine states, nothing before the recorded period, and nothing for unrecorded attributes', async () => {
    const states = await entities.getAttributeHistory(MACHINE, 'status', { from: ago(24 * HOUR) })
    expect(states.length).toBe(12)
    expect(typeof states[0].value).toBe('string')
    expect(await entities.getAttributeHistory(SENSOR, 'value', { from: ago(30 * 24 * HOUR), to: ago(20 * 24 * HOUR) })).toEqual([])
    expect(await entities.getAttributeHistory(MACHINE, 'name', {})).toEqual([])
  })

  test('is deterministic', async () => {
    const range = { from: ago(6 * HOUR), to: ago(HOUR) }
    expect(await entities.getAttributeHistory(SENSOR, 'value', range)).toEqual(await entities.getAttributeHistory(SENSOR, 'value', range))
  })
})

describe('time-shift', () => {
  test('hides entities created later, shows deleted ones and takes values from history', async () => {
    const threeDaysAgo = ago(72 * HOUR)
    expect(await entities.listTypesAt(threeDaysAgo)).toContain('Camera')
    const sensors = await entities.queryEntitiesAt(threeDaysAgo, { type: 'Sensor' })
    const ids = sensors.map((e) => e.id)
    expect(ids).toContain('urn:ngsi-ld:Sensor:press-brake-01-noise')
    expect(ids).not.toContain('urn:ngsi-ld:Sensor:laser-cutter-02-power')
    const [flow] = await entities.queryEntitiesAt(threeDaysAgo, { id: SENSOR })
    const [point] = await entities.getAttributeHistory(SENSOR, 'value', { from: flow.value.observedAt, to: flow.value.observedAt })
    expect(flow.value.value).toBe(point.value)
  })

  test('entities deleted in this session are still there before their deletion', async () => {
    const before = ago(60_000)
    await entities.deleteEntity(MACHINE)
    expect((await entities.queryEntitiesAt(before, { id: MACHINE }))).toHaveLength(1)
    expect((await entities.queryEntities({ id: MACHINE }))).toHaveLength(0)
  })

  test('rejects moments in the future', async () => {
    await expect(entities.listTypesAt(new Date(Date.now() + HOUR).toISOString())).rejects.toMatchObject({ kind: 'invalid' })
  })
})

describe('live updates', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  test('emits sensor value updates, scaled by the playback speed, until unsubscribed', async () => {
    writeControls({ speed: 10 })
    const events = []
    const unsubscribe = entities.subscribeEntities({ ids: [SENSOR] }, (e) => events.push(e))
    await vi.advanceTimersByTimeAsync(LIVE_UPDATE_MS / 10 * 5 + 10)
    expect(events.length).toBeGreaterThan(2)
    expect(events[0]).toMatchObject({ type: 'update', entityId: SENSOR, attributes: { value: { type: 'Property', unitCode: 'l/min' } } })
    expect(store.get().entities.find((e) => e.id === SENSOR).value.value).toBe(events.at(-1).attributes.value.value)
    unsubscribe()
    const count = events.length
    await vi.advanceTimersByTimeAsync(LIVE_UPDATE_MS * 3)
    expect(events.length).toBe(count)
  })

  test('reports an error event and unavailable health when live updates fail', async () => {
    writeControls({ speed: 10 })
    const events = []
    entities.subscribeEntities({}, (e) => events.push(e))
    await vi.advanceTimersByTimeAsync(LIVE_UPDATE_MS / 10 + 10)
    expect(events.some((e) => e.type === 'update')).toBe(true)
    writeControls({ liveUpdates: 'unavailable' })
    await vi.advanceTimersByTimeAsync(LIVE_UPDATE_MS / 10 + 10)
    expect(events.at(-1)).toMatchObject({ type: 'error', error: { kind: 'unavailable' } })
    expect(await entities.getLiveUpdateHealth()).toMatchObject({ status: 'unavailable' })
    writeControls({ liveUpdates: 'available', failure: { entities: 'unavailable' } })
    const later = []
    entities.subscribeEntities({}, (e) => later.push(e))
    await vi.advanceTimersByTimeAsync(10)
    expect(later[0]).toMatchObject({ type: 'error' })
  })
})

describe('allowed range in words', () => {
  test.each([
    [{ minimum: 20, maximum: 50, minimumExclusive: false, maximumExclusive: true }, 'Allowed: from 20, below 50'],
    [{ minimum: 0, maximum: null, minimumExclusive: true }, 'Allowed: above 0'],
    [{ minimum: null, maximum: 9, maximumExclusive: false }, 'Allowed: up to 9'],
    [{ minimum: null, maximum: null }, null],
    [undefined, null],
  ])('%j', (hint, text) => expect(rangeText(hint)).toBe(text))
})

describe('attribute status and the search limit', () => {
  test('a deleted attribute is reported with when it went', async () => {
    await entities.deleteAttribute(SENSOR, 'value')
    const states = await entities.getAttributeStatus(SENSOR)
    expect(states.value.deleted).toBe(true)
    expect(Date.parse(states.value.observedAt)).not.toBeNaN()
    expect(await entities.getAttributeStatus('urn:ngsi-ld:Machine:nope')).toEqual({})
  })

  test('a capped search and a capped history say so', async () => {
    writeControls({ searchCap: 2 })
    const found = await entities.queryEntities({ type: 'Sensor', q: 'value>-1000', limit: 1000 })
    expect(found.limited).toMatchObject({ scanned: 2 })
    expect(found.limited.total).toBeGreaterThan(2)
    const points = await entities.getAttributeHistory(SENSOR, 'value', { from: new Date(Date.now() - 3600_000 * 24).toISOString() })
    expect(points).toHaveLength(2)
    expect(points.limited).toEqual({ newest: 2 })
    writeControls({ searchCap: null })
  })
})

describe('patterns are the text as written', () => {
  test.each([
    ['serial~=20', 'M20-A', true],
    ['serial!~=20', 'M20-A', false],
    ['serial~=20.0', 'M20-A', false],
    ['serial~=true', 'not-true-1', true],
    ['serial!~=true', 'M20-A', true],
    ['serial~="M","Z"', 'Z-1', true],
    ['serial~="M","Z"', 'A-1', false],
    ['serial!~="M","Z"', 'Z-1', false],
    ['serial!~="M","Z"', 'A-1', true],
    ['serial~=1..5', '11115', true],
  ])('%s on %s', (q, value, found) => {
    expect(matches({ id: 'urn:e', type: 'T', serial: { type: 'Property', value } }, parseQuery(q))).toBe(found)
  })
})
