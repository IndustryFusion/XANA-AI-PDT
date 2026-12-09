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
import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'
import { paths } from '../../src/app/router'
import { entities } from '../../src/data'
import { renderAppWith, signInMock } from '../helpers'

// An operator who may read but not change the factory's data (Factory-Reader) sees every change control greyed out,
// with the reason as its tooltip, and nothing changes in the context broker.
const REASON = "You may not change the factory's data: that needs Factory-Admin on client scorpio."
const MACHINE = 'urn:ngsi-ld:Machine:press-brake-01'
const node = () => document.querySelector(`[data-entity="${MACHINE}"]`)
const attribute = (name) => node().querySelector(`[data-attribute="${name}"]`)
const openAs = (noWriteRole) =>
  renderAppWith(signInMock, { path: paths.entity(MACHINE), controls: { authEnabled: true, noWriteRole } })

function greyed(button) {
  expect(button).toHaveAttribute('aria-disabled', 'true')
  expect(button).toHaveAttribute('title', REASON)
}

const CHANGES = ['updateAttributes', 'appendAttributes', 'deleteAttribute', 'deleteEntity', 'deleteByTypes', 'importEntities']

describe('without the right to change the data', () => {
  test('import, delete by type and the entity and attribute changes are greyed out with the reason', async () => {
    const user = userEvent.setup()
    const changes = CHANGES.map((name) => vi.spyOn(entities, name))
    openAs(true)
    const del = await screen.findByRole('button', { name: 'Delete entity Press brake 01' })
    const controls = [
      screen.getByRole('button', { name: 'Import…' }),
      screen.getByRole('button', { name: 'Delete by type…' }),
      del,
      within(node()).getByRole('button', { name: 'Add attribute to Press brake 01' }),
      within(attribute('status')).getByRole('button', { name: 'Edit status' }),
      within(attribute('status')).getByRole('button', { name: 'Add sub-attribute to status' }),
      within(attribute('status')).getByRole('button', { name: 'Delete status' }),
    ]
    for (const control of controls) {
      greyed(control)
      await user.click(control)
    }
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.queryByRole('combobox', { name: 'New value of status' })).toBeNull()
    // Selecting the value doesn't start editing it either.
    expect(attribute('status').querySelector('.attr-line__value-btn')).toBeNull()
    for (const change of changes) expect(change).not.toHaveBeenCalled()
  })

  test('the raw JSON can be read but not applied', async () => {
    const user = userEvent.setup()
    openAs(true)
    await user.click(await screen.findByRole('button', { name: 'Raw JSON of Press brake 01' }))
    expect(within(node()).getByRole('textbox')).toHaveAttribute('readonly')
  })

  test('with the write role nothing is greyed out', async () => {
    openAs(false)
    const del = await screen.findByRole('button', { name: 'Delete entity Press brake 01' })
    expect(del).not.toHaveAttribute('aria-disabled')
    expect(screen.getByRole('button', { name: 'Import…' })).not.toHaveAttribute('aria-disabled')
  })
})
