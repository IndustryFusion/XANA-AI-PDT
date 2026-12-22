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

import { screen, waitFor, within } from '@testing-library/react'
import { vi } from 'vitest'
import userEvent from '@testing-library/user-event'
import { reduceRunEvent } from '../../src/data/useRun'
import { writeControls } from '../../src/data/sources/mock/controls'
import { paths } from '../../src/app/router'
import StepFeed from '../../src/features/incidents/StepFeed'
import { DecisionCard, HypothesisList } from '../../src/features/incidents/Analysis'
import { ApprovalPanel, OutcomePanel } from '../../src/features/incidents/panels'
import SharedEntities from '../../src/features/incidents/SharedEntities'
import { addRun, findRun, renderApp, renderAppWith, renderWithRouter, signInMock } from '../helpers'
import { dataspace, runs } from '../../src/data'
import { DataError } from '../../src/data/errors'
import { store } from '../../src/data/sources/mock'

const controls = { authEnabled: false, speed: 50 }
const openRun = (runId, extra = {}) => renderApp({ path: paths.run(runId), controls: { ...controls, ...extra } })
/** Arranges a run with `addRun(options)` and opens it. */
const openNew = (options) => renderAppWith(() => addRun(options), { controls })
const panel = (name) => screen.findByRole('region', { name })
const confirm = ['confirmResolution', { confirmed: true }]

describe('useRun reducer', () => {
  const run = { runId: 'r', status: 'running', data: {}, steps: [], escalation: null }

  test('applies steps and status changes to the snapshot', () => {
    let s = reduceRunEvent({ phase: 'loading', run: null }, { type: 'snapshot', run })
    s = reduceRunEvent(s, { type: 'step', node: 'observe', output: { summary: 'x' }, at: '2026-11-02T10:00:00Z' })
    s = reduceRunEvent(s, { type: 'status', status: 'awaiting_input', data: { question: 'q' }, summary: { incidentId: 7 } })
    expect(s.run).toMatchObject({ status: 'awaiting_input', incidentId: 7, data: { question: 'q' } })
    expect(s.run.steps).toHaveLength(1)
  })

  test('shows reconnecting, and the next snapshot replaces the state', () => {
    let s = reduceRunEvent({ phase: 'loading', run: null }, { type: 'snapshot', run })
    s = reduceRunEvent(s, { type: 'connection', state: 'reconnecting' })
    expect(s.connection).toBe('reconnecting')
    const fresh = { ...run, status: 'awaiting_machine_builder', steps: [{ node: 'message', output: {}, at: 'x' }] }
    s = reduceRunEvent(s, { type: 'snapshot', run: fresh })
    expect(s).toEqual({ phase: 'ready', run: fresh, connection: 'live', error: null })
  })
})

describe('run header', () => {
  test('an escalated run shows incident number, escalation reference, machine, issue and status', async () => {
    openRun('run-1003')
    expect(await screen.findByRole('heading', { name: 'Incident #43', level: 2 })).toBeVisible()
    expect(screen.getAllByText('ESC-2047')[0]).toBeVisible()
    expect(screen.getByRole('link', { name: 'chiller-01' })).toBeVisible()
    expect(screen.getByText('Coolant temperature above set point, laser source derating', { selector: '.run-header__issue' })).toBeVisible()
    expect(screen.getAllByText('Awaiting machine builder')[0]).toBeVisible()
  })
})

describe('operator input at the end of the run', () => {
  test('the panel to answer follows steps, hypotheses and decision, and the header jumps to it', async () => {
    const user = userEvent.setup()
    openRun('run-1004')
    const answer = await panel(/Did this solve the problem/)
    const order = (a, b) => a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING
    for (const name of ['Agent steps', 'Decision']) expect(order(await panel(name), answer)).toBeTruthy()
    expect(answer.closest('#run-input')).not.toBeNull()
    await user.click(screen.getByRole('button', { name: /Your input is needed/ }))
    expect(document.activeElement).toBe(document.getElementById('run-input'))
  })

  test('without a question for the operator there is no jump button', async () => {
    openRun('run-1003')
    await screen.findByRole('heading', { name: 'Incident #43', level: 2 })
    expect(screen.queryByRole('button', { name: /Your input is needed/ })).not.toBeInTheDocument()
  })
})

