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

import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { store } from '../../src/data/sources/mock'
import { renderApp, renderAppWith, signInMock } from '../helpers'

const open = () => renderApp({ path: '/system#documents', controls: { authEnabled: false } })
const openAs = (controls) => renderAppWith(signInMock, { path: '/system#documents', controls: { authEnabled: true, ...controls } })
const kb = () => screen.findByRole('region', { name: 'Documents (RAG)' })
const row = (name) => document.querySelector(`tr[data-document="${CSS.escape(name)}"]`)
const names = () => [...document.querySelectorAll('tr[data-document]')].map((r) => r.dataset.document)
const markdown = (name, text) => new File([text], name, { type: 'text/markdown' })

function drop(files) {
  fireEvent.drop(screen.getByRole('group', { name: 'Add documents' }), { dataTransfer: { files } })
}

async function documentsLoaded() {
  await waitFor(() => expect(names().length).toBeGreaterThan(0))
}

afterEach(() => vi.useRealTimers())

describe('documents', () => {
  test('the realm’s manuals are listed with their state, date and description, without a pipeline choice', async () => {
    open()
    const region = await kb()
    await documentsLoaded()
    expect(within(region).queryByRole('radio')).not.toBeInTheDocument()
    expect(within(region).getByText(/The agent searches them when it diagnoses a machine/)).toBeVisible()
    expect(names()).toEqual(expect.arrayContaining(['PB-2200 hydraulic maintenance.pdf', 'PB-2200 spare parts catalogue.pdf']))
    const doc = row('PB-2200 hydraulic maintenance.pdf')
    expect(within(doc).getByText('Done')).toBeVisible()
    expect(within(doc).getByText('Hydraulic system maintenance for press brakes 01 and 02.')).toBeVisible()
    expect(doc.querySelector('time')).toHaveAttribute('dateTime')
    expect(within(region).getByRole('table', { name: 'Documents (RAG)' })).toBeVisible()
  })

  test('without documents it says so', async () => {
    renderAppWith(() => { store.update((s) => { s.kb.documents = []; return s }) }, { path: '/system#documents', controls: { authEnabled: false } })
    const region = await kb()
    expect(await within(region).findByText('No documents have been uploaded yet.')).toBeVisible()
    expect(within(region).getByText('Drop documents above or choose files to add them.')).toBeVisible()
  })
})

describe('who may', () => {
  test('a Factory-Admin may add, describe and delete', async () => {
    openAs({ users: { notTenantAdmin: true } })
    const region = await kb()
    await documentsLoaded()
    expect(within(region).getByRole('group', { name: 'Add documents' })).toBeVisible()
    expect(within(row('Shift handover checklist.md')).getByRole('button', { name: 'Delete Shift handover checklist.md' })).toBeVisible()
  })

  test('a tenant superuser without factory roles may add and delete too', async () => {
    openAs({ noReadRole: true })
    const region = await kb()
    await documentsLoaded()
    expect(within(region).getByRole('group', { name: 'Add documents' })).toBeVisible()
    expect(within(row('Shift handover checklist.md')).getByRole('button', { name: 'Edit description of Shift handover checklist.md' })).toBeVisible()
  })

  test('a reader sees the manuals and the test search, without the controls that change them', async () => {
    openAs({ noWriteRole: true, users: { notTenantAdmin: true } })
    const region = await kb()
    await documentsLoaded()
    expect(within(region).queryByRole('group', { name: 'Add documents' })).not.toBeInTheDocument()
    expect(within(row('Shift handover checklist.md')).queryByRole('button')).not.toBeInTheDocument()
    expect(within(region).getByRole('button', { name: 'Run test query' })).toBeVisible()
  })

  test('without a factory role or the tenant role the manuals are not shown', async () => {
    openAs({ noReadRole: true, users: { notTenantAdmin: true } })
    const region = await kb()
    expect(within(region).getByText(/You may not see the documents \(RAG\)/)).toBeVisible()
    expect(within(region).queryByRole('table')).not.toBeInTheDocument()
  })
})

