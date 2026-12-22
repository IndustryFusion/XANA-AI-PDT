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
import userEvent from '@testing-library/user-event'
import { writeControls } from '../../src/data/sources/mock/controls'
import { paths } from '../../src/app/router'
import { MessageThread } from '../../src/features/incidents/Conversation'
import { latestSuggestions } from '../../src/features/incidents/runModel'
import { runs } from '../../src/data'
import { DataError } from '../../src/data/errors'
import { store } from '../../src/data/sources/mock'
import { addRun, findRun, renderApp, renderAppWith, renderWithRouter, resetMock } from '../helpers'

const controls = { authEnabled: false, speed: 50 }
const openRun = (runId) => renderApp({ path: paths.run(runId), controls })
const openNew = (options) => renderAppWith(() => addRun(options), { controls })
const thread = () => screen.findByRole('region', { name: 'Message thread' })
const actOptions = () => within(screen.getByLabelText('Act')).getAllByRole('option').map((o) => o.textContent)
const escalate = ['escalate']
const act = (a, extra = {}) => ['sendConversationAct', { act: a, ...extra }]

describe('conversation view after escalation', () => {
  test('escalating switches to the conversation; diagnostics stay available', async () => {
    const user = userEvent.setup()
    openRun('run-1002')
    expect(await screen.findByRole('region', { name: 'Agent steps' })).toBeVisible()
    expect(screen.queryByRole('tab')).not.toBeInTheDocument()
    await user.click(await screen.findByRole('button', { name: 'Contact machine builder' }))
    const dialog = await screen.findByRole('dialog')
    await user.click(await within(dialog).findByRole('button', { name: 'Send request' }))
    expect(await screen.findByRole('tab', { name: 'Incident Agent' })).toHaveAttribute('aria-selected', 'true')
    await user.click(screen.getByRole('tab', { name: 'AI Diagnostics' }))
    expect(screen.getByRole('region', { name: 'Agent steps' })).toBeVisible()
  })

  test('machine-builder messages arriving while diagnostics are shown are counted as unread', async () => {
    const user = userEvent.setup()
    openRun('run-1003')
    await user.selectOptions(await screen.findByLabelText('Act'), 'request')
    await user.type(screen.getByLabelText('Message'), 'Is a spare part needed?')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    await user.click(screen.getByRole('tab', { name: 'AI Diagnostics' }))
    expect(await screen.findByRole('tab', { name: 'Incident Agent 1 unread' })).toBeVisible()
    await user.click(screen.getByRole('tab', { name: /Incident Agent/ }))
    expect(screen.getByRole('tab', { name: 'Incident Agent' })).toHaveAttribute('aria-selected', 'true')
  })
})

