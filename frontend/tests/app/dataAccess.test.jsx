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
import { EntityRef } from '../../src/app/EntityRef'
import { paths } from '../../src/app/router'
import { SessionContext } from '../../src/app/session'
import { areas } from '../../src/data'
import { renderAppWith, renderWithRouter, signInMock } from '../helpers'

// An operator signed in without Factory-Admin or Factory-Reader may not read the factory's data: everything that
// leads into the Data Explorer is greyed out and says why, and nothing asks the context broker.
const REASON = "You may not read the factory's data: that needs Factory-Admin or Factory-Reader on client scorpio."
const openAs = (path, noReadRole = true) =>
  renderAppWith(signInMock, { path, controls: { authEnabled: true, noReadRole } })

function greyed(element) {
  expect(element).toHaveAttribute('aria-disabled', 'true')
  expect(element).toHaveAttribute('title', REASON)
  expect(element.closest('a')).toBeNull()
}

describe('without the right to read the data', () => {
  test('the Data explorer in the navigation is greyed out with the reason', async () => {
    openAs(paths.dashboard())
    const nav = await screen.findByRole('navigation', { name: 'Main' })
    expect(within(nav).queryByRole('link', { name: 'Data explorer' })).toBeNull()
    greyed(within(nav).getByText('Data explorer'))
    expect(within(nav).getByRole('link', { name: 'Alerts' })).toBeVisible()
  })

  test('the Data Explorer page says why and reads nothing from the context broker', async () => {
    const reads = Object.keys(areas.entities).map((name) => vi.spyOn(areas.entities, name))
    openAs(`${paths.explorer()}?type=Machine`)
    expect(await screen.findByText(REASON)).toBeVisible()
    for (const read of reads) expect(read).not.toHaveBeenCalled()
  })

  test('the data overview on the dashboard says why instead of failing', async () => {
    const stats = vi.spyOn(areas.entities, 'getStats')
    openAs(paths.dashboard())
    const title = await screen.findByText('Data overview')
    greyed(title)
    expect(within(title.closest('.tile')).getByText(REASON)).toBeVisible()
    expect(stats).not.toHaveBeenCalled()
  })

  test('with a read role it all stays as it is', async () => {
    openAs(paths.dashboard(), false)
    const nav = await screen.findByRole('navigation', { name: 'Main' })
    expect(within(nav).getByRole('link', { name: 'Data explorer' })).toBeVisible()
  })
})

describe('entity references without the right to read the data', () => {
  const id = 'urn:ngsi-ld:Machine:press-brake-02'
  const noRead = { authEnabled: true, session: { valid: true, mayReadData: false, readRole: 'Factory-Admin or Factory-Reader on client scorpio' } }
  const withoutRead = (ui) => renderWithRouter(<SessionContext.Provider value={noRead}>{ui}</SessionContext.Provider>)

  test('the name and Open in data explorer are greyed out; the other actions stay', async () => {
    const user = userEvent.setup()
    withoutRead(<EntityRef id={id} />)
    greyed(screen.getByText('press-brake-02'))
    await user.click(screen.getByRole('button', { name: 'Actions for press-brake-02' }))
    expect(screen.queryByRole('link', { name: 'Open in data explorer' })).toBeNull()
    greyed(screen.getByText('Open in data explorer'))
    expect(screen.getByRole('link', { name: 'Start new incident' })).toHaveAttribute('href', paths.newIncident(id))
  })

  test('in the context menu, Open in data explorer is greyed out and does nothing', async () => {
    const user = userEvent.setup()
    withoutRead(<EntityRef id={id} menu="context" />)
    const name = screen.getByText('press-brake-02')
    greyed(name)
    await user.pointer({ keys: '[MouseRight]', target: name })
    const item = within(screen.getByRole('menu')).getByRole('menuitem', { name: 'Open in data explorer' })
    expect(item).toHaveAttribute('aria-disabled', 'true')
    expect(item).toHaveAttribute('title', REASON)
    const before = window.location.pathname
    await user.click(item)
    expect(window.location.pathname).toBe(before)
    expect(within(screen.getByRole('menu')).getByRole('menuitem', { name: 'Start new incident' })).not.toHaveAttribute('aria-disabled')
  })

  test('without a session (sign-in off) nothing is greyed out', () => {
    renderWithRouter(<EntityRef id={id} />)
    expect(screen.getByRole('link', { name: 'press-brake-02' })).toHaveAttribute('href', paths.entity(id))
  })
})