describe('upload', () => {
  test('a dropped document appears with progress and shows as done with its chunks', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    open()
    await kb()
    await documentsLoaded()
    drop([markdown('Torque table.md', '# Torque values\nGauge screws 12 Nm.\n# Lubrication\nGrease the ball screw monthly.')])
    await waitFor(() => expect(row('Torque table.md')).not.toBeNull())
    await act(() => vi.advanceTimersByTimeAsync(1000))
    await waitFor(() => expect(within(row('Torque table.md')).getByText(/Step 1 of 4: Reading the document: text, tables and figures/)).toBeVisible())
    await act(() => vi.advanceTimersByTimeAsync(800))
    await waitFor(() => expect(within(row('Torque table.md')).getByText(/Step 2 of 4: Splitting it into sections · for \d+ s/)).toBeVisible())
    expect(within(row('Torque table.md')).getByText('Processing')).toBeVisible()
    // No count yet: a moving bar says that work goes on.
    expect(within(row('Torque table.md')).getByRole('progressbar', { name: 'Ingestion of Torque table.md is going on' })).not.toHaveAttribute('value')
    await act(() => vi.advanceTimersByTimeAsync(800))
    await waitFor(() => expect(within(row('Torque table.md')).getByText(/Step 3 of 4: Indexing sections and figures · 3 of 6/)).toBeVisible())
    expect(within(row('Torque table.md')).getByRole('progressbar', { name: 'Ingestion progress of Torque table.md' })).toHaveAttribute('value', '50')
    await act(() => vi.advanceTimersByTimeAsync(4000))
    await waitFor(() => expect(within(row('Torque table.md')).getByText('Done')).toBeVisible())
    expect(within(row('Torque table.md')).getByRole('cell', { name: '2' })).toBeVisible()
    expect(within(row('Torque table.md')).queryByRole('progressbar')).not.toBeInTheDocument()
  })

  test('documents can also be chosen with the file picker', async () => {
    const user = userEvent.setup()
    open()
    const region = await kb()
    await documentsLoaded()
    await user.upload(within(region).getByLabelText('Or choose files'), new File(['%PDF-1.4'], 'Valve datasheet.pdf', { type: 'application/pdf' }))
    await waitFor(() => expect(row('Valve datasheet.pdf')).not.toBeNull())
    expect(store.get().kb.documents.find((d) => d.name === 'Valve datasheet.pdf').status).toBe('queued')
  })

  test('unsupported types and files above the size limit are refused with the reason, and nothing is uploaded', async () => {
    open()
    const region = await kb()
    await documentsLoaded()
    const big = new File(['x'], 'Large manual.pdf', { type: 'application/pdf' })
    Object.defineProperty(big, 'size', { value: 46 * 1024 * 1024 })
    drop([new File(['x'], 'photo.png', { type: 'image/png' }), big])
    const alert = await within(region).findByRole('alert')
    expect(alert).toHaveTextContent('photo.png was refused: only PDF, Word (.docx), PowerPoint (.pptx), HTML and Markdown documents can be added.')
    expect(alert).toHaveTextContent('Large manual.pdf was refused: the file is larger than 45 MB.')
    expect(Object.keys(store.get().kb.jobs)).toHaveLength(0)
    expect(names()).not.toContain('photo.png')
  })

  test('a failed ingestion shows the reason and the document can be removed', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    open()
    await kb()
    await documentsLoaded()
    drop([new File(['%PDF'], 'corrupt-manual.pdf', { type: 'application/pdf' })])
    await waitFor(() => expect(row('corrupt-manual.pdf')).not.toBeNull())
    await act(() => vi.advanceTimersByTimeAsync(5000))
    await waitFor(() => expect(within(row('corrupt-manual.pdf')).getByText('Failed')).toBeVisible())
    expect(within(row('corrupt-manual.pdf')).getByText(/could not be parsed/)).toBeVisible()
    await user.click(within(row('corrupt-manual.pdf')).getByRole('button', { name: 'Delete corrupt-manual.pdf' }))
    await user.click(within(screen.getByRole('dialog', { name: 'Delete corrupt-manual.pdf?' })).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(row('corrupt-manual.pdf')).toBeNull())
  })
})

describe('describe and delete', () => {
  test('edit and save a description', async () => {
    const user = userEvent.setup()
    open()
    await kb()
    await documentsLoaded()
    const doc = row('Shift handover checklist.md')
    await user.click(within(doc).getByRole('button', { name: 'Edit description of Shift handover checklist.md' }))
    const field = within(doc).getByLabelText('Description of Shift handover checklist.md')
    await user.clear(field)
    await user.type(field, 'Checks per line and shift.')
    await user.click(within(doc).getByRole('button', { name: 'Save description' }))
    expect(await within(row('Shift handover checklist.md')).findByText('Checks per line and shift.')).toBeVisible()
  })

  test('delete a document after confirmation', async () => {
    const user = userEvent.setup()
    open()
    await kb()
    await documentsLoaded()
    await user.click(within(row('Shift handover checklist.md')).getByRole('button', { name: 'Delete Shift handover checklist.md' }))
    const dialog = screen.getByRole('dialog', { name: 'Delete Shift handover checklist.md?' })
    expect(dialog).toHaveTextContent('removed from the documents (RAG); the agent no longer finds its passages')
    expect(names()).toContain('Shift handover checklist.md')
    await user.click(within(dialog).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(names()).not.toContain('Shift handover checklist.md'))
  })
})

