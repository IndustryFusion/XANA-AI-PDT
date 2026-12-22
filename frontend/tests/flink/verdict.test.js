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
import { streamVerdict } from '../../src/features/flink/verdict'

const PROBE = 'http://flink-deployment-rest.iff.svc.cluster.local:8081'
const read = (health) => ({ status: 'success', data: { health }, error: null })

describe('the verdict on stream processing', () => {
  test('Flink up: the overview\'s health, healthy without a reason', () => {
    expect(streamVerdict(read({ status: 'healthy', reason: null }))).toEqual({ status: 'healthy', reason: null, probe: null })
  })

  test('degraded: with the overview\'s reason', () => {
    const verdict = streamVerdict(read({ status: 'degraded', reason: 'SHACL validation is not running.' }))
    expect(verdict).toEqual({ status: 'degraded', reason: 'SHACL validation is not running.', probe: null })
  })

  test('Flink down: unhealthy, the error as the reason and the address tried, also with an earlier reading kept', () => {
    const error = { message: "Flink can't be reached (ConnectError).", details: { probe: PROBE } }
    const down = { status: 'error', data: { health: { status: 'healthy', reason: null } }, error }
    expect(streamVerdict(down)).toEqual({ status: 'unhealthy', reason: "Flink can't be reached (ConnectError).", probe: PROBE })
    expect(streamVerdict({ status: 'error', error: {} })).toEqual({ status: 'unhealthy', reason: "Flink can't be read.", probe: null })
  })

  test('before the first answer: no verdict', () => {
    expect(streamVerdict({ status: 'loading', data: undefined })).toBeNull()
  })
})
