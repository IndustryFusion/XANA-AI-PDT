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

import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { FLINK_PANES, paneOf } from '../../src/features/flink/Flink'
import { renderApp, renderAppWith, signInMock } from '../helpers'

const open = (path = '/flink', controls = {}) => renderApp({ path, controls: { authEnabled: false, streaming: {}, ...controls } })
const openAs = (path, kms = {}) => renderAppWith(signInMock, { path, controls: { authEnabled: true, streaming: {}, kms } })
const tab = (name) => screen.findByRole('tab', { name })
const selected = () => screen.getAllByRole('tab').find((t) => t.getAttribute('aria-selected') === 'true').textContent

// What each pane shows, by its sections.
const REGIONS = {
  health: ['Cluster', 'Kafka'],
  deployment: ['Jobs', 'KMS packages'],
  logs: ['Job exceptions and restarts', 'History of KMS actions'],
}

describe('Flink panes', () => {
  test('three panes in a tab list, Health first', async () => {
    open()
    const list = await screen.findByRole('tablist', { name: 'Flink panes' })
    expect(within(list).getAllByRole('tab').map((t) => t.textContent)).toEqual(['Health', 'Deployment', 'Logs'])
    expect(selected()).toBe('Health')
    expect(FLINK_PANES.map((p) => p.id)).toEqual(Object.keys(REGIONS))
  })

  test.each(Object.entries(REGIONS))('#%s opens its pane, and only its sections', async (id, regions) => {
    open(`/flink#${id}`)
    for (const name of regions) expect(await screen.findByRole('region', { name })).toBeVisible()
    const others = Object.entries(REGIONS).filter(([other]) => other !== id).flatMap(([, names]) => names)
    for (const name of others) expect(screen.queryByRole('region', { name })).not.toBeInTheDocument()
    expect(screen.getByRole('tabpanel')).toHaveAttribute('aria-labelledby', (await tab(FLINK_PANES.find((p) => p.id === id).label)).id)
  })

  test('choosing a pane puts its name in the address; back and forward follow it', async () => {
    const user = userEvent.setup()
    open()
    await user.click(await tab('Deployment'))
    expect(window.location.pathname + window.location.hash).toBe('/flink#deployment')
    expect(await screen.findByRole('region', { name: 'Jobs' })).toBeVisible()
    await user.click(await tab('Logs'))
    expect(window.location.hash).toBe('#logs')
    const back = async (go) => act(async () => {
      go()
      await new Promise((resolve) => window.addEventListener('popstate', resolve, { once: true }))
    })
    await back(() => window.history.back())
    expect(window.location.hash).toBe('#deployment')
    expect(selected()).toBe('Deployment')
    await back(() => window.history.forward())
    expect(selected()).toBe('Logs')
    expect(await screen.findByRole('region', { name: 'History of KMS actions' })).toBeVisible()
  })

  test('arrow keys, Home and End move between the panes and update the address', async () => {
    const user = userEvent.setup()
    open('/flink#health')
    ;(await tab('Health')).focus()
    await user.keyboard('{ArrowRight}')
    expect(selected()).toBe('Deployment')
    expect(document.activeElement).toBe(await tab('Deployment'))
    expect(window.location.hash).toBe('#deployment')
    await user.keyboard('{End}')
    expect(window.location.hash).toBe('#logs')
    await user.keyboard('{ArrowRight}')
    expect(selected()).toBe('Health')
    await user.keyboard('{ArrowLeft}')
    expect(selected()).toBe('Logs')
    await user.keyboard('{Home}')
    expect(selected()).toBe('Health')
    expect(window.location.hash).toBe('#health')
  })

  test('an unknown pane name, or none, shows Health', async () => {
    expect(paneOf('#nope')).toBe('health')
    expect(paneOf('')).toBe('health')
    expect(paneOf('#Logs')).toBe('logs')
    open('/flink#nope')
    expect(await screen.findByRole('region', { name: 'Cluster' })).toBeVisible()
    expect(selected()).toBe('Health')
  })
})

describe('Flink panes keep the role rules', () => {
  test('kms-admin: Deployment offers deploying and undeploying', async () => {
    openAs('/flink#deployment')
    const kms = await screen.findByRole('region', { name: 'KMS packages' })
    expect(await within(kms).findByRole('button', { name: 'Deploy example 1.0.0 to Validation (Flink)…' })).toBeVisible()
    expect(await within(await screen.findByRole('region', { name: 'Jobs' })).findByRole('button', { name: 'Undeploy iff/shacl-validation…' })).toBeVisible()
  })

  test('a role that may not act sees Deployment read-only, and the Logs pane in full', async () => {
    openAs('/flink#deployment', { notAdmin: true, noImportRole: true })
    const kms = await screen.findByRole('region', { name: 'KMS packages' })
    expect(await within(kms).findByTestId('kms-no-role')).toBeVisible()
    const jobs = await screen.findByRole('region', { name: 'Jobs' })
    await within(jobs).findByText('iff/shacl-validation')
    expect(within(kms).queryByRole('button', { name: /Deploy|Remove|Prepare/ })).toBeNull()
    expect(within(kms).queryByLabelText(/Upload/)).toBeNull()
    expect(within(jobs).queryByRole('button', { name: /Undeploy/ })).toBeNull()
    await userEvent.click(await tab('Logs'))
    const history = await screen.findByRole('region', { name: 'History of KMS actions' })
    expect((await within(history).findAllByTestId('kms-history-entry')).length).toBeGreaterThan(0)
    expect(within(screen.getByRole('tabpanel')).queryAllByRole('button')).toHaveLength(0)
  })
})
