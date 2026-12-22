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

import { areas } from '../../src/data'
import { store } from '../../src/data/sources/mock'
import { FAILURE_REASON, fileProblem, INGEST_STEP_MS } from '../../src/data/sources/mock/knowledgeBaseArea'
import { writeControls } from '../../src/data/sources/mock/controls'
import { resetMock } from '../helpers'

const { knowledgeBase: kb } = areas
const MB = 1024 * 1024

const markdown = (name, text) => ({ name, type: 'text/markdown', size: text.length, dataUrl: `data:text/markdown;base64,${btoa(text)}` })
const pdf = (name, size = 2 * MB) => ({ name, type: 'application/pdf', size, dataUrl: 'data:application/pdf;base64,JVBERi0=' })

beforeEach(() => resetMock())
afterEach(() => vi.useRealTimers())

describe('documents', () => {
  test('the manuals are listed newest first, a failed one with its reason', async () => {
    const docs = await kb.listDocuments()
    expect(docs.map((d) => d.name)).toEqual(expect.arrayContaining(['PB-2200 hydraulic maintenance.pdf', 'PB-2200 spare parts catalogue.pdf']))
    expect(new Set(docs.map((d) => d.name)).size).toBe(docs.length)
    expect([...docs].sort((a, b) => b.uploadedAt.localeCompare(a.uploadedAt))).toEqual(docs)
    expect(docs.find((d) => d.status === 'failed')).toMatchObject({ name: 'Scanned wiring diagrams.pdf', error: expect.stringContaining('scanned images') })
    expect(docs.some((d) => 'pipeline' in d)).toBe(false)
  })

  test('description edit and delete', async () => {
    await kb.updateDescription('Shift handover checklist.md', '  Checks per line.  ')
    expect((await kb.listDocuments()).find((d) => d.name === 'Shift handover checklist.md').description).toBe('Checks per line.')
    await kb.deleteDocument('Shift handover checklist.md')
    expect((await kb.listDocuments()).map((d) => d.name)).not.toContain('Shift handover checklist.md')
    await expect(kb.deleteDocument('Shift handover checklist.md')).rejects.toMatchObject({ kind: 'not_found' })
    await expect(kb.updateDescription('nope.pdf', 'x')).rejects.toMatchObject({ kind: 'not_found' })
  })
})