describe('live step feed', () => {
  test('steps stream in at the end with a progress indication while running', async () => {
    openRun('run-1001')
    const feed = await panel('Agent steps')
    expect(within(feed).getByRole('status')).toHaveTextContent('The agent is working…')
    await within(feed).findByText('Validate')
    const kinds = within(feed).getAllByRole('listitem').filter((li) => li.classList.contains('step')).map((li) => li.dataset.node)
    expect(kinds.slice(0, 5)).toEqual(['observe', 'retrieve_manuals', 'hypothesize', 'retrieve_evidence', 'validate'])
    await within(feed).findByText('Decide')
    await waitFor(() => expect(within(feed).queryByRole('status')).not.toBeInTheDocument())
  })

  const steps = [
    { node: 'observe', input: null, output: { summary: 'Values read', sources: [{ source: 'Broker', status: 'ok' }], partialData: false }, at: '2026-11-02T10:00:00Z' },
    { node: 'thermal_imaging', input: null, output: { hotspot: 'Valve block', maxTemperature: 71 }, at: '2026-11-02T10:01:00Z' },
    { node: 'policy_check', input: null, output: { tier: 'Tier 1 · machine data', recipient: 'Formwerk', sent: ['Machine attributes'], withheld: ['Oil analysis report'], decision: 'Items beyond the tier wait.' }, at: '2026-11-02T10:02:00Z' },
  ]

  test('unknown step kinds are shown generically with kind and output', () => {
    renderWithRouter(<StepFeed steps={steps} running={false} />)
    expect(screen.getByText('Thermal imaging')).toBeVisible()
    expect(screen.getByText('Hotspot: Valve block · Max temperature: 71')).toBeVisible()
  })

  test('expanding a step shows its output as labelled fields', async () => {
    renderWithRouter(<StepFeed steps={steps} running={false} />)
    const toggle = screen.getByRole('button', { name: 'Show details of Observe step' })
    await userEvent.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    const details = screen.getByRole('region', { name: 'Output of Observe step' })
    expect(within(details).getByText('Summary', { selector: 'dt' }).nextSibling).toHaveTextContent('Values read')
    expect(within(details).getByText('Partial data', { selector: 'dt' }).nextSibling).toHaveTextContent('No')
  })

  test('a policy check lists what was sent, the tier and what was withheld', async () => {
    renderWithRouter(<StepFeed steps={steps} running={false} />)
    const item = screen.getByText('Policy check').closest('li')
    await userEvent.click(within(item).getByRole('button', { name: /Show details/ }))
    const field = (label) => within(item).getAllByText(label, { selector: 'dt' })[0].nextSibling
    expect(field('Tier')).toHaveTextContent('Tier 1 · machine data')
    expect(field('Sent')).toHaveTextContent('Machine attributes')
    expect(field('Withheld')).toHaveTextContent('Oil analysis report')
  })

  test('observe, hypothesize, validate and decide each say in one line what they found', () => {
    const at = '2026-11-02T10:00:00Z'
    const ids = (n) => Array.from({ length: n }, (_, i) => ({ id: `h${i}`, title: `H${i}`, confidence: 0.5, evidence: [] }))
    const summaries = [
      { node: 'observe', output: { entities: ['a', 'b', 'c', 'd'], signals: [1, 2, 3, 4, 5, 6].map((n) => ({ name: `s${n}` })), partialData: true }, at },
      { node: 'observe', output: { entities: ['a'], signals: [{ name: 's' }], partialData: false }, at },
      { node: 'hypothesize', output: { hypotheses: ids(3) }, at },
      { node: 'validate', output: { hypotheses: ids(2) }, at },
      { node: 'decide', output: { rootCause: 'Worn pump', confidence: 0.92, threshold: 0.9 }, at },
      { node: 'decide', output: {}, at },
    ]
    renderWithRouter(<StepFeed steps={summaries} running={false} />)
    const lines = [...document.querySelectorAll('.step__summary')].map((el) => el.textContent)
    expect(lines).toEqual([
      'Found 4 entities, 6 signals; continuing with partial data',
      'Found 1 entity, 1 signal',
      'Generated 3 hypotheses',
      '2 hypotheses survived validation',
      'Root cause: Worn pump',
      'Decision pending…',
    ])
  })

  test('a support request is a step "Support request" with its reference and recipient', () => {
    const sent = { node: 'escalate', input: null, output: { escalationRef: 'ESC-7', recipient: 'Test Builder', tier: 'Tier 1 · machine data', sent: ['Machine attributes'] }, at: '2026-11-02T10:03:00Z' }
    renderWithRouter(<StepFeed steps={[sent]} running={false} />)
    const item = screen.getByText('Support request').closest('li')
    expect(item.dataset.node).toBe('escalate')
    expect(within(item).getByText('Support request ESC-7 sent to Test Builder')).toBeVisible()
  })

  test('without steps the feed says the diagnostics are in progress, or that none were recorded', () => {
    const { rerender } = renderWithRouter(<StepFeed steps={[]} running />)
    expect(screen.getByText('Diagnostics in progress…')).toBeVisible()
    rerender(<StepFeed steps={[]} running={false} />)
    expect(screen.getByText('No diagnostic steps recorded.')).toBeVisible()
    expect(screen.queryByText('Diagnostics in progress…')).not.toBeInTheDocument()
  })
})

