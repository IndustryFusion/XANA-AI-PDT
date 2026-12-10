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
import { areas, bindArea } from '../../src/data'
import { SHAPES } from '../../src/data/interface'
import { checkShape } from '../../src/data/shape'
import * as backend from '../../src/data/sources/backend'
import { store } from '../../src/data/sources/mock'
import { writeControls } from '../../src/data/sources/mock/controls'

const { streaming } = areas

beforeEach(() => {
  store.reset()
  writeControls({ streaming: {}, failure: {} })
})
afterEach(() => vi.unstubAllGlobals())

describe('streaming area on the mock source', () => {
  test('a healthy cluster, in the documented shapes', async () => {
    const overview = await streaming.getFlinkOverview()
    expect(checkShape(overview, SHAPES.streaming.getFlinkOverview)).toEqual([])
    expect(overview.health.status).toBe('healthy')
    expect(overview.cluster.taskmanagers).toBeGreaterThan(0)
    const core = overview.jobs.find((j) => j.role === 'core')
    const pressure = await streaming.getJobBackpressure(core.id)
    expect(checkShape(pressure, SHAPES.streaming.getJobBackpressure)).toEqual([])
    const lag = await streaming.getKafkaLag()
    expect(checkShape(lag, SHAPES.streaming.getKafkaLag)).toEqual([])
    expect(lag.topics.length).toBeGreaterThan(5)
  })

  test('controls: the validation stopped is degraded, Core Services stopped is unhealthy', async () => {
    writeControls({ streaming: { validationStopped: true } })
    expect((await streaming.getFlinkOverview()).health).toMatchObject({ status: 'degraded', reason: 'SHACL validation is not running.' })
    writeControls({ streaming: { coreStopped: true } })
    const overview = await streaming.getFlinkOverview()
    expect(overview.health).toMatchObject({ status: 'unhealthy', reason: 'Core Services is not running.' })
    expect(overview.jobs.find((j) => j.role === 'core').state).toBe('CANCELED')
  })

  test('controls: backpressure and lag', async () => {
    writeControls({ streaming: { backpressure: true, lag: true } })
    const core = (await streaming.getFlinkOverview()).jobs.find((j) => j.role === 'core')
    const pressure = await streaming.getJobBackpressure(core.id)
    expect(pressure.level).toBe('high')
    expect(pressure.vertices[0].level).toBe('high')
    const lag = await streaming.getKafkaLag()
    expect(lag.topics.some((t) => t.consumers.some((c) => c.lag > 0))).toBe(true)
  })

  test('an unknown job is not found', async () => {
    await expect(streaming.getJobBackpressure('feedbeef')).rejects.toMatchObject({ kind: 'not_found', area: 'streaming' })
  })
})

describe('streaming area on the backend source', () => {
  function answer(status, body) {
    const calls = []
    vi.stubGlobal('fetch', vi.fn(async (url, init) => {
      calls.push([init.method, url])
      return new Response(JSON.stringify(body), { status })
    }))
    return calls
  }
  const source = () => bindArea('streaming', backend.streaming)

  test('reads the routes, fresh when asked', async () => {
    const calls = answer(200, { checked_at: '2026-12-07T10:00:00Z', topics: [], problems: [], bootstrap: 'k:9092' })
    await source().getKafkaLag()
    await source().getFlinkOverview({ fresh: true })
    await source().getJobBackpressure('aaaa0000000000000000000000000001')
    expect(calls).toEqual([
      ['GET', '/api/streaming/kafka/lag'],
      ['GET', '/api/streaming/flink?fresh=true'],
      ['GET', '/api/streaming/flink/jobs/aaaa0000000000000000000000000001/backpressure'],
    ])
  })

  test('maps the keys', async () => {
    answer(200, { checked_at: '2026-12-07T10:00:00Z', job_id: 'j', level: 'ok', vertices: [{ busy_ratio: 0.1 }] })
    expect(await source().getJobBackpressure('j')).toMatchObject({ jobId: 'j', vertices: [{ busyRatio: 0.1 }] })
  })

  test('a refusal arrives as an error of the area, with the backend\'s message and details', async () => {
    answer(503, { error: { kind: 'unavailable', message: 'Kafka can\'t be read (KafkaConnectionError).', details: { probe: 'k:9092' } } })
    await expect(source().getKafkaLag()).rejects.toMatchObject({
      area: 'streaming', kind: 'unavailable', message: 'Kafka can\'t be read (KafkaConnectionError).', details: { probe: 'k:9092' },
    })
  })
})
