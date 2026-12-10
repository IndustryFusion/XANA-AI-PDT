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
import { render, screen, waitFor, within } from '@testing-library/react'
import { areas } from '../../src/data'
import { DryRun, Progress, TAIL_LINES } from '../../src/features/kms/KmsAction'

// A long shacl2flink build: the Job runs for minutes in one step, writing its log as it goes.
const started = new Date(Date.now() - 125_000).toISOString()
const LOG = Array.from({ length: 30 }, (_, i) => `build line ${i + 1}`)

function running(overrides = {}) {
  return {
    job: 'kms-xana-validation-deploy-1', target: 'validation', action: 'deploy', dryRun: true,
    package: { name: 'pumps', version: '0.1.0', digest: 'sha256:' + 'c'.repeat(64) }, requestedBy: 'operator',
    requestedAt: started, outcome: null, exitCode: null, result: null, finishedAt: null, state: 'running',
    steps: [
      { step: 'lease', status: 'completed', at: started, reason: null },
      { step: 'fetch', status: 'completed', at: started, reason: null },
      { step: 'verify', status: 'completed', at: started, reason: null },
      { step: 'deploy', status: 'started', at: started, reason: null },
    ],
    log: LOG,
    ...overrides,
  }
}

function stub(answer) {
  vi.spyOn(areas.kms, 'startAction').mockResolvedValue({ ...answer, state: 'pending', steps: [], log: [] })
  vi.spyOn(areas.kms, 'getAction').mockResolvedValue(answer)
}

afterEach(() => vi.restoreAllMocks())

const request = { target: 'validation', action: 'deploy', digest: 'sha256:' + 'c'.repeat(64) }

test('a running dry run shows how long it runs, its current step and the live end of its log', async () => {
  stub(running())
  render(<DryRun request={request} pollMs={10} confirmLabel="Deploy" onConfirm={() => {}} />)
  const live = await screen.findByTestId('kms-running')
  await waitFor(() => expect(live).toHaveTextContent(/Running for 2 min \d+ s/))
  expect(live).toHaveTextContent('Step deploy')
  const tail = within(live).getByTestId('kms-tail')
  expect(tail).toHaveTextContent(`build line ${LOG.length}`)
  expect(tail).not.toHaveTextContent(`build line ${LOG.length - TAIL_LINES}\n`)
  expect(tail.textContent.split('\n')).toHaveLength(TAIL_LINES)
  expect(screen.getByRole('button', { name: 'Deploy' })).toBeDisabled()
})

test('the tail follows the log as the Job writes it', async () => {
  stub(running({ log: LOG.slice(0, 3) }))
  render(<DryRun request={request} pollMs={10} confirmLabel="Deploy" onConfirm={() => {}} />)
  await waitFor(() => expect(screen.getByTestId('kms-tail')).toHaveTextContent('build line 3'))
  areas.kms.getAction.mockResolvedValue(running({ log: [...LOG.slice(0, 3), 'create_sql_checks_from_shacl.py: 40 %'] }))
  await waitFor(() => expect(screen.getByTestId('kms-tail')).toHaveTextContent('create_sql_checks_from_shacl.py: 40 %'))
  expect(areas.kms.getAction.mock.calls.length).toBeGreaterThan(1)
})

test('before the Job starts, the dialog says it waits, and for how long', async () => {
  stub(running({ state: 'pending', steps: [], log: [] }))
  render(<DryRun request={request} pollMs={10} confirmLabel="Deploy" onConfirm={() => {}} />)
  expect(await screen.findByTestId('kms-running')).toHaveTextContent(/Waiting for the deployer to start for 2 min \d+ s/)
  expect(screen.queryByTestId('kms-tail')).toBeNull()
})

test('a running action shows the same; once ended, the live view gives way to the outcome', async () => {
  stub(running({ dryRun: false }))
  render(<Progress request={request} pollMs={10} />)
  await waitFor(() => expect(screen.getByTestId('kms-running')).toHaveTextContent('Step deploy'))
  areas.kms.getAction.mockResolvedValue(running({
    dryRun: false, state: 'finished', outcome: 'succeeded', finishedAt: new Date().toISOString(),
    result: { outcome: 'succeeded', step: '', message: '' },
  }))
  expect(await screen.findByTestId('kms-result')).toHaveTextContent('Succeeded')
  expect(screen.queryByTestId('kms-running')).toBeNull()
})