describe('the manuals in the feed', () => {
  const at = '2026-11-02T10:00:00Z'
  const passage = (id, document, location) => ({ id, document, location, score: 0.8, text: `Text of ${document}` })
  const found = {
    node: 'retrieve_manuals',
    input: { documents: 2 },
    output: {
      queries: ['oil temperature'], documents: ['a.pdf', 'b.pdf'],
      passages: [passage('m1', 'a.pdf', 'p. 4'), passage('m2', 'b.pdf', 'p. 9'), passage('m3', 'a.pdf', 'p. 5'), passage('m4', 'a.pdf', 'p. 6')],
      sources: [{ source: 'Documents (RAG)', status: 'ok', detail: '4 passages from 1 query.' }],
    },
    at,
  }
  const evidence = { node: 'retrieve_evidence', input: {}, output: { queries: ['q'], passages: [passage('e1', 'a.pdf', 'p. 4')], sources: [] }, at }
  const decided = { node: 'decide', input: {}, output: { rootCause: 'Cooler', confidence: 0.92, threshold: 0.9, references: [{ document: 'a.pdf', location: 'p. 4' }, { document: 'b.pdf', location: '' }] }, at }

  test('the retrieval steps say what they found and show the best passages with their details', async () => {
    renderWithRouter(<StepFeed steps={[found, evidence, decided]} running={false} />)
    const manuals = screen.getByText('Documents (RAG)', { selector: '.step-badge' }).closest('li')
    expect(manuals).toHaveTextContent('4 passages from 2 documents for the issue')
    await userEvent.click(within(manuals).getByRole('button', { name: /Show details/ }))
    const listed = within(within(manuals).getByRole('list', { name: 'Passages found in the documents' })).getAllByRole('listitem')
    expect(listed).toHaveLength(3)
    expect(listed[0]).toHaveTextContent('a.pdf, p. 4: Text of a.pdf')
    const second = screen.getByText('Document evidence').closest('li')
    expect(second).toHaveTextContent('1 passage from 1 document for the hypotheses')
  })

  test('the documents step says which documents were chosen and why', async () => {
    const chosen = { ...found, output: { ...found.output, selection: [
      { name: 'a.pdf', criterion: 'machine', reason: 'Press P-200 in its description' },
      { name: 'b.pdf', criterion: 'issue', reason: 'oil temperature alarms' },
    ] } }  // prettier-ignore
    renderWithRouter(<StepFeed steps={[chosen]} running={false} />)
    await userEvent.click(screen.getByRole('button', { name: /Show details/ }))
    const items = within(screen.getByRole('list', { name: 'Documents chosen' })).getAllByRole('listitem')
    expect(items[0]).toHaveTextContent('a.pdf (matches the machine): Press P-200 in its description')
    expect(items[1]).toHaveTextContent('b.pdf (helps with the issue): oil temperature alarms')
  })

  test('the validation names the hypotheses it removed', async () => {
    const validated = { node: 'validate', input: {}, output: { hypotheses: [{ id: 'a', title: 'Cooler', confidence: 0.75, evidence: [] }], dropped: [{ id: 'b', title: 'Sensor fault', verdict: 'refuted', confidence: 0.1 }] }, at }
    renderWithRouter(<StepFeed steps={[validated]} running={false} />)
    await userEvent.click(screen.getByRole('button', { name: /Show details/ }))
    expect(screen.getByText('Validate').closest('li')).toHaveTextContent('Removed below 0.20: Sensor fault (refuted, 10%)')
  })

  test('a decision names the places in the manuals it relied on', async () => {
    renderWithRouter(<StepFeed steps={[decided]} running={false} />)
    await userEvent.click(screen.getByRole('button', { name: /Show details/ }))
    expect(screen.getByText('Decide').closest('li')).toHaveTextContent('Based on the documents (RAG): a.pdf, p. 4; b.pdf')
  })

  test('unreachable or empty manuals show why', () => {
    const down = { ...found, output: { ...found.output, passages: [], sources: [{ source: 'Documents (RAG)', status: 'unavailable', detail: 'The document service (RAG) is not reachable (ConnectError). Went on without the documents.' }] } }
    const none = { ...found, output: { ...found.output, passages: [], sources: [{ source: 'Documents (RAG)', status: 'ok', detail: 'No documents (RAG) are uploaded for this realm.' }] } }
    renderWithRouter(<StepFeed steps={[down, none]} running={false} />)
    expect(screen.getByText(/not reachable \(ConnectError\)\. Went on without the documents\./)).toBeVisible()
    expect(screen.getByText('No documents (RAG) are uploaded for this realm.')).toBeVisible()
    expect(screen.queryByRole('list', { name: 'Passages found in the documents' })).not.toBeInTheDocument()
  })
})