describe('test retrieval', () => {
  test('ranked passages with source document, page or section, and score', async () => {
    const user = userEvent.setup()
    open()
    const region = await kb()
    await user.type(within(region).getByLabelText('Question'), 'burr protective window')
    await user.click(within(region).getByRole('button', { name: 'Run test query' }))
    const list = await within(region).findByRole('list', { name: 'Retrieved passages' })
    const items = within(list).getAllByRole('listitem')
    expect(items.length).toBeGreaterThan(1)
    expect(items[0]).toHaveTextContent('LC-3015 operating manual.pdf')
    expect(items[0]).toHaveTextContent(/page \d+/)
    expect(items[0]).toHaveTextContent(/Score \d\.\d\d/)
    const scores = items.map((i) => Number(i.textContent.match(/Score (\d\.\d\d)/)[1]))
    expect(scores).toEqual([...scores].sort((a, b) => b - a))
  })

  test('no passages found', async () => {
    const user = userEvent.setup()
    open()
    const region = await kb()
    await user.type(within(region).getByLabelText('Question'), 'xylophone zeppelin')
    await user.click(within(region).getByRole('button', { name: 'Run test query' }))
    expect(await within(region).findByText('No passages were found.')).toBeVisible()
  })
})

describe('the steps of an ingestion', () => {
  test('each step with its number, the count while indexing and how long it has run', async () => {
    const { ingestStage, elapsed } = await import('../../src/features/system/documents')
    const now = Date.parse('2026-12-19T10:03:05Z')
    const since = '2026-12-19T10:00:00Z'
    expect(ingestStage({ stage: 'parsing', stageSince: since }, now)).toEqual({
      text: 'Step 1 of 4: Reading the document: text, tables and figures · for 3 min', step: 1, steps: 4, fraction: null,
    })
    expect(ingestStage({ stage: 'embedding', stageSince: since, processed: 45, total: 99 }, now).text).toBe('Step 3 of 4: Indexing sections and figures · 45 of 99 · for 3 min')
    expect(ingestStage({ stage: 'embedding', processed: 45, total: 99 }, now).fraction).toBeCloseTo(45 / 99)
    expect(ingestStage({ stage: 'describing' }, now).text).toBe('Step 4 of 4: Writing a description for the agent')
    expect(ingestStage({ stage: 'downloading_models', stageSince: since }, now).text).toBe('Preparing the document reader (first time only) · for 3 min')
    expect(ingestStage({ stage: 'queued' }, now).text).toBe('Waiting to start')
    expect(ingestStage({ stage: 'something new' }, now).text).toBe('Waiting to start')
    expect([elapsed('2026-12-19T10:02:20Z', now), elapsed('2026-12-19T08:58:05Z', now), elapsed(null, now)]).toEqual(['45 s', '1 h 5 min', null])
  })
})

describe('how many passages the test search shows', () => {
  test('the operator chooses the number; 8 by default', async () => {
    const user = userEvent.setup()
    open()
    const region = await kb()
    const passages = within(region).getByLabelText('Passages')
    expect(passages).toHaveValue(8)
    await user.type(within(region).getByLabelText('Question'), 'hydraulic pressure oil valve cooler')
    await user.click(within(region).getByRole('button', { name: 'Run test query' }))
    const many = (await within(region).findByRole('list', { name: 'Retrieved passages' })).querySelectorAll('li').length
    expect(many).toBeGreaterThan(2)
    await user.clear(passages)
    await user.type(passages, '2')
    await user.click(within(region).getByRole('button', { name: 'Run test query' }))
    await waitFor(() => expect(within(region).getByRole('list', { name: 'Retrieved passages' }).querySelectorAll('li')).toHaveLength(2))
  })

  test('a number out of range is refused before searching', async () => {
    const user = userEvent.setup()
    const query = vi.spyOn((await import('../../src/data')).knowledgeBase, 'query')
    open()
    const region = await kb()
    await user.type(within(region).getByLabelText('Question'), 'oil')
    for (const wrong of ['0', '21', '2.5']) {
      await user.clear(within(region).getByLabelText('Passages'))
      await user.type(within(region).getByLabelText('Passages'), wrong)
      await user.click(within(region).getByRole('button', { name: 'Run test query' }))
      expect(await within(region).findByRole('alert')).toHaveTextContent('Choose 1 to 20 passages.')
      expect(within(region).getByLabelText('Passages')).toHaveAttribute('aria-invalid', 'true')
    }
    expect(query).not.toHaveBeenCalled()
    query.mockRestore()
  })
})