describe('upload and ingestion', () => {
  test('progress advances in steps until done, with chunks; the document becomes searchable', async () => {
    vi.useFakeTimers()
    const { jobId } = await kb.uploadDocument({ file: markdown('Torque table.md', '# Torque values\nTighten the gauge screws with 12 Nm.\n# Lubrication\nGrease the ball screw monthly.') })
    expect(await kb.getIngestJob(jobId)).toMatchObject({ status: 'queued', progress: 0 })
    expect((await kb.listDocuments()).find((d) => d.name === 'Torque table.md')).toMatchObject({ status: 'queued', jobId, progress: 0 })
    const documents = async () => (await kb.query({ text: 'gauge screws torque' })).map((r) => r.document)
    expect(await documents()).not.toContain('Torque table.md')

    vi.advanceTimersByTime(INGEST_STEP_MS * 2)
    expect(await kb.getIngestJob(jobId)).toMatchObject({ status: 'processing', progress: 0.4 })
    vi.advanceTimersByTime(INGEST_STEP_MS * 3)
    const job = await kb.getIngestJob(jobId)
    expect(job).toMatchObject({ status: 'done', progress: 1, chunks: 2, error: null })
    expect((await kb.listDocuments()).find((d) => d.name === 'Torque table.md')).toMatchObject({ status: 'done', chunks: 2 })

    const [top] = await kb.query({ text: 'gauge screws torque' })
    expect(top).toMatchObject({ document: 'Torque table.md', location: 'section Torque values', score: 1 })
    await kb.deleteDocument('Torque table.md')
    expect(await documents()).not.toContain('Torque table.md')
  })

  test('the playback speed shortens ingestion', async () => {
    vi.useFakeTimers()
    writeControls({ speed: 25 })
    const { jobId } = await kb.uploadDocument({ file: pdf('Valve datasheet.pdf') })
    vi.advanceTimersByTime(200)
    expect((await kb.getIngestJob(jobId)).status).toBe('done')
  })

  test('a corrupt file fails with the reason and can be removed', async () => {
    vi.useFakeTimers()
    const { jobId } = await kb.uploadDocument({ file: pdf('corrupt-manual.pdf') })
    vi.advanceTimersByTime(INGEST_STEP_MS * 5)
    expect(await kb.getIngestJob(jobId)).toMatchObject({ status: 'failed', error: FAILURE_REASON })
    expect((await kb.listDocuments()).find((d) => d.name === 'corrupt-manual.pdf')).toMatchObject({ status: 'failed', error: FAILURE_REASON })
    await kb.deleteDocument('corrupt-manual.pdf')
    await expect(kb.getIngestJob(jobId)).rejects.toMatchObject({ kind: 'not_found' })
  })

  test('unsupported types, oversized files and duplicates are refused', async () => {
    await expect(kb.uploadDocument({ file: { name: 'photo.png', type: 'image/png', size: 10 } })).rejects.toMatchObject({ kind: 'invalid' })
    await expect(kb.uploadDocument({ file: pdf('huge.pdf', 46 * MB) })).rejects.toMatchObject({ kind: 'invalid', message: expect.stringContaining('45 MB') })
    await expect(kb.uploadDocument({ file: pdf('PB-2200 hydraulic maintenance.pdf') })).rejects.toMatchObject({ kind: 'conflict' })
    expect(Object.keys(store.get().kb.jobs)).toHaveLength(0)
  })

  test('files are accepted by extension and MIME type', () => {
    expect(fileProblem({ name: 'a.pdf', type: 'application/pdf', size: 1 })).toBeNull()
    expect(fileProblem({ name: 'a.docx', type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', size: 1 })).toBeNull()
    expect(fileProblem({ name: 'a.md', type: '', size: 1 })).toBeNull()
    expect(fileProblem({ name: 'a.pptx', type: 'application/vnd.openxmlformats-officedocument.presentationml.presentation', size: 1 })).toBeNull()
    expect(fileProblem({ name: 'a.html', type: 'text/html', size: 1 })).toBeNull()
    expect(fileProblem({ name: 'a.pdf', type: 'image/png', size: 1 })).toMatch(/Only PDF/)
    expect(fileProblem({ name: 'a.doc', type: 'application/msword', size: 1 })).toMatch(/Only PDF/)
  })
})

describe('test retrieval', () => {
  test('ranks passages by term overlap, with document, location and score', async () => {
    const results = await kb.query({ text: 'Burr on the parts: protective window?' })
    expect(results[0]).toMatchObject({ document: 'LC-3015 operating manual.pdf', location: 'page 112' })
    expect(results.map((r) => r.score)).toEqual([...results.map((r) => r.score)].sort((a, b) => b - a))
    expect(results.every((r) => r.score > 0 && r.score <= 1)).toBe(true)
  })

  test('is deterministic', async () => {
    const q = { text: 'hydraulic pressure drop valve' }
    expect(await kb.query(q)).toEqual(await kb.query(q))
  })

  test('nothing found, and an empty question', async () => {
    expect(await kb.query({ text: 'xylophone zeppelin' })).toEqual([])
    await expect(kb.query({ text: '  ' })).rejects.toMatchObject({ kind: 'invalid' })
  })
})

describe('the steps of an ingestion', () => {
  test('a job and its document say the step, since when, and the count while indexing', async () => {
    vi.useFakeTimers()
    const { jobId } = await kb.uploadDocument({ file: markdown('Steps.md', '# One\nGauge screws 12 Nm.\n# Two\nGrease monthly.') })
    expect(await kb.getIngestJob(jobId)).toMatchObject({ stage: 'queued', processed: null })
    vi.advanceTimersByTime(INGEST_STEP_MS)
    const parsing = await kb.getIngestJob(jobId)
    expect(parsing).toMatchObject({ stage: 'parsing', processed: null, total: null })
    expect(Date.parse(parsing.stageSince)).not.toBeNaN()
    vi.advanceTimersByTime(INGEST_STEP_MS * 2)
    expect(await kb.getIngestJob(jobId)).toMatchObject({ stage: 'embedding', processed: 3, total: 6 })
    expect((await kb.listDocuments()).find((d) => d.name === 'Steps.md')).toMatchObject({ stage: 'embedding', processed: 3, total: 6 })
    vi.advanceTimersByTime(INGEST_STEP_MS)
    expect((await kb.getIngestJob(jobId)).stage).toBe('describing')
    vi.advanceTimersByTime(INGEST_STEP_MS)
    expect(await kb.getIngestJob(jobId)).toMatchObject({ status: 'done', stage: null, stageSince: null })
  })
})

describe('the number of passages', () => {
  test('the test search returns at most the chosen number, 8 by default, 1 to 20', async () => {
    const text = 'hydraulic pressure oil valve cooler burr window nozzle filter'
    expect((await kb.query({ text })).length).toBeLessThanOrEqual(8)
    expect(await kb.query({ text, limit: 2 })).toHaveLength(2)
    await expect(kb.query({ text, limit: 0 })).rejects.toMatchObject({ kind: 'invalid' })
    await expect(kb.query({ text, limit: 21 })).rejects.toMatchObject({ kind: 'invalid' })
  })
})