describe('hypotheses and decision', () => {
  const at = '2026-11-02T10:00:00Z'
  const proposed = { node: 'hypothesize', output: { hypotheses: [{ id: 'a', title: 'Valve', confidence: 0.7, evidence: ['e1'] }, { id: 'b', title: 'Pump', confidence: 0.5, evidence: [] }] }, at }
  const validated = { node: 'validate', output: { hypotheses: [{ id: 'a', title: 'Valve', confidence: 0.3, evidence: ['e1'], validation: 'Ruled out by idle pressure' }, { id: 'b', title: 'Pump', confidence: 0.84, evidence: ['Running hours'], validation: 'Delivery 82 %' }] }, at }

  test('validated hypotheses replace the proposal, ordered by confidence with notes', () => {
    const { rerender } = renderWithRouter(<HypothesisList steps={[proposed]} />)
    expect(screen.getByRole('heading', { name: 'Hypotheses' })).toBeVisible()
    rerender(<HypothesisList steps={[proposed, validated]} />)
    expect(screen.getByRole('heading', { name: 'Validated hypotheses' })).toBeVisible()
    const items = screen.getAllByRole('listitem').filter((li) => li.classList.contains('hypothesis-card'))
    expect(items.map((li) => li.querySelector('.hypothesis-card__title').textContent)).toEqual(['Pump', 'Valve'])
    expect(items[0]).toHaveTextContent('84%')
    expect(items[0]).toHaveTextContent('Running hours')
    expect(items[0]).toHaveTextContent('Delivery 82 %')
  })

  test('hypotheses are colour-coded by confidence: high green, medium amber, low red', () => {
    renderWithRouter(<HypothesisList steps={[proposed, validated]} />)
    const items = screen.getAllByRole('listitem').filter((li) => li.classList.contains('hypothesis-card'))
    expect(within(items[0]).getByText('84%')).toHaveClass('confidence--high')
    expect(within(items[0]).getByRole('meter', { name: 'Confidence' })).toHaveAttribute('aria-valuenow', '84')
    expect(within(items[1]).getByText('30%')).toHaveClass('confidence--low')
  })

  test('the decision card shows root cause and, highlighted, the recommended action', () => {
    renderWithRouter(<DecisionCard steps={[{ node: 'decide', output: { rootCause: 'Worn pump', recommendedAction: 'Replace pump', confidence: 0.84 }, at }]} />)
    const card = screen.getByRole('region', { name: 'Decision' })
    expect(card).toHaveTextContent('Root cause')
    expect(card).toHaveTextContent('Worn pump')
    expect(within(card).getByText('Replace pump')).toHaveClass('decision-card__value--action')
  })

  test('no decision card while the run asks the operator for more information', () => {
    const decide = { node: 'decide', output: { rootCause: 'Worn pump', recommendedAction: 'Replace pump', confidence: 0.4 }, at }
    renderWithRouter(<DecisionCard steps={[decide]} status="awaiting_input" />)
    expect(screen.queryByRole('region', { name: 'Decision' })).not.toBeInTheDocument()
  })
})