describe('message thread', () => {
  test('messages show sender, time and act; outgoing messages show their delivery status', async () => {
    const user = userEvent.setup()
    openRun('run-1003')
    const list = await thread()
    const request = within(list).getByText('Support request').closest('li')
    expect(request).toHaveTextContent('You')
    expect(request).toHaveTextContent('Coolant temperature above set point')
    expect(request).toHaveTextContent('Current sensor values')
    expect(request.compareDocumentPosition(within(list).getByText('Policy check')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    const first = within(list).getAllByText('Inform')[0].closest('li')
    expect(first).toHaveTextContent('CoolFlow Process Cooling')
    expect(first).toHaveTextContent('Inform')
    expect(first.querySelector('time')).toHaveAttribute('datetime')
    expect(within(list).getByText('Policy check')).toBeVisible()

    await user.type(screen.getByLabelText('Message'), 'Machine runs at reduced load.')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    const mine = (await within(list).findByText('Machine runs at reduced load.')).closest('li')
    expect(within(mine).getByText('You')).toBeVisible()
    await within(mine).findByText('Delivered', {}, { timeout: 3000 })
  })

  test('a message that cannot be delivered is marked as failed', async () => {
    const user = userEvent.setup()
    openRun('run-1003')
    await user.type(await screen.findByLabelText('Message'), 'Are you there?')
    writeControls({ connection: 'disconnected' })
    await user.click(screen.getByRole('button', { name: 'Send' }))
    const mine = (await within(await thread()).findByText('Are you there?')).closest('li')
    await within(mine).findByText('Delivery failed', {}, { timeout: 3000 })
  })

  test('a conversation nobody answered yet shows the support request and the data that went with it', () => {
    const escalation = { ref: 'ESC-1', recipient: { name: 'Formwerk Press Technology' }, tier: 'Tier 1 · machine data', data: [{ label: 'Machine attributes' }, { label: 'Current sensor values' }] }
    const entry = { node: 'escalate', at: '2026-12-20T10:00:00Z', output: { escalationRef: 'ESC-1', recipient: 'Formwerk Press Technology', tier: 'Tier 1 · machine data', sent: ['Machine attributes'] } }
    renderWithRouter(<MessageThread entries={[entry]} escalation={escalation} issue="Pressure drops" />)
    expect(screen.queryByText('No messages exchanged yet.')).not.toBeInTheDocument()
    expect(screen.getByText('Pressure drops')).toBeVisible()
    expect(screen.getByText('ESC-1')).toBeVisible()
    expect(screen.getByText('Current sensor values')).toBeVisible()
  })
})

describe('structured acts', () => {
  test('an open conversation offers inform, request, direct contact and close; withdrawing only with an open request of yours; grant and deny only with a pending request', async () => {
    const user = userEvent.setup()
    openRun('run-1003')
    await screen.findByLabelText('Act')
    expect(actOptions()).toEqual(['Inform', 'Request', 'Request direct contact', 'Close with outcome'])
    await user.selectOptions(screen.getByLabelText('Act'), 'request')
    await user.type(screen.getByLabelText('Message'), 'Is a spare part needed?')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(actOptions()).toContain('Withdraw a request'))
    await waitFor(() => expect(actOptions()).toContain('Grant request'), { timeout: 3000 })
    expect(actOptions()).toContain('Deny request')
    await user.selectOptions(screen.getByLabelText('Act'), 'grant')
    expect(screen.getByText(/In reply to: “Yes, a spare part is likely needed/)).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(actOptions()).not.toContain('Grant request'))
  })

  test('closing with an outcome shows the conversation closed and stops the run', async () => {
    const user = userEvent.setup()
    openRun('run-1003')
    await user.selectOptions(await screen.findByLabelText('Act'), 'close')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    expect(screen.getByRole('alert')).toHaveTextContent('Choose an outcome')
    expect(within(screen.getByLabelText('Outcome')).getAllByRole('option').map((o) => o.textContent))
      .toEqual(['Choose…', 'Resolved: the issue is fixed', 'Withdrawn: we give up or no longer need help', 'Rejected: the proposed solution is not accepted',
        'Failed: the machine builder cannot fix it', 'Timed out: no answer in time', 'Escalated: continued elsewhere'])
    await user.selectOptions(screen.getByLabelText('Outcome'), 'resolved')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByRole('region', { name: 'Stopped' })).toHaveTextContent('Resolved')
    expect(within(await thread()).getByText('Outcome: Resolved')).toBeVisible()
    expect(screen.getAllByText('Closed').length).toBeGreaterThan(0)
    expect(findRun('run-1003').status).toBe('stopped')
  })

  test.each([['rejected', 'Rejected'], ['timed_out', 'Timed out']])('closing as %s is sent with that outcome', async (outcome, label) => {
    const user = userEvent.setup()
    openRun('run-1003')
    await user.selectOptions(await screen.findByLabelText('Act'), 'close')
    await user.selectOptions(screen.getByLabelText('Outcome'), outcome)
    await user.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByRole('region', { name: 'Stopped' })).toHaveTextContent(label)
    expect(findRun('run-1003').data.outcome).toBe(outcome)
  })

  test('closing as escalated from an open conversation sends the escalation first, then the close', async () => {
    const user = userEvent.setup()
    openRun('run-1003')
    await user.selectOptions(await screen.findByLabelText('Act'), 'close')
    await user.selectOptions(screen.getByLabelText('Outcome'), 'escalated')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByRole('region', { name: 'Stopped' })).toBeVisible()
    const acts = findRun('run-1003').steps.filter((s) => s.node === 'message' && s.output.sender === 'operator').map((s) => s.output.act)
    expect(acts.slice(-2)).toEqual(['escalate', 'close'])
    expect(screen.getByText('This run cannot be reopened.')).toBeVisible()
  })

  test('a refused escalation leaves the form with the reason, and nothing closes', async () => {
    const user = userEvent.setup()
    openRun('run-1003')
    const refused = new DataError('runs', 'conflict', 'The machine builder did not get the escalation (refused). Nothing else was sent.')
    const spy = vi.spyOn(runs, 'sendConversationAct').mockRejectedValueOnce(refused)
    await user.selectOptions(await screen.findByLabelText('Act'), 'close')
    await user.selectOptions(screen.getByLabelText('Outcome'), 'escalated')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('did not get the escalation')
    expect(screen.getByLabelText('Outcome')).toHaveValue('escalated')
    expect(findRun('run-1003').status).not.toBe('stopped')
    spy.mockRestore()
  })

  test('direct contact requested by the machine builder: no close or end of direct contact', async () => {
    openNew({ scenario: 'direct_contact', machine: 'press-brake-01', actions: [escalate, act('request', { text: 'What do you recommend?' })] })
    expect(await screen.findByText('Direct contact requested by the machine builder')).toBeVisible()
    expect(actOptions()).toEqual(['Inform', 'Request', 'Withdraw a request'])
  })

  test('closing as escalated after the operator asked for direct contact: stopped and not reopenable', async () => {
    const user = userEvent.setup()
    openNew({ scenario: 'direct_contact', machine: 'press-brake-01', actions: [escalate, act('escalate')] })
    expect(await screen.findByText('Direct contact requested by you')).toBeVisible()
    expect(actOptions()).toContain('End direct contact')
    await user.selectOptions(screen.getByLabelText('Act'), 'close')
    await user.selectOptions(screen.getByLabelText('Outcome'), 'escalated')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    const stopped = await screen.findByRole('region', { name: 'Stopped' })
    expect(stopped).toHaveTextContent('Escalated')
    expect(within(stopped).getByText('This run cannot be reopened.')).toBeVisible()
    expect(within(stopped).queryByRole('button', { name: 'Reopen…' })).not.toBeInTheDocument()
  })
})

