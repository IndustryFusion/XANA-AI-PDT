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

// A support request over the dataspace, end to end: the UI on the backend data source, the backend's real gateway
// client, and a stub of the gateway that keeps the protocol's conversation rules (backend/sample_data/dataspace_stub.py).
// The test answers as the machine builder through the stub. Runs when XANA_E2E_DATASPACE_URL names the stub, and the
// backend uses it (backend/compose.yaml, profiles ifric and dataspace).

import { test, expect } from '@playwright/test'
import { expectStatus, presetControls, sendAct, thread } from '../helpers'

const STUB = process.env.XANA_E2E_DATASPACE_URL
const MACHINE = 'laser-cutter-01'

test.skip(!STUB, 'needs the dataspace stub (XANA_E2E_DATASPACE_URL)')

const sent = async () => (await (await fetch(`${STUB}/_stub/sent`)).json()).filter((m) => m.applied)
async function deliver(body) {
  const answer = await fetch(`${STUB}/_stub/deliver`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  expect(answer.status, await answer.clone().text()).toBe(201)
  return answer.json()
}

test.beforeEach(async ({ page }) => {
  await presetControls(page, { authEnabled: false })
})

test('a support request goes out as inform and request; the machine builder answers, escalates and closes by the protocol', async ({ page }) => {
  await page.goto('/dataspace')
  await expect(page.locator('.app-header').getByText('Dataspace connected')).toBeVisible({ timeout: 30_000 })
  const before = (await sent()).length

  const issue = `Burr on 3 mm steel (${Date.now().toString(36)})`
  await page.goto('/incidents?new=1')
  await page.getByLabel('Machine ID').fill(MACHINE)
  await page.getByLabel('Issue').fill(issue)
  await page.getByRole('button', { name: 'Start analysis' }).click()
  await expectStatus(page, 'awaiting_input')

  // The support request: a normal conversation, opened with the data (inform) and the request.
  await page.getByRole('button', { name: 'Contact machine builder' }).click()
  const dialog = page.getByRole('dialog', { name: 'Send a support request to the machine builder' })
  await dialog.getByRole('button', { name: 'Send request' }).click()
  await expectStatus(page, 'awaiting_machine_builder')
  await expect.poll(async () => (await sent()).slice(before).map((m) => m.performative)).toEqual(['inform', 'request'])
  const request = (await sent()).at(-1)
  expect(request.receiver_participant).toBe('urn:ifric:sample-machine-builder')
  await expect(page.getByText(/^open$/i).first()).toBeVisible()

  // The machine builder answers the request.
  await deliver({ performative: 'inform', in_reply_to: request.message_id, text: 'We received your support request and look into it.' })
  await expect(thread(page)).toContainText('We received your support request and look into it.', { timeout: 30_000 })

  // It escalates: only it may de-escalate or close now; the operator can still inform.
  const escalated = await deliver({ performative: 'escalate', text: 'Our service engineer will call you today.' })
  await expect(page.getByText('Direct contact requested by the machine builder')).toBeVisible({ timeout: 30_000 })
  const acts = page.getByRole('form', { name: 'Send to the machine builder' }).getByLabel('Act')
  await expect(acts.locator('option', { hasText: 'Close with outcome' })).toHaveCount(0)
  await sendAct(page, 'Inform', { text: 'Thank you, we are available until 18:00.' })
  await expect.poll(async () => (await sent()).at(-1).payload?.text).toBe('Thank you, we are available until 18:00.')
  expect((await sent()).at(-1).performative).toBe('inform')

  // It closes the conversation as resolved: the run shows it.
  await deliver({ performative: 'close', outcome: 'resolved', text: 'Fixed on site.' })
  await expectStatus(page, 'mb_closed')
  await expect(page.getByRole('region', { name: /Closed by the machine builder/ })).toContainText('Resolved')

  // The history stays readable after the close, from every tab.
  await page.getByRole('tab', { name: 'AI Diagnostics' }).click()
  await page.getByRole('group', { name: /^Messages with/ }).getByRole('button', { name: 'History' }).click()
  const history = page.getByRole('dialog').getByRole('region', { name: 'All messages' })
  for (const text of [issue, 'We received your support request and look into it.', 'Our service engineer will call you today.', 'Thank you, we are available until 18:00.', 'Fixed on site.']) {
    await expect(history).toContainText(text)
  }
  // with the gateway's own IDs, on both sides of the conversation
  await expect(page.getByRole('dialog')).toContainText(request.conversation_id)
  await expect(history).toContainText(request.message_id)
  await expect(history).toContainText(escalated.message_id)
})