describe('state panels', () => {
  test('clarification: question, confidence, text and files; submitting resumes the run', async () => {
    const user = userEvent.setup()
    openRun('run-1002')
    const p = await panel(/Insufficient confidence/)
    expect(p).toHaveTextContent('I cannot reach a confident conclusion (confidence: 48%)')
    expect(p).toHaveTextContent('Insufficient confidence (48%)')
    expect(within(p).getByLabelText('Attach files (optional)')).toBeVisible()
    expect(within(p).getByRole('button', { name: 'Contact machine builder' })).toBeVisible()
    expect(within(p).getByRole('button', { name: 'Close' })).toBeVisible()
    expect(screen.queryByRole('region', { name: 'Decision' })).not.toBeInTheDocument()
    await user.type(within(p).getByLabelText('Additional context'), 'Only on parts longer than 2 m.')
    await user.click(within(p).getByRole('button', { name: 'Provide more info' }))
    expect(await screen.findAllByText('Running')).not.toHaveLength(0)
    const feed = await panel('Agent steps')
    expect(await within(feed).findByText(/Operator clarified: “Only on parts longer than 2 m.”/)).toBeVisible()
    expect(await panel(/Did this solve the problem/)).toBeVisible()
  })

  test('confirm resolution shows root cause, action and the rejected ones; rejecting starts a new round', async () => {
    const user = userEvent.setup()
    openRun('run-1004')
    const p = await panel(/Did this solve the problem/)
    expect(p).toHaveTextContent('I identified a likely root cause (confidence:')
    const decision = screen.getByRole('region', { name: 'Decision' })
    expect(decision).toHaveTextContent('Worn electrode in the left spray gun')
    expect(decision).toHaveTextContent('Replace the electrode')
    const cited = within(decision).getByRole('list', { name: 'Documents the resolution relies on' })
    expect(within(cited).getAllByRole('listitem')[0]).toHaveTextContent(/, p\. \d+$/)
    await user.click(within(p).getByRole('button', { name: 'No — still not fixed' }))
    await user.click(within(p).getByRole('button', { name: 'Analyse again' }))
    expect(within(p).getByText('Describe what is still wrong so the agent can analyse again.')).toBeVisible()
    await user.type(within(p).getByLabelText('What is still wrong?'), 'Electrode replaced yesterday.')
    await user.click(within(p).getByRole('button', { name: 'Analyse again' }))
    await waitFor(() => expect(screen.queryByRole('region', { name: /Did this solve the problem/ })).not.toBeInTheDocument())
    const next = await panel(/Did this solve the problem/)
    expect(next).toHaveTextContent('Analysis round 2 — 1 earlier proposal was rejected.')
    await user.click(within(next).getByText('Previously rejected (1)'))
    const rejected = within(next).getByRole('list', { name: 'Previously rejected resolutions' })
    expect(rejected).toHaveTextContent('Worn electrode in the left spray gun')
    expect(rejected).toHaveTextContent('Electrode replaced yesterday.')
    expect(await within(screen.getByRole('region', { name: 'Decision' })).findByText('Powder hose partly blocked')).toBeVisible()
  })

  test('diagnostics show the agent steps first, then the hypotheses, then the decision', async () => {
    openRun('run-1004')
    await panel(/Did this solve the problem/)
    const headings = screen.getAllByRole('heading', { level: 3 }).map((h) => h.textContent)
    const order = ['Agent steps', 'Validated hypotheses', 'Decision'].map((t) => headings.indexOf(t))
    expect(order.every((i) => i >= 0)).toBe(true)
    expect([...order].sort((a, b) => a - b)).toEqual(order)
  })

  test('when the resolution did not help the operator can contact the machine builder', async () => {
    const user = userEvent.setup()
    openRun('run-1004')
    const p = await panel(/Did this solve the problem/)
    await user.click(within(p).getByRole('button', { name: 'No — still not fixed' }))
    await user.click(within(p).getByRole('button', { name: 'Contact machine builder' }))
    const dialog = await screen.findByRole('dialog', { name: 'Send a support request to the machine builder' })
    await user.click(await within(dialog).findByRole('button', { name: 'Send request' }))
    expect(await screen.findByRole('region', { name: /^Waiting for/ })).toHaveTextContent(/Support request ESC-\d+ sent/)
    expect(screen.queryByRole('region', { name: /Did this solve the problem/ })).not.toBeInTheDocument()
  })

  test('recommendation review shows summary and ordered actions; resolved completes the run', async () => {
    const user = userEvent.setup()
    openNew({ scenario: 'mb_recommendation', machine: 'chiller-01', actions: [['escalate']] })
    const p = await panel('Recommendation from CoolFlow Process Cooling')
    expect(p).toHaveTextContent('Condenser fouling')
    expect(within(p).getAllByRole('listitem').map((li) => li.textContent)).toEqual([
      'Clean the condenser with compressed air', 'Check the condenser fan direction', 'Lower the set point hysteresis to 1 K', 'Monitor coolant temperature for one shift',
    ])
    expect(within(p).getByRole('button', { name: 'Still failing' })).toBeVisible()
    expect(within(p).getByRole('button', { name: 'Escalate to direct contact' })).toBeVisible()
    await user.click(within(p).getByRole('button', { name: 'Resolved' }))
    expect(await panel('Completed')).toBeVisible()
  })

  test('operator approval shows requested, automatically sent and approval-needing data', async () => {
    const user = userEvent.setup()
    openNew({ scenario: 'request_beyond_tier', machine: 'press-brake-02', actions: [['escalate']] })
    const runId = window.location.pathname.split('/').pop()
    const p = await panel('Data request needs your approval')
    expect(within(p).getByRole('region', { name: 'Within the sharing tier' })).toHaveTextContent('Hydraulic pressure and oil temperature, last 24 h')
    expect(within(p).getByRole('region', { name: 'Needs approval' })).toHaveTextContent('Hydraulic oil analysis report')
    await user.type(within(p).getByLabelText('Note to the machine builder (optional)'), 'Only for this incident.')
    await user.click(within(p).getByRole('button', { name: 'Decline' }))
    await waitFor(() => expect(findRun(runId).status).toBe('awaiting_machine_builder'))
  })

  test('the approval panel names the entities whose data would go out', async () => {
    openRun('run-1001')
    renderWithRouter(<ApprovalPanel run={{ runId: 'run-1001', data: { builder: 'B', text: 'More', tier: 'minimal', requested: [{ label: 'Related entities', category: 'twin:adjacents' }] } }} />)
    const list = await screen.findByRole('list', { name: 'Entities whose data is sent' })
    expect(within(list).getAllByRole('listitem').length).toBeGreaterThan(0)
  })

  test('no linked entity is said, not hidden', () => {
    renderWithRouter(<SharedEntities entities={[]} />)
    expect(screen.getByText(/the file would be empty/)).toBeVisible()
  })

  test('the approval panel shows the builder\'s current access here, read again on refresh', async () => {
    const user = userEvent.setup()
    openNew({ scenario: 'request_beyond_tier', machine: 'press-brake-02', actions: [['escalate']] })
    const p = await panel('Data request needs your approval')
    const access = await within(p).findByRole('region', { name: "The machine builder's current access" })
    const builderId = findRun(window.location.pathname.split('/').pop()).escalation.recipient.id
    await waitFor(() => expect(access.querySelector('[data-capability="twin:history"]')).not.toBeNull())
    const before = access.querySelector('[data-capability="twin:history"]').textContent
    const next = before.includes('Denied') ? 'granted' : 'denied'
    store.update((s) => { s.dataspace.policies[builderId] = { ...s.dataspace.policies[builderId], 'twin:history': next }; return s })
    await user.click(within(access).getByRole('button', { name: 'Refresh' }))
    await waitFor(() => expect(access.querySelector('[data-capability="twin:history"]')).toHaveTextContent(next === 'denied' ? 'Denied' : 'Granted'))
  })

  test('the approval panel still decides when the builder\'s access cannot be read', async () => {
    const user = userEvent.setup()
    const spy = vi.spyOn(dataspace, 'getPeerCapabilities').mockRejectedValue(new DataError('dataspace', 'unavailable', 'The gateway is down.'))
    openNew({ scenario: 'request_beyond_tier', machine: 'press-brake-02', actions: [['escalate']] })
    const runId = window.location.pathname.split('/').pop()
    const p = await panel('Data request needs your approval')
    expect(await within(p).findByText(/could not be read from the gateway \(The gateway is down\.\)/)).toBeVisible()
    await user.click(within(p).getByRole('button', { name: 'Decline' }))
    await waitFor(() => expect(findRun(runId).status).toBe('awaiting_machine_builder'))
    spy.mockRestore()
  })

  test("a machine's asset name from the registry is shown next to its ID", async () => {
    const spy = vi.spyOn(dataspace, 'resolveMachines').mockImplementation(async (ids) => Object.fromEntries(ids.map((id) => [id, 'Asset seven'])))
    openRun('run-1002')
    await panel(/Insufficient confidence/)
    expect(await within(document.querySelector('.run-header')).findByTestId('machine-name')).toHaveTextContent('Asset seven')
    spy.mockRestore()
  })

  test('without the registry the run view shows the machine ID and works', async () => {
    const spy = vi.spyOn(dataspace, 'resolveMachines').mockRejectedValue(new DataError('dataspace', 'unavailable', 'No registry.'))
    openRun('run-1002')
    expect(await panel(/Insufficient confidence/)).toBeVisible()
    expect(within(document.querySelector('.run-header')).queryByTestId('machine-name')).toBeNull()
    expect(document.querySelector('.run-header')).toHaveTextContent(findRun('run-1002').machineId.split(':').pop())
    spy.mockRestore()
  })

  test('confirming with a note sends the note with the confirmation and completes the run', async () => {
    const { runs } = await import('../../src/data')
    const sent = vi.spyOn(runs, 'confirmResolution')
    const user = userEvent.setup()
    openRun('run-1004')
    const p = await panel(/Did this solve the problem/)
    await user.click(within(p).getByRole('button', { name: 'Yes — issue resolved' }))
    await user.type(within(p).getByLabelText('What did you do? (optional — stored with the incident)'), 'Replaced the electrode.')
    await user.click(within(p).getByRole('button', { name: 'Confirm & close incident' }))
    expect(sent).toHaveBeenCalledWith('run-1004', { confirmed: true, text: 'Replaced the electrode.' })
    expect(await panel('Completed')).toBeVisible()
    await waitFor(() => expect(findRun('run-1004').status).toBe('completed'))
    sent.mockRestore()
  })

  test('closing an incident without a resolution stops the run after confirmation', async () => {
    const user = userEvent.setup()
    openRun('run-1002')
    const p = await panel(/Insufficient confidence/)
    await user.click(within(p).getByRole('button', { name: 'Close' }))
    const dialog = await screen.findByRole('dialog', { name: 'Close this incident?' })
    expect(findRun('run-1002').status).toBe('awaiting_input')
    await user.click(within(dialog).getByRole('button', { name: 'Close incident' }))
    expect(await panel('Stopped')).toBeVisible()
    expect(findRun('run-1002').status).toBe('stopped')
  })

  test('a failing action keeps the panel and the input and shows the reason', async () => {
    const user = userEvent.setup()
    openRun('run-1002')
    const p = await panel(/Insufficient confidence/)
    await user.type(within(p).getByLabelText('Additional context'), 'Long parts only')
    writeControls({ failure: { runs: 'unavailable' } })
    await user.click(within(p).getByRole('button', { name: 'Provide more info' }))
    expect(await within(p).findByRole('alert')).toHaveTextContent('runs is unavailable')
    expect(within(p).getByLabelText('Additional context')).toHaveValue('Long parts only')
  })
})