describe('suggested actions and questions to the agent', () => {
  test('using a suggestion prepares the act with its text for review', async () => {
    const user = userEvent.setup()
    openRun('run-1003')
    const suggestions = await screen.findByRole('region', { name: 'Suggested by the incident agent' })
    const outboxBefore = findRun('run-1003').outbox.length
    await user.click(within(suggestions).getByRole('button', { name: /^Use suggestion\s*: Request$/ }))
    expect(screen.getByLabelText('Act')).toHaveValue('request')
    expect(screen.getByLabelText('Message')).toHaveValue('Could you tell us whether a spare part is needed so we can order it in time?')
    expect(screen.getByLabelText('Message')).toHaveFocus()
    expect(findRun('run-1003').outbox).toHaveLength(outboxBefore)
  })

  test('questions and answers appear as agent messages and nothing goes to the machine builder', async () => {
    const user = userEvent.setup()
    openRun('run-1003')
    const outboxBefore = findRun('run-1003').outbox.length
    await user.type(await screen.findByRole('textbox', { name: 'Ask the incident agent' }), 'What did they ask for?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    const list = await thread()
    const question = (await within(list).findByText('What did they ask for?')).closest('li')
    expect(question).toHaveTextContent('Question to the agent')
    const answer = (await within(list).findByText(/Support request ESC-2047 went to CoolFlow Process Cooling/)).closest('li')
    expect(within(answer).getByText('Incident agent')).toBeVisible()
    expect(answer).toHaveTextContent('not sent to the machine builder')
    expect(findRun('run-1003').outbox).toHaveLength(outboxBefore)
  })
})

describe('conversation status check', () => {
  test('checking finds the machine builder closed the conversation', async () => {
    const user = userEvent.setup()
    openNew({ scenario: 'mb_closes', machine: 'extractor-01', actions: [escalate] })
    await user.click(await screen.findByRole('button', { name: 'Check status' }))
    const closed = await screen.findByRole('region', { name: 'Closed by the machine builder' })
    expect(closed).toHaveTextContent('Resolved')
    expect(closed).toHaveTextContent('Our technician replaced the worn part on site')
  })

  test('checking an open conversation says it is not closed', async () => {
    const user = userEvent.setup()
    openRun('run-1003')
    await user.click(await screen.findByRole('button', { name: 'Check status' }))
    expect(await screen.findByText('The machine builder has not closed the conversation.')).toBeVisible()
  })

  test('recording a close moves the run to closed and notes it in the thread', async () => {
    const user = userEvent.setup()
    openRun('run-1003')
    await user.click(await screen.findByRole('button', { name: 'Record close…' }))
    const dialog = screen.getByRole('dialog', { name: 'Record a close by the machine builder' })
    await user.click(within(dialog).getByRole('button', { name: 'Record close' }))
    expect(within(dialog).getByRole('alert')).toHaveTextContent('Enter the reason')
    await user.selectOptions(within(dialog).getByLabelText('Outcome'), 'failed')
    await user.type(within(dialog).getByLabelText('Reason given by the machine builder'), 'Agreed by phone to replace the chiller.')
    await user.click(within(dialog).getByRole('button', { name: 'Record close' }))
    const closed = await screen.findByRole('region', { name: 'Closed by the machine builder (recorded by you)' })
    expect(closed).toHaveTextContent('Failed')
    const note = (await within(await thread()).findByText(/Close recorded by the operator: Agreed by phone/)).closest('li')
    expect(note).toHaveTextContent('Recorded by the operator')
  })
})

describe('outcomes of a recorded close and earlier outcomes', () => {
  test('recording the machine builder\'s close offers the operator\'s outcomes and superseded', async () => {
    const user = userEvent.setup()
    openRun('run-1003')
    await user.click(await screen.findByRole('button', { name: 'Record close…' }))
    const dialog = screen.getByRole('dialog', { name: 'Record a close by the machine builder' })
    const options = within(within(dialog).getByLabelText('Outcome')).getAllByRole('option')
    expect(options.map((o) => o.value)).toEqual(['resolved', 'withdrawn', 'rejected', 'failed', 'timed_out', 'escalated', 'superseded'])
    expect(options.map((o) => o.textContent.split(':')[0])).toEqual(['Resolved', 'Withdrawn', 'Rejected', 'Failed', 'Timed out', 'Escalated', 'Superseded'])
  })

  test('a close stored as not_resolved, as earlier versions did, shows its outcome as Failed', () => {
    const entries = [
      { node: 'escalate', at: '2026-12-20T10:00:00Z', output: { escalationRef: 'ESC-1', recipient: 'Test Builder', tier: 'Tier 1 · machine data' } },
      { node: 'message', at: '2026-12-20T11:00:00Z', output: { messageId: 'm-3', sender: 'operator', act: 'close', text: 'They cannot fix it.', outcome: 'not_resolved', convState: 'closed' } },
    ]
    renderWithRouter(<MessageThread entries={entries} />)
    expect(screen.getByText('Outcome: Failed')).toBeVisible()
    expect(screen.queryByText(/not_resolved/)).not.toBeInTheDocument()
  })
})

describe('suggestions follow the conversation', () => {
  const step = (node, output) => ({ node, output, at: '2026-12-20T10:00:00Z' })
  const suggest = step('suggest', { suggestions: [{ act: 'request', text: 'When can you assess it?' }] })

  test('the latest suggestions show until the machine builder writes again', () => {
    expect(latestSuggestions([step('message', { sender: 'machine_builder', act: 'inform' }), suggest]).map((s) => s.text)).toEqual(['When can you assess it?'])
    expect(latestSuggestions([suggest, step('message', { sender: 'operator', act: 'inform' })])).toHaveLength(1)
    expect(latestSuggestions([suggest, step('message', { sender: 'machine_builder', act: 'escalate' })])).toEqual([])
    expect(latestSuggestions([])).toEqual([])
  })
})

describe('entity data goes only as the operator confirms it', () => {
  const BUILDER = 'CoolFlow Process Cooling'
  const MACHINE = 'urn:ngsi-ld:Machine:chiller-01'
  const preview = {
    receiver: { id: 'peer-coolflow', name: BUILDER }, capability: 'twin:direct', label: "The machine's entity data and active alerts",
    tier: 'minimal', entities: [MACHINE], files: ['entities.json'], access: 'on-request', approvalNeeded: true, digest: 'd-1',
  }
  const needsConfirmation = () => new DataError('runs', 'conflict', `Confirm which data goes to ${BUILDER} first. Nothing was sent.`, { confirmationNeeded: true, preview })

  async function sendWithData(user) {
    openRun('run-1003')
    const form = await screen.findByRole('form', { name: 'Send to the machine builder' })
    await user.type(within(form).getByLabelText('Message'), 'The machine data.')
    await user.click(within(form).getByRole('button', { name: 'Attach entity data…' }))
    await user.click(await within(form).findByRole('checkbox', { name: new RegExp(MACHINE) }))
    await user.click(within(form).getByRole('button', { name: 'Send with the data' }))
    return form
  }

  test('the dialog lists the machine builder, the entities, the files and the tier, with the carry-over off', async () => {
    const user = userEvent.setup()
    const spy = vi.spyOn(runs, 'sendConversationAct').mockRejectedValueOnce(needsConfirmation())
    await sendWithData(user)
    const dialog = await screen.findByRole('dialog', { name: `Send this data to ${BUILDER}?` })
    for (const text of [BUILDER, MACHINE, 'entities.json', 'minimal', 'twin:direct']) expect(dialog).toHaveTextContent(text)
    const carry = within(dialog).getByRole('checkbox', { name: `Also allow ${BUILDER} this data for later requests` })
    expect(carry).not.toBeChecked()
    expect(dialog).toHaveTextContent('approves it for this send only and takes the approval back right after it')
    expect(dialog).toHaveTextContent(`later support requests to ${BUILDER} include this kind of data`)
    expect(spy).toHaveBeenCalledTimes(1)
    expect(spy.mock.calls[0][1].confirmation).toBeUndefined()
  })

  test('Send in the dialog passes the confirmation, with the carry-over as chosen', async () => {
    const user = userEvent.setup()
    const spy = vi.spyOn(runs, 'sendConversationAct')
      .mockRejectedValueOnce(needsConfirmation())
      .mockResolvedValueOnce({ status: 'awaiting_machine_builder', convState: 'open' })
    const form = await sendWithData(user)
    const dialog = await screen.findByRole('dialog', { name: `Send this data to ${BUILDER}?` })
    await user.click(within(dialog).getByRole('checkbox', { name: /Also allow/ }))
    await user.click(within(dialog).getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(spy).toHaveBeenCalledTimes(2)
    expect(spy.mock.calls[1][1]).toMatchObject({ act: 'inform', text: 'The machine data.', entities: [MACHINE], confirmation: { digest: 'd-1', carryOver: true } })
    expect(form).toHaveTextContent('Sends this text only.')
  })

  test('Cancel sends nothing and keeps the message', async () => {
    const user = userEvent.setup()
    const spy = vi.spyOn(runs, 'sendConversationAct').mockRejectedValueOnce(needsConfirmation())
    const form = await sendWithData(user)
    const dialog = await screen.findByRole('dialog', { name: `Send this data to ${BUILDER}?` })
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(spy).toHaveBeenCalledTimes(1)
    expect(within(form).getByLabelText('Message')).toHaveValue('The machine data.')
    expect(within(form).getByRole('button', { name: 'Send with the data' })).toBeVisible()
  })

  test.each([
    ['tier', "The data-sharing tier minimal doesn't include Related entities and their active alerts (twin:adjacents), so this data can't go to CoolFlow Process Cooling. Nothing was sent."],
    ['denied', "CoolFlow Process Cooling is denied access to The machine's entity data and active alerts (twin:direct) on the dataspace, so this data isn't sent. Nothing was sent."],
  ])('a refusal (%s) shows its reason and opens no dialog', async (refused, message) => {
    const user = userEvent.setup()
    vi.spyOn(runs, 'sendConversationAct').mockRejectedValueOnce(new DataError('runs', 'conflict', message, { refused }))
    await sendWithData(user)
    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  test('the demo refuses related entities under its minimal tier and sends the machine\'s own data once confirmed', async () => {
    const user = userEvent.setup()
    openRun('run-1003')
    const form = await screen.findByRole('form', { name: 'Send to the machine builder' })
    await user.type(within(form).getByLabelText('Message'), 'The linked data.')
    await user.click(within(form).getByRole('button', { name: 'Attach entity data…' }))
    await waitFor(() => expect(within(form).getAllByRole('checkbox').length).toBeGreaterThan(1))
    await user.click(within(form).getAllByRole('checkbox')[1])
    await user.click(within(form).getByRole('button', { name: 'Send with the data' }))
    expect(await within(form).findByRole('alert')).toHaveTextContent("The data-sharing tier minimal doesn't include")
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    await user.click(within(form).getAllByRole('checkbox')[1])
    await user.click(within(form).getByRole('checkbox', { name: new RegExp(MACHINE) }))
    await user.click(within(form).getByRole('button', { name: 'Send with the data' }))
    const dialog = await screen.findByRole('dialog', { name: `Send this data to ${BUILDER}?` })
    expect(dialog).toHaveTextContent('has access to this kind of data already')
    await user.click(within(dialog).getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(form).toHaveTextContent('Sends this text only.'))
    const data = findRun('run-1003').steps.filter((s) => s.node === 'policy_check').at(-1).output
    expect(data).toMatchObject({ entities: [MACHINE], approval: 'unchanged' })
  })

  test.each([
    ['answered as not known', () => vi.spyOn(runs, 'getRelatedEntities').mockResolvedValue({ entities: null })],
    ['failing', () => vi.spyOn(runs, 'getRelatedEntities').mockRejectedValue(new DataError('runs', 'unavailable', 'The broker is down.'))],
  ])('linked entities that cannot be listed (%s) are said, and this machine is still offered', async (_, arrange) => {
    const user = userEvent.setup()
    arrange()
    openRun('run-1003')
    const form = await screen.findByRole('form', { name: 'Send to the machine builder' })
    await user.type(within(form).getByLabelText('Message'), 'The machine data.')
    await user.click(within(form).getByRole('button', { name: 'Attach entity data…' }))
    expect(await within(form).findByText('The linked entities could not be listed.')).toBeVisible()
    const boxes = within(form).getAllByRole('checkbox')
    expect(boxes).toHaveLength(1)
    expect(within(form).getByRole('checkbox', { name: new RegExp(`${MACHINE}.*\\(this machine\\)`) })).not.toBeChecked()
  })
})

describe('what a suggestion carries', () => {
  const controls = { authEnabled: false, speed: 50 }
  /** Opens run-1003 with the incident agent's latest suggestions replaced by `suggestions`. */
  function openWithSuggestions(suggestions) {
    renderAppWith(() => {
      store.update((s) => {
        const run = s.runs.find((r) => r.runId === 'run-1003')
        run.steps.push({ node: 'suggest', input: null, output: { suggestions }, at: new Date().toISOString() })
        return s
      })
      return 'run-1003'
    }, { controls })
  }

  test('a suggestion with data names the entities, and using it chooses them in the composer', async () => {
    const user = userEvent.setup()
    resetMock({ controls })
    const { entities: [linked] } = await runs.getRelatedEntities('run-1003')
    openWithSuggestions([{ act: 'inform', text: 'The linked data.', entities: [linked] }])
    const suggestions = await screen.findByRole('region', { name: 'Suggested by the incident agent' })
    expect(suggestions).toHaveTextContent(`With the data of ${linked}`)
    await user.click(within(suggestions).getByRole('button', { name: /^Use suggestion\s*: Inform$/ }))
    const form = screen.getByRole('form', { name: 'Send to the machine builder' })
    expect(within(form).getByLabelText('Message')).toHaveValue('The linked data.')
    const list = within(form).getByRole('group', { name: 'Entity data sent with it' })
    expect(await within(list).findByRole('checkbox', { name: new RegExp(linked) })).toBeChecked()
    expect(within(list).getByRole('checkbox', { name: /\(this machine\)/ })).not.toBeChecked()
    expect(within(form).getByRole('button', { name: 'Send with the data' })).toBeVisible()
  })

  test('a suggestion without data says that it is the text only', async () => {
    openWithSuggestions([{ act: 'inform', text: 'The machine runs again.' }])
    const suggestions = await screen.findByRole('region', { name: 'Suggested by the incident agent' })
    expect(within(suggestions).getByText('The machine runs again.').closest('li')).toHaveTextContent('Text only, no entity data')
  })
})
