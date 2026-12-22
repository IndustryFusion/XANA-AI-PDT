/*
 * Copyright (c) 2026 IndustryFusion Foundation
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *   http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */
import { fireEvent, screen, within } from '@testing-library/react'
import { paths } from '../../src/app/router'
import { renderAppWith, signInMock } from '../helpers'

// The platform's health is its availability; what the signed-in operator may do is shown apart and never makes it
// degraded.
const openAs = (path, controls) => renderAppWith(signInMock, { path, controls: { authEnabled: true, ...controls } })
const accessRow = (id) => document.querySelector(`[data-access="${id}"]`)
const checkRow = (id) => document.querySelector(`.health-table tr[data-check="${id}"]`)

/** Opens a pane of the System screen by its tab. */
async function showPane(name) {
  fireEvent.click(await screen.findByRole('tab', { name }))
}

async function accessSection() {
  await showPane('Access')
  const section = await screen.findByRole('region', { name: 'Your access' })
  await within(section).findByRole('table')
  return section
}

describe('access of the signed-in operator', () => {
  test('without a read role: the broker is healthy, access says the role is missing, the platform is not degraded', async () => {
    openAs(paths.system(), { noReadRole: true })
    const health = await screen.findByRole('region', { name: 'Dependency health' })
    expect(await within(health).findByText('Overall health: OK')).toBeVisible()
    expect(within(document.querySelector('tr[data-check="context-broker"]')).getByText('OK')).toBeVisible()
    await accessSection()
    const read = accessRow('broker_read')
    expect(within(read).getByText('No access (role missing)')).toHaveAttribute('data-status', 'no_role')
    expect(within(read).getByText(/Factory-Admin or Factory-Reader on client scorpio/)).toBeVisible()
    expect(within(accessRow('broker_write')).getByText('No access (role missing)')).toBeVisible()
  })

  test('a reader may read and not change', async () => {
    openAs(paths.system(), { noWriteRole: true })
    await accessSection()
    expect(within(accessRow('broker_read')).getByText('Allowed')).toBeVisible()
    expect(within(accessRow('broker_write')).getByText('No access (role missing)')).toBeVisible()
  })

  test('machine events are not the operator\'s access, as they run on the service identity: health only', async () => {
    openAs(paths.system(), { noWriteRole: true })
    const section = await accessSection()
    expect(accessRow('broker_read')).toBeInTheDocument()
    expect(accessRow('machine_events')).toBeNull()
    expect(within(section).queryByText(/Machine events/)).not.toBeInTheDocument()
    await showPane('Health')
    const health = await screen.findByRole('region', { name: 'Dependency health' })
    expect(await within(health).findByText('Machine events')).toBeVisible()
    expect(within(checkRow('machine_events')).getByText('OK')).toBeVisible()
  })

  test('a role the broker refuses is an access problem, a warning on the access line only', async () => {
    openAs(paths.system(), { accessRefused: true })
    const health = await screen.findByRole('region', { name: 'Dependency health' })
    expect(await within(health).findByText('Overall health: OK')).toBeVisible()
    await accessSection()
    const problem = within(accessRow('broker_read')).getByText('Access problem')
    expect(problem.closest('.badge')).toHaveClass('badge--warning')
  })

  test('a broker outage is degraded for everyone, also without a role', async () => {
    openAs(paths.system(), { noReadRole: true, failure: { entities: 'unavailable' } })
    const health = await screen.findByRole('region', { name: 'Dependency health' })
    expect(await within(health).findByText('Overall health: Degraded')).toBeVisible()
    expect(within(document.querySelector('tr[data-check="context-broker"]')).getByText('Error')).toBeVisible()
  })

  test('the dashboard tile shows the access lines next to the health', async () => {
    openAs(paths.dashboard(), { noReadRole: true })
    const tile = (await screen.findByText('System health')).closest('.tile')
    expect(await within(tile).findByText('Overall: ok')).toBeVisible()
    expect(await within(tile).findByText('No read access (role missing)')).toBeVisible()
  })
})