describe('escalation pre-flight', () => {
  test('shows recipient, data and tier; escalates only after confirmation', async () => {
    const user = userEvent.setup()
    openRun('run-1002')
    await user.click(await screen.findByRole('button', { name: 'Contact machine builder' }))
    const dialog = await screen.findByRole('dialog', { name: 'Send a support request to the machine builder' })
    expect(await within(dialog).findByText('Formwerk Press Technology')).toBeVisible()
    expect(dialog).toHaveTextContent('minimal · machine entity only')
    expect(dialog).toHaveTextContent('Current sensor values')
    expect(findRun('run-1002').status).toBe('awaiting_input')
    await user.click(within(dialog).getByRole('button', { name: 'Send request' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(findRun('run-1002').status).toBe('awaiting_machine_builder')
  })

  test('when escalation is not possible the dialog explains why and offers no confirm', async () => {
    const user = userEvent.setup()
    openRun('run-1002', { connection: 'disconnected' })
    await user.click(await screen.findByRole('button', { name: 'Contact machine builder' }))
    const dialog = await screen.findByRole('dialog', { name: 'Send a support request to the machine builder' })
    expect(await within(dialog).findByText('A support request is not possible.')).toBeVisible()
    expect(dialog).toHaveTextContent('The dataspace is not connected')
    expect(within(dialog).queryByRole('button', { name: 'Send request' })).not.toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Close' })).toBeVisible()
  })

  const preflight = (related) => ({
    possible: true, reason: null, recipient: { id: 'peer-formwerk', name: 'Formwerk Press Technology' }, sharingTier: 'adjacent', withheld: [],
    data: [
      { label: 'Current sensor values', category: 'twin:direct' },
      { label: 'Related entities and their active alerts', category: 'twin:adjacents', ...related },
    ],
  })
  const relatedItem = async (related) => {
    const user = userEvent.setup()
    vi.spyOn(runs, 'escalationPreflight').mockResolvedValue(preflight(related))
    openRun('run-1002')
    await user.click(await screen.findByRole('button', { name: 'Contact machine builder' }))
    const dialog = await screen.findByRole('dialog', { name: 'Send a support request to the machine builder' })
    return (await within(dialog).findByText('Related entities and their active alerts')).closest('li')
  }

  test('the item of related entities lists the IDs of the linked entities', async () => {
    const linked = ['urn:ngsi-ld:Component:press-brake-02-pump', 'urn:ngsi-ld:Sensor:press-brake-02-oil']
    const item = await relatedItem({ entities: linked })
    expect(within(item).getAllByRole('listitem').map((li) => li.textContent)).toEqual(linked)
  })

  test('the item of related entities shows its label only when the preflight names no entities', async () => {
    const item = await relatedItem({})
    expect(item).toHaveTextContent(/^Related entities and their active alerts$/)
    expect(within(item).queryByRole('list')).not.toBeInTheDocument()
  })
})

describe('outcomes, stop, reopen and archive', () => {
  test('completed shows the final decision, that the incident was logged, and archive', async () => {
    openNew({ scenario: 'happy_path', actions: [confirm] })
    const p = await panel('Completed')
    expect(p).toHaveTextContent('Protective window contaminated by spatter')
    expect(p).toHaveTextContent(/The incident was logged as incident #\d+/)
    expect(within(p).getByRole('button', { name: 'Archive…' })).toBeVisible()
    expect(within(p).queryByRole('button', { name: 'Reopen…' })).not.toBeInTheDocument()
  })

  test('failed shows the error and archive; reopen only when a conversation exists', async () => {
    openNew({ scenario: 'failure' })
    const p = await panel('The run failed')
    expect(p).toHaveTextContent('The language model did not respond')
    expect(within(p).queryByRole('button', { name: 'Reopen…' })).not.toBeInTheDocument()

    const withConversation = { runId: 'r', status: 'failed', data: { error: 'Gateway timeout' }, escalation: { ref: 'ESC-1' }, reopenable: true }
    renderWithRouter(<OutcomePanel run={withConversation} />)
    expect(screen.getAllByRole('button', { name: 'Reopen…' })).toHaveLength(1)
  })

  test('a close that has not reached the machine builder says so and why', async () => {
    const data = { by: 'operator', reason: 'Done', closePending: true, closeProblem: 'only the machine builder can close it now' }
    renderWithRouter(<OutcomePanel run={{ runId: 'r', status: 'stopped', data, escalation: { ref: 'E' }, reopenable: true }} />)
    expect(await screen.findByText(/Not told yet that this is closed: only the machine builder can close it now/)).toBeVisible()
  })

  test('closed by the machine builder shows outcome and reason; not reopenable when final', async () => {
    openNew({ scenario: 'mb_closes', machine: 'extractor-01', actions: [['escalate'], ['refreshConversationStatus']] })
    const p = await panel('Closed by the machine builder')
    expect(p).toHaveTextContent('Resolved')
    expect(p).toHaveTextContent('Our technician replaced the worn part on site')
    expect(within(p).getByRole('button', { name: 'Reopen…' })).toBeVisible()

    renderWithRouter(<OutcomePanel run={{ runId: 'r', status: 'mb_closed', data: { outcome: 'escalated', reason: 'Handed to service' }, escalation: { ref: 'E' }, reopenable: false }} />)
    expect(screen.getByText('This run cannot be reopened.')).toBeVisible()
  })

  test.each([
    ['stopped', 'not_resolved', 'Failed: the machine builder cannot fix it'],
    ['mb_closed', 'not_resolved', 'Failed: the machine builder cannot fix it'],
    ['mb_closed', 'superseded', 'Superseded: replaced by another case'],
  ])('a %s run stored with %s shows its outcome as "%s"', (status, outcome, shown) => {
    const data = { by: 'operator', reason: 'Done', outcome }
    renderWithRouter(<OutcomePanel run={{ runId: 'r', status, data, escalation: { ref: 'E' }, reopenable: false }} />)
    expect(screen.getByText(shown)).toBeVisible()
    expect(screen.queryByText(outcome)).toBeNull()
  })

  test('stop after confirmation, reopen continues the conversation, archive moves it to the history', async () => {
    const user = userEvent.setup()
    openNew({ scenario: 'stop_and_reopen', machine: 'deburring-01', issue: 'Stop me', actions: [['escalate']] })
    await user.click(await screen.findByRole('button', { name: 'Stop run…' }))
    await user.click(within(screen.getByRole('dialog', { name: 'Stop this run?' })).getByRole('button', { name: 'Stop run' }))
    const stopped = await panel('Stopped')
    expect(stopped).toHaveTextContent('Stopped by the operator')

    await user.click(within(stopped).getByRole('button', { name: 'Reopen…' }))
    await user.click(within(screen.getByRole('dialog', { name: 'Reopen this run?' })).getByRole('button', { name: 'Reopen' }))
    expect(await panel('Waiting for SurfaceTec Finishing')).toBeVisible()
    expect(await screen.findByText('Conversation reopened by the operator.')).toBeVisible()

    await user.click(screen.getByRole('button', { name: 'Stop run…' }))
    await user.click(within(screen.getByRole('dialog', { name: 'Stop this run?' })).getByRole('button', { name: 'Stop run' }))
    await user.click(within(await panel('Stopped')).getByRole('button', { name: 'Archive…' }))
    await user.click(within(screen.getByRole('dialog', { name: 'Archive this run?' })).getByRole('button', { name: 'Archive' }))
    await waitFor(() => expect(window.location.pathname).toBe('/incidents'))
    const list = await screen.findByRole('region', { name: 'Open runs' })
    await waitFor(() => expect(within(list).queryByText('Stop me')).not.toBeInTheDocument())
    await user.click(screen.getByRole('link', { name: 'Incident history' }))
    expect(await screen.findByRole('link', { name: /Stop me/ })).toBeVisible()
  })
})

describe('delivery of an escalation', () => {
  test('is read from the data source, as the stream does not carry it, and shows a failure', async () => {
    const { runs } = await import('../../src/data')
    const { WaitingPanel } = await import('../../src/features/incidents/panels')
    const { render, screen: view } = await import('@testing-library/react')
    const spy = vi.spyOn(runs, 'getOutboxStatus').mockResolvedValue([
      { messageId: 'm1', status: 'delivered', kind: 'files' },
      { messageId: 'm2', status: 'failed', kind: 'request', error: 'The receiver is away' },
    ])
    render(<WaitingPanel run={{ runId: 'r', escalationRef: 'ESC-1', data: { builder: 'B' }, outbox: [] }} />)
    expect(await view.findByText('Machine data')).toBeVisible()
    expect(view.getByText('The receiver is away')).toBeVisible()
    expect(spy).toHaveBeenCalledWith('r')
    spy.mockRestore()
  })
})

describe('a missing role is not a missing session', () => {
  test('a reader who confirms a resolution is told in the run that only Factory-Admin may, and stays signed in', async () => {
    const { runs } = await import('../../src/data')
    const message = 'Only an operator with Factory-Admin on client scorpio can do this.'
    const refused = vi.spyOn(runs, 'confirmResolution').mockRejectedValue(new DataError('runs', 'unauthorized', message))
    const user = userEvent.setup()
    renderAppWith(() => { signInMock(); return 'run-1004' }, { controls: { ...controls, authEnabled: true } })
    const p = await panel(/Did this solve the problem/)
    await user.click(await within(p).findByRole('button', { name: 'Yes — issue resolved' }))
    await user.click(await within(p).findByRole('button', { name: 'Confirm & close incident' }))
    expect(await within(p).findByRole('alert')).toHaveTextContent(message)
    expect(refused).toHaveBeenCalled()
    expect(screen.queryByRole('button', { name: 'Sign in' })).not.toBeInTheDocument()
    expect(window.location.pathname).toBe(paths.run('run-1004'))
    refused.mockRestore()
  })
})
