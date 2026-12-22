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
import { paths } from '../../src/app/router'
import { mailbox, MailboxBar } from '../../src/features/incidents/Mailbox'
import { MessageThread } from '../../src/features/incidents/Conversation'
import { findRun, renderApp, renderWithRouter } from '../helpers'

const openRun = (runId) => renderApp({ path: paths.run(runId), controls: { authEnabled: false, speed: 50 } })
const bar = () => screen.findByRole('group', { name: 'Messages with CoolFlow Process Cooling' })
const dialog = () => screen.findByRole('dialog', { name: 'Messages with CoolFlow Process Cooling' })

test('messages are sorted by direction; the support request is the first sent; the agent chat is neither', () => {
  const step = (node, output) => ({ node, output, at: '2026-12-20T10:00:00Z' })
  const { inbox, outbox, all } = mailbox([
    step('observe', {}), step('escalate', { escalationRef: 'ESC-1' }), step('message', { messageId: 'a', sender: 'machine_builder', act: 'inform' }),
    step('message', { messageId: 'q', sender: 'operator', act: 'question', internal: true }), step('message', { messageId: 'b', sender: 'operator', act: 'request' }),
  ])
  expect(inbox.map((e) => e.output.messageId)).toEqual(['a'])
  expect(outbox.map((e) => e.node)).toEqual(['escalate', 'message'])
  expect(all).toHaveLength(3)
  expect(mailbox([]).all).toEqual([])
})

test('the whole conversation is readable from the diagnostics tab and after the run was stopped', async () => {
  const user = userEvent.setup()
  openRun('run-1003')
  await user.click(await screen.findByRole('tab', { name: 'AI Diagnostics' }))
  await user.click(within(await bar()).getByRole('button', { name: /^Outbox/ }))
  const sent = within(await dialog()).getByRole('region', { name: 'Sent messages' })
  expect(within(sent).getByText('Support request')).toBeVisible()
  // the dataspace's IDs, to compare with the machine builder's side
  expect(within(await dialog()).getByText('conv-ESC-2047')).toBeVisible()
  expect(within(sent).getByText('msg-ESC-2047-request')).toBeVisible()
  expect(within(sent).getByText('msg-ESC-2047-files')).toBeVisible()
  await user.click(within(await dialog()).getByRole('button', { name: 'Copy Conversation ID conv-ESC-2047' }))
  expect(await navigator.clipboard.readText()).toBe('conv-ESC-2047')
  await user.click(within(await dialog()).getByRole('tab', { name: /^Inbox/ }))
  const received = within(await dialog()).getByRole('region', { name: 'Received messages' })
  expect(within(received).getAllByText('CoolFlow Process Cooling').length).toBeGreaterThan(0)
  expect(within(received).queryByText('You')).not.toBeInTheDocument()
  const ids = findRun('run-1003').steps.filter((s) => s.node === 'message' && s.output.sender === 'machine_builder').map((s) => s.output.messageId)
  for (const id of ids) expect(within(received).getByText(id)).toBeVisible()
  await user.click(screen.getByRole('button', { name: 'Close dialog' }))

  await user.click(screen.getByRole('button', { name: 'Stop run…' }))
  await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Stop run' }))
  await screen.findByRole('region', { name: 'Stopped' })
  await user.click(within(await bar()).getByRole('button', { name: 'History' }))
  const all = within(await dialog()).getByRole('region', { name: 'All messages' })
  expect(within(all).getByText('Support request')).toBeVisible()
  expect(within(all).getAllByText('CoolFlow Process Cooling').length).toBeGreaterThan(0)
})

test('a request sent before its ID was kept shows the one of the delivery list; a recorded close has no ID', () => {
  const entries = [
    { node: 'escalate', at: '2026-12-20T10:00:00Z', output: { escalationRef: 'ESC-1', recipient: 'B', tier: 'T' } },
    { node: 'message', at: '2026-12-20T11:00:00Z', output: { messageId: 'recorded-9', sender: 'operator', act: 'close', text: 'x', internal: true, recordedByOperator: true } },
  ]
  renderWithRouter(<MessageThread entries={entries} showIds requestId="m-2" />)
  expect(screen.getByText('m-2')).toBeVisible()
  expect(screen.queryByText('recorded-9')).not.toBeInTheDocument()
})

test('a new message is counted until it is read, and stays read after a reload', async () => {
  const user = userEvent.setup()
  const { unmount } = openRun('run-1003')
  await user.selectOptions(await screen.findByLabelText('Act'), 'request')
  await user.type(screen.getByLabelText('Message'), 'Is a spare part needed?')
  await user.click(screen.getByRole('button', { name: 'Send' }))
  await user.click(screen.getByRole('tab', { name: 'AI Diagnostics' }))
  const inbox = await within(await bar()).findByRole('button', { name: /1 new/ }, { timeout: 3000 })
  await user.click(inbox)
  const received = within(await dialog()).getByRole('region', { name: 'Received messages' })
  expect(within(received).getAllByText('New')).toHaveLength(1)
  await user.click(screen.getByRole('button', { name: 'Close dialog' }))
  await waitFor(() => expect(screen.queryByText('1 new')).not.toBeInTheDocument())
  expect(JSON.parse(localStorage.getItem('xana.seen-messages.ESC-2047')).length).toBeGreaterThan(1)
  unmount()
})

