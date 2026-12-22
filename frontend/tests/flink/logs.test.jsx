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
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { areas, bindArea } from '../../src/data'
import { SHAPES } from '../../src/data/interface'
import { checkShape } from '../../src/data/shape'
import * as backend from '../../src/data/sources/backend'
import { writeControls } from '../../src/data/sources/mock/controls'
import { REFUSED } from '../../src/data/sources/mock/kmsArea'
import { CORE_ID, VALIDATION_EXCEPTION, VALIDATION_ID } from '../../src/data/sources/mock/streamingArea'
import { renderApp, renderAppWith, resetMock, signInMock } from '../helpers'

const openLogs = (controls = {}) => renderApp({ path: '/flink#logs', controls: { authEnabled: false, streaming: {}, kms: {}, ...controls } })
const openAs = (path, kms = {}) => renderAppWith(signInMock, { path, controls: { authEnabled: true, streaming: {}, kms } })
const region = (name) => screen.findByRole('region', { name })

afterEach(() => vi.unstubAllGlobals())

describe('Logs pane: a job\'s exceptions and restarts', () => {
  test('the validation first: its restarts and its exceptions, newest first, the stack trace on request', async () => {
    openLogs()
    const card = await region('Job exceptions and restarts')
    expect(await within(card).findByLabelText('Job')).toHaveValue(VALIDATION_ID)
    expect(await within(card).findByTestId('job-restarts')).toHaveTextContent('2')
    const rows = within(card).getAllByTestId('job-exception')
    expect(rows).toHaveLength(2)
    expect(rows[0]).toHaveTextContent(VALIDATION_EXCEPTION.name)
    expect(rows[0]).toHaveTextContent(VALIDATION_EXCEPTION.message)
    expect(rows[0]).toHaveTextContent(VALIDATION_EXCEPTION.task)
    expect(rows[0]).toHaveTextContent('flink-deployment-taskmanager-1-2')
    expect(rows[1]).toHaveTextContent('and 1 more at the same time')
    const trace = within(rows[0]).getByText(/ConstraintJoin\.processElement/)
    expect(trace).not.toBeVisible()
    await userEvent.click(within(rows[0]).getByText('Stack trace'))
    expect(trace).toBeVisible()
  })

  test('choosing another job reads its exceptions', async () => {
    const read = vi.spyOn(areas.streaming, 'getJobExceptions')
    openLogs()
    const card = await region('Job exceptions and restarts')
    await within(card).findAllByTestId('job-exception')
    await userEvent.selectOptions(within(card).getByLabelText('Job'), CORE_ID)
    expect(await within(card).findByTestId('no-exceptions')).toHaveTextContent('Flink holds no exception of this job.')
    expect(within(card).getByTestId('job-restarts')).toHaveTextContent('0')
    expect(read).toHaveBeenCalledWith(CORE_ID, { fresh: false, limit: 10 })
    read.mockRestore()
  })

  test('Flink down: the error with what was tried; the KMS actions are still shown', async () => {
    openLogs({ streaming: { flinkDown: true } })
    const card = await region('Job exceptions and restarts')
    expect(await within(card).findByText(/Flink can't be reached/)).toBeVisible()
    expect(await within(await region('History of KMS actions')).findAllByTestId('kms-history-entry')).not.toHaveLength(0)
  })

  test('more exceptions than shown: the pane says only the latest are shown and Flink holds more', async () => {
    // Flink holds two exceptions of the validation; the source is asked for one, so the answer is cut.
    const original = areas.streaming.getJobExceptions
    const read = vi.spyOn(areas.streaming, 'getJobExceptions').mockImplementation((jobId, options) => original(jobId, { ...options, limit: 1 }))
    openLogs()
    const card = await region('Job exceptions and restarts')
    expect(await within(card).findByText('Only the latest 1 are shown; Flink holds more.')).toBeVisible()
    expect(within(card).getAllByTestId('job-exception')).toHaveLength(1)
    expect(within(card).getByTestId('job-exception')).toHaveTextContent(VALIDATION_EXCEPTION.name)
    read.mockRestore()
  })

  test('all exceptions shown: no note that Flink holds more', async () => {
    openLogs()
    const card = await region('Job exceptions and restarts')
    expect(await within(card).findAllByTestId('job-exception')).toHaveLength(2)
    expect(within(card).queryByText(/Flink holds more/)).toBeNull()
  })

  test('a restart count Flink does not give is a dash and named', async () => {
    const original = areas.streaming.getJobExceptions
    const read = vi.spyOn(areas.streaming, 'getJobExceptions').mockImplementation(async (...args) => ({
      ...(await original(...args)), restarts: null, problems: ['Flink reports no restart count (numRestarts) for this job.'],
    }))
    openLogs()
    const card = await region('Job exceptions and restarts')
    await waitFor(() => expect(within(card).getByTestId('problems')).toHaveTextContent('Flink reports no restart count'))
    expect(within(card).getByTestId('job-restarts')).toHaveTextContent('—')
    read.mockRestore()
  })
})

describe('Logs pane: the history of KMS actions', () => {
  test('each entry with who, when, what, package, version and result', async () => {
    openLogs()
    const history = await region('History of KMS actions')
    const rows = await within(history).findAllByTestId('kms-history-entry')
    expect(rows[0]).toHaveTextContent(/operator.*Dry run: Deploy to Validation \(Flink\).*example.*1\.0\.0.*Succeeded/)
    expect(rows[1]).toHaveTextContent(new RegExp(`${REFUSED.operator}.*Dry run: Undeploy from Validation \\(Flink\\).*example.*0\\.9\\.0.*Refused`))
    expect(rows[1]).toHaveTextContent(REFUSED.reason)
    expect(within(rows[0]).getByRole('time')).toHaveAttribute('dateTime')
  })

  test('an undeploy refused to a role that may not act appears with the operator and the result', async () => {
    openAs('/flink#logs', { notAdmin: true })
    const history = await region('History of KMS actions')
    await within(history).findAllByTestId('kms-history-entry')
    await expect(areas.kms.startAction({ target: 'validation', action: 'undeploy', dryRun: false })).rejects.toMatchObject({ kind: 'unauthorized' })
    await userEvent.click(screen.getByRole('button', { name: 'Read again' }))
    await waitFor(() => expect(within(history).getAllByTestId('kms-history-entry')).toHaveLength(3))
    expect(within(history).getAllByTestId('kms-history-entry')[0]).toHaveTextContent(/operator.*Undeploy from Validation \(Flink\).*example.*0\.9\.0.*Refused/)
  })

  test('the two KMS lists are named apart, each with its one-line explanation, and a success reads Succeeded in both', async () => {
    openAs('/flink#deployment')
    const kms = await region('KMS packages')
    expect(within(kms).getByRole('heading', { name: 'Deployer runs' })).toBeVisible()
    expect(within(kms).getByTestId('deployer-runs-note')).toHaveTextContent(
      'Each Job the KMS deployer ran for a package (verify, deploy, undeploy, import) and each removal, with its outcome; the latest 50.',
    )
    expect(within(kms).getByRole('table', { name: 'Deployer runs' })).toBeVisible()
    expect(within(kms).getAllByTestId('kms-action')[0]).toHaveTextContent(/Dry run: Deploy to Validation \(Flink\).*Succeeded/)
    expect(within(kms).queryByText('Record')).toBeNull()
    await userEvent.click(screen.getByRole('tab', { name: 'Logs' }))
    const history = await region('History of KMS actions')
    expect(within(history).getByTestId('kms-history-note')).toHaveTextContent(
      'Every deploy, undeploy and import an operator asked for, also those refused or whose Job could not start; the latest 50.',
    )
    const [newest] = await within(history).findAllByTestId('kms-history-entry')
    expect(newest).toHaveTextContent(/Dry run: Deploy to Validation \(Flink\).*Succeeded/)
    expect(within(history).queryByText('OK', { exact: true })).toBeNull()
  })

  test('KMS deployment off: the pane says so', async () => {
    openLogs({ kms: { off: true } })
    expect(await within(await region('History of KMS actions')).findByTestId('kms-history-off')).toHaveTextContent('KMS deployment is off in this XANA.')
  })
})

describe('the two log sources on the mock', () => {
  beforeEach(() => resetMock({ controls: { authEnabled: true, streaming: {}, kms: {} } }))

  test('a job\'s exceptions in the documented shape, bounded; an unknown job is not found', async () => {
    const found = await areas.streaming.getJobExceptions(VALIDATION_ID, { limit: 1 })
    expect(checkShape(found, SHAPES.streaming.getJobExceptions)).toEqual([])
    expect(found).toMatchObject({ restarts: 2, truncated: true, exceptions: [{ name: VALIDATION_EXCEPTION.name }] })
    await expect(areas.streaming.getJobExceptions('feedbeef')).rejects.toMatchObject({ kind: 'not_found' })
    writeControls({ streaming: { flinkDown: true } })
    await expect(areas.streaming.getJobExceptions(VALIDATION_ID)).rejects.toMatchObject({ kind: 'unavailable', details: { probe: expect.any(String) } })
  })

  test('a deploy is running in the history until it ends, then OK; a failing one names its reason', async () => {
    const { job } = await areas.kms.startAction({ target: 'validation', action: 'deploy', digest: (await areas.kms.getKmsState()).packages[0].digest, dryRun: false })
    let [entry] = (await areas.kms.listKmsHistory()).actions
    expect(entry).toMatchObject({ job, operator: 'operator', action: 'deploy', result: 'running', package: { name: 'example', version: '1.0.0' } })
    for (let i = 0; i < 20 && !(await areas.kms.getAction(job)).finishedAt; i++);
    ;[entry] = (await areas.kms.listKmsHistory()).actions
    expect(entry).toMatchObject({ result: 'ok', reason: null, finishedAt: expect.any(String) })
    writeControls({ authEnabled: true, kms: { fail: 'validation' } })
    const failing = await areas.kms.startAction({ target: 'validation', action: 'undeploy', dryRun: false })
    for (let i = 0; i < 20 && !(await areas.kms.getAction(failing.job)).finishedAt; i++);
    ;[entry] = (await areas.kms.listKmsHistory({ limit: 1 })).actions
    expect(entry).toMatchObject({ action: 'undeploy', result: 'failed', reason: 'failed: the broker refused the batch (simulated)' })
    expect(checkShape(await areas.kms.listKmsHistory(), SHAPES.kms.listKmsHistory)).toEqual([])
    await expect(areas.kms.listKmsHistory({ limit: 0 })).rejects.toMatchObject({ kind: 'invalid' })
  })
})

describe('the two log sources on the backend source', () => {
  function answer(status, body) {
    const calls = []
    vi.stubGlobal('fetch', vi.fn(async (url, init) => {
      calls.push([init.method, url])
      return new Response(JSON.stringify(body), { status })
    }))
    return calls
  }

  test('reads the routes and maps the keys', async () => {
    const calls = answer(200, {
      job_id: VALIDATION_ID, name: 'iff/shacl-validation', state: 'RUNNING', restarts: 2, truncated: false, checked_at: '2026-12-22T10:00:00Z', problems: [],
      exceptions: [{ at: '2026-12-22T09:00:00Z', name: 'java.lang.IllegalStateException', message: null, stacktrace: null, task: null, location: null, taskmanager: 'tm-1', concurrent: 0 }],
    })
    const exceptions = await bindArea('streaming', backend.streaming).getJobExceptions(VALIDATION_ID, { fresh: true, limit: 5 })
    expect(exceptions).toMatchObject({ jobId: VALIDATION_ID, checkedAt: '2026-12-22T10:00:00Z', exceptions: [{ taskmanager: 'tm-1' }] })
    answer(200, { enabled: true, detail: null, actions: [{ id: 1, at: '2026-12-22T10:00:00Z', operator: 'kim', action: 'undeploy', target: 'validation', dry_run: true, package: null, job: null, result: 'refused', reason: 'No role.', finished_at: null }] })
    const history = await bindArea('kms', backend.kms).listKmsHistory({ limit: 20 })
    expect(history.actions[0]).toMatchObject({ dryRun: true, finishedAt: null, operator: 'kim' })
    expect(checkShape(history, SHAPES.kms.listKmsHistory)).toEqual([])
    expect(calls).toEqual([['GET', `/api/streaming/flink/jobs/${VALIDATION_ID}/exceptions?fresh=true&limit=5`]])
  })

  test('a job id that is not one is refused as the backend says', async () => {
    answer(404, { error: { kind: 'not_found', message: 'Flink doesn\'t know this job.' } })
    await expect(bindArea('streaming', backend.streaming).getJobExceptions('../overview')).rejects.toMatchObject({ area: 'streaming', kind: 'not_found' })
  })
})