test('asking the incident agent for the sent messages opens the outbox', async () => {
  const user = userEvent.setup()
  openRun('run-1003')
  await user.type(await screen.findByRole('textbox', { name: 'Ask the incident agent' }), 'Show me what we sent')
  await user.click(screen.getByRole('button', { name: 'Ask' }))
  expect(await screen.findByRole('tab', { name: /^Outbox/ }, { timeout: 3000 })).toHaveAttribute('aria-selected', 'true')
})

test('an operator\'s message the machine builder replied to is marked as answered', () => {
  const step = (output, at) => ({ node: 'message', output, at })
  const steps = [
    { node: 'escalate', at: '2026-12-20T10:00:00Z', output: { escalationRef: 'ESC-1', recipient: 'Test Builder', tier: 'T', conversationId: 'conv-1' } },
    step({ messageId: 'm-3', sender: 'operator', act: 'request', text: 'Is a spare part needed?' }, '2026-12-20T10:05:00Z'),
    step({ messageId: 'm-4', sender: 'operator', act: 'inform', text: 'The machine is stopped.' }, '2026-12-20T10:06:00Z'),
    step({ messageId: 'in-1', sender: 'machine_builder', act: 'inform', text: 'Yes, a new nozzle.', inReplyTo: 'm-3' }, '2026-12-20T10:10:00Z'),
  ]
  renderWithRouter(<MailboxBar steps={steps} builder="Test Builder" open="outbox" onOpen={() => {}} />)
  const sent = within(screen.getByRole('dialog', { name: 'Messages with Test Builder' })).getByRole('region', { name: 'Sent messages' })
  const item = (text) => within(sent).getByText(text).closest('li')
  expect(within(item('Is a spare part needed?')).getByText('Answered')).toBeVisible()
  expect(within(item('The machine is stopped.')).queryByText('Answered')).not.toBeInTheDocument()
})

test('entity data goes with a message only when it is attached, and the history shows whose', async () => {
  const user = userEvent.setup()
  openRun('run-1003')
  const form = await screen.findByRole('form', { name: 'Send to the machine builder' })
  expect(form).toHaveTextContent('Sends this text only.')
  await user.type(within(form).getByLabelText('Message'), 'The linked entities.')
  await user.click(within(form).getByRole('button', { name: 'Attach entity data…' }))
  const boxes = within(await within(form).findByRole('group', { name: 'Entity data sent with it' })).getAllByRole('checkbox')
  await waitFor(() => expect(within(form).getAllByRole('checkbox').length).toBeGreaterThan(1))
  expect(boxes.every((box) => !box.checked)).toBe(true)
  // The demo's tier is minimal: the machine's own data may go, after the operator confirmed it.
  const machine = within(form).getAllByRole('checkbox')[0]
  const id = machine.closest('label').querySelector('.mono').textContent
  await user.click(machine)
  await user.click(within(form).getByRole('button', { name: 'Send with the data' }))
  await user.click(within(await screen.findByRole('dialog', { name: /^Send this data to/ })).getByRole('button', { name: 'Send' }))
  await waitFor(() => expect(form).toHaveTextContent('Sends this text only.'))
  await user.click(within(await bar()).getByRole('button', { name: /^Outbox/ }))
  const sent = within(await dialog()).getByRole('region', { name: 'Sent messages' })
  const data = within(sent).getByText('Data sent').closest('li')
  expect(data).toHaveTextContent(id)
  expect(within(sent).getByText('The linked entities.').closest('li')).toHaveTextContent('With the data of 1 entity')
})

test('data that was sent can be downloaded as it was sent', () => {
  const entry = { node: 'policy_check', at: '2026-12-20T10:00:00Z', output: { requestId: 'r', messageId: 'm-7', files: ['related-entities.json'], filesUrl: '/api/agent/message-files/r/m-7', sent: ['Related entities'], entities: ['urn:l'], decision: 'Approved by the operator and sent: the data of 1 related entity.' } }
  renderWithRouter(<MessageThread entries={[entry]} showIds />)
  expect(screen.getByRole('link', { name: 'Download what was sent' })).toHaveAttribute('href', expect.stringContaining('/message-files/r/m-7'))
  expect(screen.getByText('m-7')).toBeVisible()
})

test('data whose copy was too large to keep is listed with the reason and no download', () => {
  const copyNotKept = 'The copy of what was sent is larger than 50 MB and was not kept.'
  const entry = { node: 'policy_check', at: '2026-12-20T10:00:00Z', output: { messageId: 'm-8', files: ['related-entities.json'], copyNotKept, sent: ['Related entities'], entities: ['urn:l'], decision: 'Sent by the operator: the data of 1 entity.' } }
  renderWithRouter(<MessageThread entries={[entry]} showIds />)
  expect(screen.getByText(copyNotKept)).toBeVisible()
  expect(screen.getByText('related-entities.json')).toBeVisible()
  expect(screen.queryByRole('link', { name: 'Download what was sent' })).toBeNull()
})
