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

import { flushSync } from 'react-dom'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { paths } from '../../src/app/router'
import { store } from '../../src/data/sources/mock'
import { writeControls } from '../../src/data/sources/mock/controls'
import { LIVE_UPDATE_MS } from '../../src/data/sources/mock/entitiesArea'
import { MAX_DEPTH } from '../../src/features/explorer/AttributeLine'
import { hasHistory, sameValue, statusOf, timeSeriesAhead } from '../../src/features/explorer/attributes'
import ValueEditor from '../../src/features/explorer/ValueEditor'
import DeleteByTypeDialog from '../../src/features/explorer/DeleteByTypeDialog'
import { keepScroll, keptScroll } from '../../src/features/explorer/store'
import { HIGHLIGHT_MS } from '../../src/features/explorer/EntityNode'
import { renderApp, renderAppWith } from '../helpers'
import { entities } from '../../src/data'
import { abbreviate } from '../../src/features/explorer/Iri'

const controls = { authEnabled: false }
const FACTORY = 'urn:ngsi-ld:Factory:plant-north'
const LINE_A = 'urn:ngsi-ld:ProductionLine:line-a'
const MACHINE = 'urn:ngsi-ld:Machine:press-brake-01'
const CHILLER = 'urn:ngsi-ld:Machine:chiller-01'
const SENSOR = 'urn:ngsi-ld:Sensor:chiller-01-flow'

const open = (path, extra = {}) => renderApp({ path, controls: { ...controls, ...extra } })
const openEntity = (id, search = '') => open(`${paths.entity(id)}${search}`)
const listRegion = () => screen.findByRole('region', { name: 'Entities' })
/** Headers of the top-level entity nodes in the result list. */
const nodeHeadings = async () => within(await listRegion()).queryAllByRole('heading', { level: 3 })
const node = (id) => document.querySelector(`[data-entity="${id}"]`)
const attribute = (name, scope = document) => scope.querySelector(`[data-attribute="${name}"]`)
const lineOf = (name, scope) => attribute(name, scope).querySelector('.attr-line')
const entityStored = (id) => store.get().entities.find((e) => e.id === id)
const expandedNode = (name) => screen.findByRole('button', { name, expanded: true })
const addEntities = (...list) => store.update((s) => { s.entities.push(...list); return s })
/** The values a list input offers (its datalist). */
const offered = (input) => [...document.getElementById(input.getAttribute('list')).querySelectorAll('option')].map((o) => o.value)
const typeOffers = (name) => waitFor(() => expect(offered(screen.getByLabelText('Entity type'))).toContain(name))
const moreFilters = async (user) => user.click(await screen.findByRole('button', { name: 'More filters' }))
/** Opens the context menu of an element, as a right-click does. */
const contextMenu = (element) => { fireEvent.contextMenu(element, { clientX: 10, clientY: 10 }); return screen.getByRole('menu') }

const XSD = 'http://www.w3.org/2001/XMLSchema#'

describe('query entities', () => {
  test('by type: entities as nodes with ID, type and name, and the URL reflects the query', async () => {
    const user = userEvent.setup()
    open(paths.explorer())
    expect(await within(await listRegion()).findByText('No query yet.')).toBeVisible()
    await typeOffers('Machine')
    await user.type(screen.getByLabelText('Entity type'), 'Machine')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    await waitFor(async () => expect(await nodeHeadings()).toHaveLength(8))
    expect(window.location.search).toBe('?type=Machine')
    const first = (await nodeHeadings())[0].closest('article')
    expect(first).toHaveTextContent('Laser cutter 01')
    expect(first).toHaveTextContent('Machine')
    expect(first).toHaveTextContent('urn:ngsi-ld:Machine:laser-cutter-01')
    expect(first).toHaveTextContent('7 attributes')
    expect(within(first).getByRole('button', { name: 'Laser cutter 01' })).toHaveAttribute('aria-expanded', 'false')
    expect(screen.getByText('8 entities')).toBeVisible()
  })

  test('attribute conditions combined with OR: only matching entities and the expression is shown', async () => {
    const user = userEvent.setup()
    open(`${paths.explorer()}?type=Machine`)
    await waitFor(async () => expect(await nodeHeadings()).toHaveLength(8))
    await moreFilters(user)
    await user.click(screen.getByRole('button', { name: 'Add condition' }))
    await user.click(screen.getByRole('button', { name: 'Add condition' }))
    await waitFor(() => expect(within(screen.getByLabelText('Attribute of condition 1')).getAllByRole('option').length).toBeGreaterThan(5))
    await user.selectOptions(screen.getByLabelText('Attribute of condition 1'), 'machineType')
    await user.type(screen.getByLabelText('Value of condition 1'), 'Chiller')
    await user.selectOptions(screen.getByLabelText('Attribute of condition 2'), 'operatingMode')
    await user.type(screen.getByLabelText('Value of condition 2'), 'setup')
    await user.click(screen.getByLabelText('Any condition (OR)'))
    expect(screen.getByLabelText('Query expression')).toHaveTextContent('machineType=="Chiller"|operatingMode=="setup"')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    await waitFor(async () => expect((await nodeHeadings()).map((h) => h.textContent)).toEqual([
      expect.stringContaining('Powder coating booth 01'), expect.stringContaining('Process chiller 01'),
    ]))
    expect(new URLSearchParams(window.location.search).get('q')).toBe('machineType=="Chiller"|operatingMode=="setup"')
    expect(screen.getByLabelText('Query expression')).toHaveTextContent('machineType=="Chiller"|operatingMode=="setup"')
    expect(screen.getByLabelText('Value of condition 2')).toHaveValue('setup')
  })

  test('no results', async () => {
    open(`${paths.explorer()}?type=Machine&q=${encodeURIComponent('status=="exploded"')}`)
    expect(await within(await listRegion()).findByText('No entities matched the query.')).toBeVisible()
  })

  test('an invalid query shows the reason next to the query bar and keeps the previous results', async () => {
    const user = userEvent.setup()
    open(`${paths.explorer()}?type=Sensor`)
    await waitFor(async () => expect(await nodeHeadings()).toHaveLength(13))
    await moreFilters(user)
    await user.type(screen.getByLabelText('ID pattern'), '[[unclosed')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    const form = screen.getByRole('button', { name: 'Search' }).closest('form')
    expect(await within(form).findByRole('alert')).toHaveTextContent('The query was rejected: The ID pattern "[unclosed" is not a valid regular expression.')
    expect(await nodeHeadings()).toHaveLength(13)
  })
})

describe('entity nodes', () => {
  test('expanding a node sets the URL and keeps the query; several nodes stay open; collapsing clears the URL', async () => {
    const user = userEvent.setup()
    open(`${paths.explorer()}?type=Machine`)
    await waitFor(async () => expect(await nodeHeadings()).toHaveLength(8))
    await user.click(screen.getByRole('button', { name: 'Press brake 01' }))
    expect(screen.getByRole('button', { name: 'Press brake 01' })).toHaveAttribute('aria-expanded', 'true')
    expect(decodeURIComponent(window.location.pathname)).toBe(`/explorer/${MACHINE}`)
    expect(window.location.search).toBe('?type=Machine')
    await waitFor(() => expect(attribute('status', node(MACHINE))).not.toBeNull())

    await user.click(screen.getByRole('button', { name: 'Process chiller 01' }))
    expect(decodeURIComponent(window.location.pathname)).toBe(`/explorer/${CHILLER}`)
    expect(screen.getByRole('button', { name: 'Press brake 01' })).toHaveAttribute('aria-expanded', 'true')
    await waitFor(() => expect(attribute('status', node(CHILLER))).not.toBeNull())

    await user.click(screen.getByRole('button', { name: 'Process chiller 01' }))
    expect(screen.getByRole('button', { name: 'Process chiller 01' })).toHaveAttribute('aria-expanded', 'false')
    expect(attribute('status', node(CHILLER))).toBeNull()
    expect(window.location.pathname).toBe('/explorer')
    expect(window.location.search).toBe('?type=Machine')
  })

  test('opening an entity URL expands that node and scrolls it into view', async () => {
    // The opened node's top is moved just below the page's top (the sticky header is not rendered here).
    const scrollBy = vi.spyOn(window, 'scrollBy').mockImplementation(() => {})
    const rect = vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function rect() {
      return { top: this.dataset?.entity === MACHINE ? 400 : 0, bottom: 0 }
    })
    try {
      openEntity(MACHINE, '?type=Machine')
      expect(await expandedNode('Press brake 01')).toBeVisible()
      await waitFor(() => expect(scrollBy).toHaveBeenCalledWith({ top: 400 - 12 }))
      expect(screen.getByRole('button', { name: 'Laser cutter 01' })).toHaveAttribute('aria-expanded', 'false')
    } finally {
      scrollBy.mockRestore()
      rect.mockRestore()
    }
  })

  test('an entity that is not among the results is shown as a single node above the list', async () => {
    openEntity(FACTORY, '?type=Machine')
    const list = await listRegion()
    expect(await within(list).findByText('Opened entity, not among the query results:')).toBeVisible()
    expect(await expandedNode('Plant North')).toBeVisible()
    await waitFor(async () => expect(await nodeHeadings()).toHaveLength(9))
    expect((await nodeHeadings())[0]).toHaveTextContent('Plant North')
  })

  test('the header offers the entity menu with copy and the node actions', async () => {
    const user = userEvent.setup()
    openEntity(MACHINE)
    await expandedNode('Press brake 01')
    const menu = contextMenu(node(MACHINE).querySelector('.entity-node__header'))
    expect(within(menu).getAllByRole('menuitem').map((i) => i.textContent)).toEqual([
      'Copy identifier', 'Open in data explorer', 'Start new incident', 'Show active incidents', 'Show incident history',
    ])
    await user.click(within(menu).getByRole('menuitem', { name: 'Copy identifier' }))
    expect(await navigator.clipboard.readText()).toBe(MACHINE)
    expect(within(node(MACHINE)).getByRole('button', { name: 'Add attribute to Press brake 01' })).toBeVisible()
    expect(within(node(MACHINE)).getByRole('button', { name: 'Delete entity Press brake 01' })).toBeVisible()
  })
})

describe('entity view', () => {
  test('typed attributes: each line shows its kind and a fitting presentation', async () => {
    openEntity(FACTORY)
    await expandedNode('Plant North')
    await waitFor(() => expect(attribute('location')).not.toBeNull())
    expect(within(lineOf('location')).getByText('Geo')).toHaveClass('kind-tag')
    expect(attribute('location')).toHaveTextContent('Point · 48.7758° N, 9.1829° E')
    expect(within(attribute('description')).getByText('Language')).toBeVisible()
    expect(within(attribute('description')).getByText('"Blechbearbeitung und Oberflächenveredelung"')).toHaveAttribute('lang', 'de')
    expect(within(attribute('address')).getByText('Property')).toBeVisible()
    expect(attribute('address')).toHaveTextContent('{ addressLocality: "Rivertown", addressCountry: "DE" }')
    expect(within(attribute('address')).getByText('"Rivertown"')).toHaveClass('tok--string')
  })

  test.each([
    ['urn:ngsi-ld:Machine:laser-cutter-01', [['operatingMode', 'Vocabulary', 'automatic'], ['configuration', 'JSON', 'maxPowerKw: 6'], ['partOf', 'Relationship', LINE_A]]],
    [LINE_A, [['shifts', 'List', '[ "early", "late", "night" ]']]],
    [SENSOR, [['installedOn', 'IRI', 'urn:ngsi-ld:Component:chiller-01-coolant-pump'], ['measures', 'Relationship', CHILLER]]],
  ])('%s: kinds and values', async (id, expected) => {
    openEntity(id)
    await waitFor(() => expect(node(id).querySelector('.entity-doc')).not.toBeNull())
    for (const [name, kind, text] of expected) {
      expect(within(lineOf(name)).getByText(kind)).toHaveClass('kind-tag')
      expect(attribute(name)).toHaveTextContent(text)
    }
  })

  test('the lines follow the entity\'s own attribute order, and values are syntax-coloured', async () => {
    openEntity(MACHINE)
    await waitFor(() => expect(node(MACHINE).querySelector('.entity-doc')).not.toBeNull())
    const shown = [...node(MACHINE).querySelectorAll('.entity-doc > li')].map((li) => li.dataset.attribute)
    expect(shown).toEqual(Object.keys(entityStored(MACHINE)).filter((k) => !['id', 'type'].includes(k)))
    expect(within(attribute('configuration')).getByText('2200')).toHaveClass('tok--number')
    expect(within(attribute('name')).getByText('"Press brake 01"')).toHaveClass('tok--string')
  })

  test('unit, observation time and dataset on the line; sub-attributes collapse behind a toggle with the count', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    await expandedNode('Process chiller 01 flow')
    await waitFor(() => expect(attribute('value')).not.toBeNull())
    const value = attribute('value')
    expect(value).toHaveTextContent(/\d+(\.\d)? l\/min/)
    expect(value).toHaveTextContent('Observed')
    // The dataset follows the name in brackets.
    expect(within(value).getByTestId('dataset')).toHaveTextContent('[live]')
    const toggle = within(value).getByRole('button', { name: '2 sub-attributes of value' })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(attribute('value.accuracy')).toBeNull()
    await user.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    const subs = within(value).getByRole('list', { name: 'Sub-attributes of value' })
    expect(within(subs).getByText('accuracy')).toBeVisible()
    expect(within(subs).getByText('calibratedAt')).toBeVisible()
    expect(within(lineOf('value.accuracy')).getByText('Property')).toHaveClass('kind-tag')
  })

  test('multi-attributes show one line per instance, named with its dataset, and each instance is edited in its dataset', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    store.update((s) => {
      s.entities.find((e) => e.id === SENSOR).temperature = [
        { type: 'Property', value: 21.5, unitCode: 'CEL', datasetId: 'urn:ngsi-ld:Dataset:inlet' },
        { type: 'Property', value: 24, unitCode: 'CEL', datasetId: 'urn:ngsi-ld:Dataset:outlet' },
      ]
      return s
    })
    await waitFor(() => expect(attribute('temperature')).not.toBeNull())
    const lines = attribute('temperature').querySelectorAll('.attr-line:not(.attr-line--note)')
    expect(lines).toHaveLength(2)
    expect(lines[0]).toHaveTextContent(/temperature\[inlet\] = .*21\.5 CEL/)
    expect(lines[1]).toHaveTextContent(/temperature\[outlet\] = .*24 CEL/)
    // Editing the second instance changes it alone, and adds no instance.
    await user.click(within(lines[1]).getByRole('button', { name: 'Edit temperature[outlet]' }))
    const input = screen.getByRole('combobox', { name: 'New value of temperature[outlet]' })
    await user.clear(input)
    await user.type(input, '25{Enter}')
    await waitFor(() => expect(entityStored(SENSOR).temperature.map((i) => [i.datasetId, i.value])).toEqual([
      ['urn:ngsi-ld:Dataset:inlet', 21.5], ['urn:ngsi-ld:Dataset:outlet', 25],
    ]))
    // Each instance is deleted alone; the other one stays.
    expect(within(attribute('temperature')).getAllByRole('button', { name: /^Delete the instance temperature/ })).toHaveLength(2)
    await user.click(within(attribute('temperature')).getByRole('button', { name: 'Delete the instance temperature[inlet]' }))
    const dialog = screen.getByRole('dialog', { name: 'Delete the instance temperature[inlet]?' })
    expect(dialog).toHaveTextContent('the attribute’s other instances remain')
    await user.click(within(dialog).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(entityStored(SENSOR).temperature).toMatchObject({ datasetId: 'urn:ngsi-ld:Dataset:outlet', value: 25 }))
  })

  test('each instance of a multi-relationship is unfolded on its own, with its own target', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    store.update((s) => {
      s.entities.find((e) => e.id === SENSOR).measures = [
        { type: 'Relationship', object: CHILLER, datasetId: 'urn:ngsi-ld:Dataset:chiller' },
        { type: 'Relationship', object: LINE_A, datasetId: 'urn:ngsi-ld:Dataset:line' },
      ]
      return s
    })
    await waitFor(() => expect(attribute('measures').querySelectorAll('.attr-line:not(.attr-line--note)')).toHaveLength(2))
    const nestedIds = () => [...attribute('measures').querySelectorAll('.attr-line__nested [data-entity]')]
      .filter((el) => !el.parentElement.closest('.attr-line__nested [data-entity]'))
      .map((el) => el.getAttribute('data-entity'))
    const expandChiller = within(attribute('measures')).getByRole('button', { name: `Expand ${CHILLER} in place` })
    const expandLine = within(attribute('measures')).getByRole('button', { name: `Expand ${LINE_A} in place` })

    await user.click(expandChiller)
    await waitFor(() => expect(nestedIds()).toEqual([CHILLER]))
    expect(expandChiller).toHaveAttribute('aria-expanded', 'true')
    expect(expandLine).toHaveAttribute('aria-expanded', 'false')

    await user.click(expandLine)
    await waitFor(() => expect(nestedIds()).toEqual([CHILLER, LINE_A]))

    await user.click(expandChiller)
    await waitFor(() => expect(nestedIds()).toEqual([LINE_A]))
    expect(expandLine).toHaveAttribute('aria-expanded', 'true')
  })

  test('a target moved out of the tree from one instance is in one place for every instance', async () => {
    const user = userEvent.setup()
    const scrollBy = vi.spyOn(window, 'scrollBy').mockImplementation(() => {})
    try {
      openEntity(SENSOR)
      store.update((s) => {
        s.entities.find((e) => e.id === SENSOR).measures = [
          { type: 'Relationship', object: CHILLER, datasetId: 'urn:ngsi-ld:Dataset:a' },
          { type: 'Relationship', object: CHILLER, datasetId: 'urn:ngsi-ld:Dataset:b' },
        ]
        return s
      })
      await waitFor(() => expect(attribute('measures').querySelectorAll('.attr-line:not(.attr-line--note)')).toHaveLength(2))
      await user.click(within(attribute('measures')).getAllByRole('button', { name: `Expand ${CHILLER} in place` })[0])
      await user.click(await screen.findByRole('button', { name: 'Unnest Process chiller 01' }))
      await screen.findByRole('region', { name: 'Unnested entities' })
      expect(within(attribute('measures')).queryAllByRole('button', { name: `Expand ${CHILLER} in place` })).toHaveLength(0)
      const goTo = within(attribute('measures')).getAllByRole('button', { name: `Go to ${CHILLER}, moved out of the tree` })
      expect(goTo).toHaveLength(2)
      expect(document.querySelectorAll(`.attr-line__nested [data-entity="${CHILLER}"]`)).toHaveLength(0)
      // Going to it puts its top below the sticky header (none here), not under it.
      scrollBy.mockClear()
      await user.click(goTo[1])
      expect(scrollBy).toHaveBeenCalledWith({ top: -12 })
    } finally {
      scrollBy.mockRestore()
    }
  })

  test('a link to the entity whose address the scroll position was kept at brings the entity into view', async () => {
    keepScroll(paths.entity(MACHINE), 800)
    const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
    const scrollBy = vi.spyOn(window, 'scrollBy').mockImplementation(() => {})
    try {
      openEntity(MACHINE)
      await expandedNode('Press brake 01')
      await waitFor(() => expect(scrollBy).toHaveBeenCalled())
      expect(scrollTo).not.toHaveBeenCalledWith(0, 800)
    } finally {
      scrollTo.mockRestore()
      scrollBy.mockRestore()
    }
  })

  test('the kept position is restored only at the address it was kept at', async () => {
    const scrollBy = vi.spyOn(window, 'scrollBy').mockImplementation(() => {})
    try {
      keepScroll(`${paths.explorer()}?type=Machine`, 900)
      const { unmount } = open(`${paths.explorer()}?type=Sensor`)
      await waitFor(async () => expect(await nodeHeadings()).toHaveLength(13))
      await new Promise((resolve) => setTimeout(resolve, 50))
      expect(scrollBy).not.toHaveBeenCalledWith({ top: 900 })
      unmount()
      keepScroll(`${paths.explorer()}?type=Sensor`, 700)
      open(`${paths.explorer()}?type=Sensor`)
      await waitFor(() => expect(scrollBy).toHaveBeenCalledWith({ top: 700 }))
    } finally {
      scrollBy.mockRestore()
    }
  })

  test('back inside the explorer to another entity neither brings it into view nor pulses', async () => {
    const scrollBy = vi.spyOn(window, 'scrollBy').mockImplementation(() => {})
    try {
      openEntity(MACHINE)
      await expandedNode('Press brake 01')
      await waitFor(() => expect(scrollBy).toHaveBeenCalled())
      window.dispatchEvent(new Event('wheel'))
      scrollBy.mockClear()
      act(() => {
        window.history.pushState(null, '', paths.entity(SENSOR))
        window.dispatchEvent(new PopStateEvent('popstate'))
      })
      await waitFor(() => expect(document.querySelector(`.entity-node--current[data-entity="${SENSOR}"]`)).not.toBeNull())
      await new Promise((resolve) => setTimeout(resolve, 100))
      expect(scrollBy).not.toHaveBeenCalled()
      expect(document.querySelector('.entity-node--arrived')).toBeNull()
    } finally {
      scrollBy.mockRestore()
    }
  })

  test('a later change of the query does not bring the opened entity into view again', async () => {
    const scrollBy = vi.spyOn(window, 'scrollBy').mockImplementation(() => {})
    try {
      openEntity(MACHINE)
      await expandedNode('Press brake 01')
      await waitFor(() => expect(scrollBy).toHaveBeenCalled())
      window.dispatchEvent(new Event('wheel'))
      scrollBy.mockClear()
      act(() => {
        window.history.pushState(null, '', `${paths.entity(MACHINE)}?type=Machine`)
        window.dispatchEvent(new PopStateEvent('popstate'))
      })
      await waitFor(() => expect(screen.getByRole('button', { name: 'Laser cutter 01' })).toBeVisible())
      await new Promise((resolve) => setTimeout(resolve, 100))
      expect(scrollBy).not.toHaveBeenCalled()
    } finally {
      scrollBy.mockRestore()
    }
  })

  test('the entity a link opens is marked as selected, and only that one', async () => {
    openEntity(SENSOR)
    const node = await waitFor(() => {
      const el = document.querySelector(`.entity-node--current[data-entity="${SENSOR}"]`)
      expect(el).not.toBeNull()
      return el
    })
    expect(within(node).getByTestId('selected-entity')).toHaveTextContent('Selected')
    expect(document.querySelectorAll('.entity-node--current')).toHaveLength(1)
    expect(screen.getAllByTestId('selected-entity')).toHaveLength(1)
  })

  test('the scroll position is kept as the page scrolls, with the address', async () => {
    openEntity(SENSOR)
    await waitFor(() => expect(attribute('value')).not.toBeNull())
    const address = `${window.location.pathname}${window.location.search}`
    Object.defineProperty(window, 'scrollY', { configurable: true, value: 640 })
    window.dispatchEvent(new Event('scroll'))
    await waitFor(() => expect(keptScroll()).toEqual({ address, y: 640 }))
    Object.defineProperty(window, 'scrollY', { configurable: true, value: 0 })
  })

  test('expand all relationships shows the whole tree in place, and collapse all folds it again', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    await expandedNode('Process chiller 01 flow')
    const sensor = node(SENSOR)
    const nestedIds = () => [...sensor.querySelectorAll('.attr-line__nested [data-entity]')].map((el) => el.dataset.entity)
    await user.click(within(sensor).getByRole('button', { name: 'Expand all relationships of Process chiller 01 flow' }))
    // The chiller under the sensor, and the chiller's own line under it, as they load.
    await waitFor(() => expect(nestedIds()).toEqual(expect.arrayContaining([CHILLER, LINE_A])))
    const chiller = sensor.querySelector(`.attr-line__nested [data-entity="${CHILLER}"]`)
    // A relationship back to an entity already shown above is marked, not expanded again.
    if (attribute('monitoredBy', chiller)) expect(attribute('monitoredBy', chiller)).toHaveTextContent('shown above')
    await user.click(within(sensor).getAllByRole('button', { name: 'Collapse all in Process chiller 01 flow' })[0])
    await waitFor(() => expect(nestedIds()).toEqual([]))
    expect(within(attribute('measures', sensor)).getByRole('button', { name: `Expand ${CHILLER} in place` })).toHaveAttribute('aria-expanded', 'false')
  })

  test('expand all expands an entity once in the tree, however many relationships lead to it', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    store.update((s) => {
      s.entities.find((e) => e.id === SENSOR).alsoMeasures = { type: 'Relationship', object: CHILLER }
      return s
    })
    await waitFor(() => expect(attribute('alsoMeasures')).not.toBeNull())
    const sensor = node(SENSOR)
    await user.click(within(sensor).getByRole('button', { name: 'Expand all relationships of Process chiller 01 flow' }))
    await waitFor(() => expect(sensor.querySelector(`.attr-line__nested [data-entity="${LINE_A}"]`)).not.toBeNull())
    expect(sensor.querySelectorAll(`.attr-line__nested [data-entity="${CHILLER}"]`)).toHaveLength(1)
    // The other relationship to it stays a line that can be expanded by hand.
    const lines = [attribute('measures', sensor), attribute('alsoMeasures', sensor)]
    const expandedHere = lines.map((line) => !!line.querySelector(`.attr-line__nested [data-entity="${CHILLER}"]`))
    expect(expandedHere.filter(Boolean)).toHaveLength(1)
    const other = lines[expandedHere.indexOf(false)]
    expect(within(other).getByRole('button', { name: `Expand ${CHILLER} in place` })).toHaveAttribute('aria-expanded', 'false')
  })

  test('collapse all also closes the raw JSON and the history panes', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    await expandedNode('Process chiller 01 flow')
    const sensor = node(SENSOR)
    await user.click(within(sensor).getByRole('button', { name: 'History of value' }))
    expect(await screen.findByRole('heading', { name: 'History of value' })).toBeVisible()
    await user.click(within(sensor).getByRole('button', { name: 'Raw JSON of Process chiller 01 flow' }))
    expect(await screen.findByLabelText('Entity JSON')).toBeVisible()
    await user.click(within(sensor).getAllByRole('button', { name: 'Collapse all in Process chiller 01 flow' })[0])
    await waitFor(() => expect(screen.queryByLabelText('Entity JSON')).toBeNull())
    expect(screen.queryByRole('heading', { name: 'History of value' })).toBeNull()
  })

  test('collapse all on a nested entity folds it back into its relationship line, with all inside it', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    await expandedNode('Process chiller 01 flow')
    const sensor = node(SENSOR)
    await user.click(within(sensor).getByRole('button', { name: 'Expand all relationships of Process chiller 01 flow' }))
    await waitFor(() => expect(sensor.querySelector(`.attr-line__nested [data-entity="${LINE_A}"]`)).not.toBeNull())
    const chiller = sensor.querySelector(`.attr-line__nested [data-entity="${CHILLER}"]`)
    await user.click(within(chiller).getAllByRole('button', { name: 'Collapse all in Process chiller 01' })[0])
    await waitFor(() => expect(sensor.querySelector(`.attr-line__nested [data-entity="${CHILLER}"]`)).toBeNull())
    expect(sensor.querySelector(`.attr-line__nested [data-entity="${LINE_A}"]`)).toBeNull()
    expect(within(attribute('measures', sensor)).getByRole('button', { name: `Expand ${CHILLER} in place` })).toHaveAttribute('aria-expanded', 'false')
  })

  test('raw JSON can be shown and copied, and the URL names the entity', async () => {
    const user = userEvent.setup()
    openEntity(MACHINE)
    await expandedNode('Press brake 01')
    await user.click(screen.getByRole('button', { name: 'Raw JSON of Press brake 01' }))
    const raw = await screen.findByLabelText('Entity JSON')
    expect(JSON.parse(raw.value)).toMatchObject({ id: MACHINE, type: 'Machine' })
    expect(screen.getByRole('button', { name: 'Save JSON' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Copy JSON' }))
    expect(JSON.parse(await navigator.clipboard.readText()).id).toBe(MACHINE)
    expect(await screen.findByText('Entity JSON copied.')).toBeVisible()
    expect(decodeURIComponent(window.location.pathname)).toBe(`/explorer/${MACHINE}`)
  })

  test('edit the raw JSON: added, changed and removed attributes are applied exactly as written', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    await expandedNode('Process chiller 01 flow')
    await user.click(screen.getByRole('button', { name: 'Raw JSON of Process chiller 01 flow' }))
    const raw = await screen.findByLabelText('Entity JSON')
    const edited = JSON.parse(raw.value)
    edited.value.value = 42.5
    delete edited.value.accuracy
    delete edited.value.unitCode
    edited.name.value = 'Chiller flow'
    delete edited.installedOn
    edited.note = { type: 'Property', value: 'Checked' }
    fireEvent.change(raw, { target: { value: JSON.stringify(edited, null, 2) } })
    await user.click(screen.getByRole('button', { name: 'Save JSON' }))
    expect(await screen.findByText('Entity JSON saved.')).toBeVisible()
    expect(entityStored(SENSOR)).toEqual(edited)
    await waitFor(() => expect(JSON.parse(screen.getByLabelText('Entity JSON').value)).toEqual(edited))
    expect(screen.getByRole('button', { name: 'Save JSON' })).toBeDisabled()
  })

  test.each([
    ['invalid JSON', (text) => text.slice(0, -2), /^The JSON is not valid/],
    ['a changed ID', (text) => text.replace(MACHINE, 'urn:ngsi-ld:Machine:other'), `The entity ID cannot be changed; it must stay ${MACHINE}.`],
    ['a changed type', (text) => text.replace('"Machine"', '"Robot"'), 'The entity type cannot be changed; it must stay Machine.'],
  ])('edit the raw JSON: %s is reported and nothing is saved', async (_name, change, message) => {
    const user = userEvent.setup()
    openEntity(MACHINE)
    await expandedNode('Press brake 01')
    await user.click(screen.getByRole('button', { name: 'Raw JSON of Press brake 01' }))
    const raw = await screen.findByLabelText('Entity JSON')
    const before = structuredClone(entityStored(MACHINE))
    fireEvent.change(raw, { target: { value: change(raw.value).replace('"Press brake 01"', '"Renamed"') } })
    await user.click(screen.getByRole('button', { name: 'Save JSON' }))
    expect(await within(node(MACHINE)).findByRole('alert')).toHaveTextContent(message)
    expect(raw).toHaveAttribute('aria-invalid', 'true')
    expect(entityStored(MACHINE)).toEqual(before)
  })

  test('an unknown entity is not found and the query bar stays usable', async () => {
    const user = userEvent.setup()
    openEntity('urn:ngsi-ld:Machine:nope')
    expect(await screen.findByRole('heading', { name: 'Entity not found' })).toBeVisible()
    await typeOffers('Factory')
    await user.type(screen.getByLabelText('Entity type'), 'Factory')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    await waitFor(async () => expect((await nodeHeadings()).map((h) => h.textContent)).toEqual([expect.stringContaining('Plant North')]))
    expect(window.location.pathname).toBe('/explorer')
  })
})

describe('relationship and IRI navigation', () => {
  test('following a relationship opens the target, keeps the query, and back returns', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR, '?type=Sensor')
    await expandedNode('Process chiller 01 flow')
    await waitFor(() => expect(attribute('measures')).not.toBeNull())
    await user.click(within(attribute('measures')).getByRole('link', { name: CHILLER }))
    expect(await expandedNode('Process chiller 01')).toBeVisible()
    expect(decodeURIComponent(window.location.pathname)).toBe(`/explorer/${CHILLER}`)
    expect(window.location.search).toBe('?type=Sensor')
    act(() => window.history.back())
    await waitFor(() => expect(decodeURIComponent(window.location.pathname)).toBe(`/explorer/${SENSOR}`))
    expect(await expandedNode('Process chiller 01 flow')).toBeVisible()
    expect(screen.queryByText('Opened entity, not among the query results:')).not.toBeInTheDocument()
  })

  test('expanding a relationship shows the target nested and indented, and marks a target shown above', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    store.update((s) => {
      s.entities.find((e) => e.id === CHILLER).monitoredBy = { type: 'Relationship', object: SENSOR }
      return s
    })
    await expandedNode('Process chiller 01 flow')
    await waitFor(() => expect(attribute('measures')).not.toBeNull())
    const expand = within(attribute('measures')).getByRole('button', { name: `Expand ${CHILLER} in place` })
    expect(expand).toHaveAttribute('aria-expanded', 'false')
    await user.click(expand)
    expect(expand).toHaveAttribute('aria-expanded', 'true')
    const nested = await waitFor(() => {
      const el = attribute('measures').querySelector(`.attr-line__nested [data-entity="${CHILLER}"]`)
      expect(el).not.toBeNull()
      return el
    })
    expect(nested).toHaveClass('entity-node--depth-1')
    expect(await within(nested).findByRole('heading', { level: 4, name: 'Process chiller 01' })).toBeVisible()
    await waitFor(() => expect(attribute('monitoredBy', nested)).not.toBeNull())
    expect(attribute('monitoredBy', nested)).toHaveTextContent('shown above')
    expect(within(attribute('monitoredBy', nested)).queryByRole('button', { name: /in place$/ })).not.toBeInTheDocument()
    // The nested target's own relationship expands one level deeper.
    await user.click(within(attribute('partOf', nested)).getByRole('button', { name: `Expand ${LINE_A} in place` }))
    expect(await within(nested).findByRole('heading', { level: 5, name: /Line A/ })).toBeVisible()
    await user.click(expand)
    expect(attribute('measures').querySelector('.attr-line__nested')).toBeNull()
  })

  test('nesting stops at the depth limit', async () => {
    const user = userEvent.setup()
    const chain = Array.from({ length: MAX_DEPTH + 2 }, (_, i) => `urn:ngsi-ld:Thing:t${i}`)
    openEntity(chain[0])
    addEntities(
      ...chain.map((id, i) => ({ id, type: 'Thing', name: { type: 'Property', value: `Thing ${i}` }, next: { type: 'Relationship', object: chain[i + 1] ?? chain[0] } })),
    )
    await expandedNode('Thing 0')
    for (let depth = 0; depth < MAX_DEPTH; depth++) {
      const owner = node(chain[depth])
      await waitFor(() => expect(attribute('next', owner)).not.toBeNull())
      await user.click(within(attribute('next', owner)).getByRole('button', { name: `Expand ${chain[depth + 1]} in place` }))
    }
    const deepest = node(chain[MAX_DEPTH])
    expect(deepest).toHaveClass('entity-node--depth-0')
    await waitFor(() => expect(attribute('next', deepest)).not.toBeNull())
    expect(attribute('next', deepest)).toHaveTextContent('nesting limit')
    expect(within(attribute('next', deepest)).queryByRole('button', { name: /in place$/ })).not.toBeInTheDocument()
  })

  test('a missing relationship target is reported inline', async () => {
    const user = userEvent.setup()
    const LONELY = 'urn:ngsi-ld:Thing:lonely'
    openEntity(LONELY)
    addEntities({ id: LONELY, type: 'Thing', name: { type: 'Property', value: 'Lonely thing' }, next: { type: 'Relationship', object: 'urn:ngsi-ld:Thing:gone' } })
    await waitFor(() => expect(attribute('next')).not.toBeNull())
    await user.click(within(attribute('next')).getByRole('button', { name: 'Expand urn:ngsi-ld:Thing:gone in place' }))
    expect(await within(attribute('next')).findByText('was not found.', { exact: false })).toHaveTextContent('Entity urn:ngsi-ld:Thing:gone was not found.')
  })

  test('the context menu of an IRI offers open, copy, start incident, active incidents and history', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    const iri = 'urn:ngsi-ld:Component:chiller-01-coolant-pump'
    await expandedNode('Process chiller 01 flow')
    await waitFor(() => expect(attribute('installedOn')).not.toBeNull())
    const link = within(attribute('installedOn')).getByRole('link', { name: iri })
    let menu = contextMenu(link)
    expect(within(menu).getAllByRole('menuitem').map((l) => l.textContent)).toEqual([
      'Copy identifier', 'Open in data explorer', 'Start new incident', 'Show active incidents', 'Show incident history',
    ])
    await user.click(within(menu).getByRole('menuitem', { name: 'Copy identifier' }))
    expect(await navigator.clipboard.readText()).toBe(iri)
    expect(await screen.findByText(`Copied ${iri}`)).toBeVisible()
    menu = contextMenu(link)
    await user.click(within(menu).getByRole('menuitem', { name: 'Start new incident' }))
    expect(`${window.location.pathname}${window.location.search}`).toBe(paths.newIncident(iri))
  })

  test('an entity without a name under a long ID has its heading shortened, with the ID as its tooltip', async () => {
    const long = `urn:uaentity:${'c3Z1PXVybjpleGFtcGxlOm9wY3VhLXNlcnZlcjtuc3U9'.repeat(2)}MDE4`
    const http = `http://example.org/instances/${'x'.repeat(70)}`
    const add = (entity) => store.update((s) => { s.entities.push(entity); return s })
    openEntity(long)
    add({ id: long, type: 'Sensor', note: { type: 'Property', value: 'here' } })
    const heading = await screen.findByRole('heading', { name: abbreviate(long.split(':').pop()) })
    expect(within(heading).getByText(abbreviate(long.split(':').pop()))).toHaveAttribute('title', long)
    await waitFor(() => expect(attribute('note')).toHaveTextContent('here'))
    // An http ID's short name is shortened the same way.
    openEntity(http)
    add({ id: http, type: 'Sensor', note: { type: 'Property', value: 'here' } })
    const short = await screen.findByRole('heading', { name: /^[\w.-]+:x{6}…x{6}$/ })
    expect(within(short).getByText(/^[\w.-]+:x{6}…x{6}$/)).toHaveAttribute('title', http)
    // A name is never taken for a shortened ID, even with an ellipsis in it.
    openEntity('urn:x:named')
    add({ id: 'urn:x:named', type: 'Sensor', name: { type: 'Property', value: 'Pump 3 … spare' } })
    const named = await screen.findByRole('heading', { name: 'Pump 3 … spare' })
    expect(within(named).getByText('Pump 3 … spare')).not.toHaveAttribute('title')
  })

  test('a long ID is shortened in the middle, in full in its tooltip, and shown in full and back from its menu', async () => {
    const handlers = []
    const real = entities.subscribeEntities
    const spy = vi.spyOn(entities, 'subscribeEntities').mockImplementation((params, onEvent) => { handlers.push(onEvent); return real(params, () => {}) })
    const user = userEvent.setup()
    const long = `urn:uaentity:${'c3Z1PXVybjpleGFtcGxlOm9wY3VhLXNlcnZlcjtuc3U9'.repeat(2)}MDE4`
    const short = abbreviate(long)
    expect(short).toBe('urn:uaentity:c3Z1PX…U9MDE4')
    openEntity(SENSOR)
    store.update((s) => { s.entities.find((e) => e.id === SENSOR).feeds = { type: 'Relationship', object: long }; return s })
    await waitFor(() => expect(attribute('feeds')).not.toBeNull())
    const link = within(attribute('feeds')).getByRole('link', { name: short })
    expect(link).toHaveAttribute('title', long)
    let menu = contextMenu(link)
    expect(within(menu).getAllByRole('menuitem').map((l) => l.textContent).slice(0, 2)).toEqual(['Show in full', 'Copy identifier'])
    await user.click(within(menu).getByRole('menuitem', { name: 'Show in full' }))
    const whole = within(attribute('feeds')).getByRole('link', { name: long })
    menu = contextMenu(whole)
    await user.click(within(menu).getByRole('menuitem', { name: 'Abbreviate' }))
    expect(within(attribute('feeds')).getByRole('link', { name: short })).toBeVisible()
    // Shown in full is for that name: another value in its place, here in a list, is shortened again.
    const iri = (end) => `http://example.org/instances/${'x'.repeat(60)}${end}`
    const send = (list) => act(() => handlers.forEach((on) => on({ type: 'update', entityId: SENSOR, attributes: { kinds: { type: 'Property', value: list } } })))
    store.update((s) => { s.entities.find((e) => e.id === SENSOR).kinds = { type: 'Property', value: [iri('A')] }; return s })
    send([iri('A')])
    const kind = await within(attribute('kinds')).findByText(/^[\w.-]+:x{6}…xxxxxA$/)
    await user.click(within(contextMenu(kind)).getByRole('menuitem', { name: 'Show in full' }))
    expect(within(attribute('kinds')).getByText(/^[\w.-]+:x{60}A$/)).toBeVisible()
    send([iri('B')])
    expect(await within(attribute('kinds')).findByText(/^[\w.-]+:x{6}…xxxxxB$/)).toBeVisible()
    spy.mockRestore()
  })
})

describe('edit attributes', () => {
  test('a declared double is shown as its value and saved as a number when edited in place', async () => {
    // gh-84-read-declared-values: the broker returns {"type": "…#double", "@value": 42.5}.
    const user = userEvent.setup()
    openEntity(MACHINE)
    store.update((s) => {
      s.entities.find((e) => e.id === MACHINE).power = { type: 'Property', value: { type: 'http://www.w3.org/2001/XMLSchema#double', '@value': 42.5 } }
      return s
    })
    await waitFor(() => expect(attribute('power')).not.toBeNull())
    expect(attribute('power')).toHaveTextContent('42.5')
    expect(attribute('power')).not.toHaveTextContent('XMLSchema')
    await user.click(within(attribute('power')).getByRole('button', { name: /^Value of power:/ }))
    const input = within(attribute('power')).getByLabelText('New value of power')
    await user.clear(input)
    await user.type(input, '80{Enter}')
    await waitFor(() => expect(screen.queryByLabelText('New value of power')).not.toBeInTheDocument())
    expect(entityStored(MACHINE).power.value).toBe(80)
  })

  test('selecting a value edits it in place with suggestions; Enter saves and updates the value shown', async () => {
    const user = userEvent.setup()
    openEntity(MACHINE)
    await waitFor(() => expect(attribute('status')).not.toBeNull())
    await user.click(within(attribute('status')).getByRole('button', { name: /^Value of status:/ }))
    const input = within(attribute('status')).getByRole('combobox', { name: 'New value of status' })
    expect(input).toHaveFocus()
    const suggestions = await within(attribute('status')).findByRole('listbox', { name: 'Suggested values' })
    await user.click(within(suggestions).getByRole('option', { name: 'fault' }))
    expect(input).toHaveValue('fault')
    await user.keyboard('{Enter}')
    await waitFor(() => expect(attribute('status')).toHaveTextContent('status = Value of status: "fault"'))
    expect(screen.queryByRole('combobox', { name: 'New value of status' })).not.toBeInTheDocument()
    expect(entityStored(MACHINE).status.value).toBe('fault')
  })

  test('the keyboard picks a suggestion with the arrow keys, and Escape cancels', async () => {
    const user = userEvent.setup()
    openEntity(MACHINE)
    await waitFor(() => expect(attribute('status')).not.toBeNull())
    const before = entityStored(MACHINE).status.value
    within(attribute('status')).getByRole('button', { name: /^Value of status:/ }).focus()
    await user.keyboard('{Enter}')
    const input = within(attribute('status')).getByRole('combobox', { name: 'New value of status' })
    const options = await within(await within(attribute('status')).findByRole('listbox', { name: 'Suggested values' })).findAllByRole('option')
    await user.keyboard('{ArrowDown}')
    expect(input).toHaveAttribute('aria-activedescendant', options[0].id)
    expect(options[0]).toHaveAttribute('aria-selected', 'true')
    await user.keyboard('{Enter}')
    expect(input).toHaveValue(options[0].textContent)
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('combobox', { name: 'New value of status' })).not.toBeInTheDocument()
    expect(entityStored(MACHINE).status.value).toBe(before)
    expect(attribute('status')).toHaveTextContent(`"${before}"`)

    await user.click(within(attribute('status')).getByRole('button', { name: 'Edit status' }))
    await user.click(within(attribute('status')).getByRole('button', { name: 'Cancel editing status' }))
    expect(screen.queryByRole('combobox', { name: 'New value of status' })).not.toBeInTheDocument()
  })

  test('a sub-attribute added to one instance goes to that instance only', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    store.update((s) => {
      s.entities.find((e) => e.id === SENSOR).temperature = [
        { type: 'Property', value: 21.5, datasetId: 'urn:ngsi-ld:Dataset:inlet' },
        { type: 'Property', value: 24, datasetId: 'urn:ngsi-ld:Dataset:outlet' },
      ]
      return s
    })
    await waitFor(() => expect(attribute('temperature')).not.toBeNull())
    await user.click(within(attribute('temperature')).getByRole('button', { name: 'Add sub-attribute to temperature[outlet]' }))
    const form = screen.getByRole('form', { name: 'Add a sub-attribute to temperature[outlet]' })
    await user.type(within(form).getByLabelText('Name'), 'sensor')
    await user.type(within(form).getByLabelText('Value'), 'PT100')
    await user.click(within(form).getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(entityStored(SENSOR).temperature[1].sensor).toMatchObject({ type: 'Property', value: 'PT100' }))
    expect(entityStored(SENSOR).temperature[0]).not.toHaveProperty('sensor')
  })

  test('a sub-attribute of the default instance is deleted from that instance alone', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    store.update((s) => {
      s.entities.find((e) => e.id === SENSOR).temperature = [
        { type: 'Property', value: 21.5, note: { type: 'Property', value: 'a' } },
        { type: 'Property', value: 24, datasetId: 'urn:ngsi-ld:Dataset:live', note: { type: 'Property', value: 'b' } },
      ]
      return s
    })
    await waitFor(() => expect(attribute('temperature')).not.toBeNull())
    await user.click(within(attribute('temperature')).getAllByRole('button', { name: /^1 sub-attribute/ })[0])
    await user.click(screen.getByRole('button', { name: 'Delete sub-attribute note of temperature' }))
    await user.click(within(screen.getByRole('dialog', { name: 'Delete the sub-attribute note?' })).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(entityStored(SENSOR).temperature[0]).not.toHaveProperty('note'))
    expect(entityStored(SENSOR).temperature[1].note).toMatchObject({ value: 'b' })
  })

  test('a plain whole number takes a fraction while its datatype is kept', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    store.update((s) => { s.entities.find((e) => e.id === SENSOR).value.value = 80; return s })
    await waitFor(() => expect(within(attribute('value')).getByTestId('datatype')).toHaveTextContent('xsd:integer'))
    await user.click(within(attribute('value')).getByRole('button', { name: 'Edit value' }))
    const input = screen.getByRole('combobox', { name: 'New value of value' })
    await user.clear(input)
    await user.type(input, '80.5{Enter}')
    await waitFor(() => expect(entityStored(SENSOR).value.value).toBe(80.5))
  })

  test('a live update while the editor is open is no datatype change', async () => {
    const handlers = []
    const real = entities.subscribeEntities
    const spy = vi.spyOn(entities, 'subscribeEntities').mockImplementation((params, onEvent) => { handlers.push(onEvent); return real(params, () => {}) })
    try {
      const user = userEvent.setup()
      openEntity(SENSOR)
      store.update((s) => { s.entities.find((e) => e.id === SENSOR).value.value = 80; return s })
      await waitFor(() => expect(within(attribute('value')).getByTestId('datatype')).toHaveTextContent('xsd:integer'))
      await user.click(within(attribute('value')).getByRole('button', { name: 'Edit value' }))
      expect(screen.getByRole('combobox', { name: 'Datatype of value' })).toHaveDisplayValue('xsd:integer')
      // A live update brings a fractional value: the value read is now an xsd:double.
      await waitFor(() => expect(handlers.length).toBeGreaterThan(0))
      const value = { ...structuredClone(entityStored(SENSOR).value), value: 80.5 }
      act(() => handlers.forEach((on) => on({ type: 'update', entityId: SENSOR, attributes: { value } })))
      await waitFor(() => expect(within(attribute('value')).getByRole('combobox', { name: 'Datatype of value' })).toBeVisible())
      expect(screen.queryByText(/^Changes the datatype/)).toBeNull()
      const input = screen.getByRole('combobox', { name: 'New value of value' })
      await user.clear(input)
      await user.type(input, '81{Enter}')
      await waitFor(() => expect(entityStored(SENSOR).value.value).toBe(81))
    } finally {
      spy.mockRestore()
    }
  })

  test('the unit is chosen beside the value: the data model\'s units, with their symbols and names, or none', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    await waitFor(() => expect(attribute('value')).not.toBeNull())
    const stored = entityStored(SENSOR).value
    await user.click(within(attribute('value')).getByRole('button', { name: 'Edit value' }))
    const unit = screen.getByRole('combobox', { name: 'Unit of value' })
    // The units the data model allows, the stored one, and a way to give none or another code.
    await waitFor(() => expect(within(unit).getAllByRole('option').map((o) => o.textContent)).toEqual([
      'No unit', 'CEL · °C · degree Celsius', 'KEL · K · kelvin', stored.unitCode, 'Other code…',
    ]))
    expect(unit).toHaveDisplayValue(stored.unitCode)
    await user.selectOptions(unit, 'KEL')
    expect(screen.getByText('Changes the unit to KEL.')).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Save value' }))
    await waitFor(() => expect(entityStored(SENSOR).value.unitCode).toBe('KEL'))
    expect(entityStored(SENSOR).value.datasetId).toBe(stored.datasetId)
    await user.click(within(attribute('value')).getByRole('button', { name: 'Edit value' }))
    await user.selectOptions(screen.getByRole('combobox', { name: 'Unit of value' }), 'No unit')
    expect(screen.getByText('Removes the unit.')).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Save value' }))
    await waitFor(() => expect(entityStored(SENSOR).value).not.toHaveProperty('unitCode'))
  })

  test('a unit the data model doesn\'t allow, or no known code, is refused, and can be saved anyway', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    await waitFor(() => expect(attribute('value')).not.toBeNull())
    await user.click(within(attribute('value')).getByRole('button', { name: 'Edit value' }))
    await user.selectOptions(screen.getByRole('combobox', { name: 'Unit of value' }), 'Other code…')
    await user.click(screen.getByRole('button', { name: 'Save value' }))
    expect(await within(attribute('value')).findByRole('alert')).toHaveTextContent('Enter the unit code.')
    await user.type(screen.getByRole('textbox', { name: 'Unit code of value' }), 'BAR')
    await user.click(screen.getByRole('button', { name: 'Save value' }))
    const warning = await within(attribute('value')).findByRole('alert')
    expect(warning).toHaveTextContent('BAR is not a unit the data model allows here (CEL, KEL).')
    await user.click(within(warning).getByRole('button', { name: 'Save anyway' }))
    await waitFor(() => expect(entityStored(SENSOR).value.unitCode).toBe('BAR'))
    // Where the data model names no units, any known UN/CEFACT code is offered, and an unknown one refused.
    openEntity(MACHINE)
    await waitFor(() => expect(attribute('status')).not.toBeNull())
    await user.click(within(attribute('status')).getByRole('button', { name: 'Edit status' }))
    const unit = screen.getByRole('combobox', { name: 'Unit of status' })
    await waitFor(() => expect(within(unit).getByRole('option', { name: 'BAR · bar · bar' })).toBeInTheDocument())
    await user.selectOptions(unit, 'Other code…')
    await user.type(screen.getByRole('textbox', { name: 'Unit code of status' }), 'XYZ')
    await user.click(screen.getByRole('button', { name: 'Save status' }))
    expect(await within(attribute('status')).findByRole('alert')).toHaveTextContent('XYZ is not a known UN/CEFACT unit code.')
  })

  test('a unit saved anyway doesn\'t let a refused value through, and each warning is passed alone', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    store.update((s) => { s.entities.find((e) => e.id === SENSOR).value.value = 21.5; return s })
    await waitFor(() => expect(within(attribute('value')).getByTestId('datatype')).toHaveTextContent('xsd:double'))
    const before = structuredClone(entityStored(SENSOR).value)
    await user.click(within(attribute('value')).getByRole('button', { name: 'Edit value' }))
    const input = screen.getByRole('combobox', { name: 'New value of value' })
    await user.clear(input)
    await user.type(input, 'abc')
    await user.selectOptions(screen.getByRole('combobox', { name: 'Unit of value' }), 'Other code…')
    await user.type(screen.getByRole('textbox', { name: 'Unit code of value' }), 'BAR')
    await user.click(screen.getByRole('button', { name: 'Save value' }))
    let warning = await within(attribute('value')).findByRole('alert')
    expect(warning).toHaveTextContent('BAR is not a unit the data model allows here')
    await user.click(within(warning).getByRole('button', { name: 'Save anyway' }))
    // The unit is taken as insisted on; the value still gets its own warning, and nothing is written yet.
    await waitFor(() => expect(within(attribute('value')).getByRole('alert')).toHaveTextContent('“abc” is not a value of xsd:double.'))
    expect(entityStored(SENSOR).value).toEqual(before)
    warning = within(attribute('value')).getByRole('alert')
    await user.click(within(warning).getByRole('button', { name: 'Save anyway' }))
    await waitFor(() => expect(entityStored(SENSOR).value.unitCode).toBe('BAR'))
    expect(entityStored(SENSOR).value.value).toEqual({ '@value': 'abc', '@type': 'http://www.w3.org/2001/XMLSchema#double' })
  })

  test('a unit changed by a live update while editing isn\'t put back by saving the value', async () => {
    const handlers = []
    const real = entities.subscribeEntities
    const spy = vi.spyOn(entities, 'subscribeEntities').mockImplementation((params, onEvent) => { handlers.push(onEvent); return real(params, () => {}) })
    try {
      const user = userEvent.setup()
      openEntity(SENSOR)
      store.update((s) => { s.entities.find((e) => e.id === SENSOR).value.unitCode = 'CEL'; return s })
      await waitFor(() => expect(attribute('value')).toHaveTextContent('CEL'))
      await user.click(within(attribute('value')).getByRole('button', { name: 'Edit value' }))
      await waitFor(() => expect(handlers.length).toBeGreaterThan(0))
      // Meanwhile the unit is changed elsewhere.
      store.update((s) => { s.entities.find((e) => e.id === SENSOR).value.unitCode = 'KEL'; return s })
      const value = structuredClone(entityStored(SENSOR).value)
      act(() => handlers.forEach((on) => on({ type: 'update', entityId: SENSOR, attributes: { value } })))
      expect(screen.queryByText(/^Changes the unit/)).toBeNull()
      const input = screen.getByRole('combobox', { name: 'New value of value' })
      await user.clear(input)
      await user.type(input, '81{Enter}')
      await waitFor(() => expect(entityStored(SENSOR).value.value).toBe(81))
      expect(entityStored(SENSOR).value.unitCode).toBe('KEL')
    } finally {
      spy.mockRestore()
    }
  })

  test('the default instance beside one with a dataset can be deleted alone', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    store.update((s) => {
      s.entities.find((e) => e.id === SENSOR).vibration = [
        { type: 'Relationship', object: MACHINE, datasetId: 'urn:ngsi-ld:Dataset:hasSensor1' },
        { type: 'Relationship', object: MACHINE },
      ]
      return s
    })
    await waitFor(() => expect(attribute('vibration')).not.toBeNull())
    await user.click(within(attribute('vibration')).getByRole('button', { name: 'Delete the instance vibration[default]' }))
    await user.click(within(screen.getByRole('dialog', { name: 'Delete the instance vibration[default]?' })).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(entityStored(SENSOR).vibration).toEqual({ type: 'Relationship', object: MACHINE, datasetId: 'urn:ngsi-ld:Dataset:hasSensor1' }))
  })

  test('the datatype is chosen beside the value, and written in its form: an integer plain, a double declared', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    store.update((s) => { s.entities.find((e) => e.id === SENSOR).value.value = 'sensor fault'; return s })
    await waitFor(() => expect(attribute('value')).toHaveTextContent('sensor fault'))
    expect(within(attribute('value')).getByTestId('datatype')).toHaveTextContent('xsd:string')
    await user.click(within(attribute('value')).getByRole('button', { name: 'Edit value' }))
    const type = screen.getByRole('combobox', { name: 'Datatype of value' })
    expect(type).toHaveDisplayValue('xsd:string')
    await user.selectOptions(type, 'xsd:integer')
    expect(screen.getByText('Changes the datatype from xsd:string to xsd:integer.')).toBeVisible()
    const input = screen.getByRole('combobox', { name: 'New value of value' })
    await user.clear(input)
    await user.type(input, '6{Enter}')
    await waitFor(() => expect(entityStored(SENSOR).value.value).toBe(6))
    expect(entityStored(SENSOR).value.datasetId).toBe('urn:ngsi-ld:Dataset:live')
    await user.click(within(attribute('value')).getByRole('button', { name: 'Edit value' }))
    await user.selectOptions(screen.getByRole('combobox', { name: 'Datatype of value' }), 'xsd:double')
    await user.type(screen.getByRole('combobox', { name: 'New value of value' }), '{Enter}')
    await waitFor(() => expect(entityStored(SENSOR).value.value).toEqual({ '@value': 6, '@type': `${XSD}double` }))
  })

  test('a text not of the datatype is said at once, and can be saved anyway, declared as it is', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    store.update((s) => { s.entities.find((e) => e.id === SENSOR).value.value = 21.5; return s })
    await waitFor(() => expect(within(attribute('value')).getByTestId('datatype')).toHaveTextContent('xsd:double'))
    await user.click(within(attribute('value')).getByRole('button', { name: 'Edit value' }))
    expect(screen.getByRole('combobox', { name: 'Datatype of value' })).toHaveDisplayValue('xsd:double')
    const input = screen.getByRole('combobox', { name: 'New value of value' })
    await user.clear(input)
    await user.type(input, 'six{Enter}')
    const warning = await within(attribute('value')).findByRole('alert')
    expect(warning).toHaveTextContent('“six” is not a value of xsd:double.')
    expect(entityStored(SENSOR).value.value).toBe(21.5)
    await user.click(within(warning).getByRole('button', { name: 'Save anyway' }))
    await waitFor(() => expect(entityStored(SENSOR).value.value).toEqual({ '@value': 'six', '@type': `${XSD}double` }))
    await user.click(within(attribute('value')).getByRole('button', { name: 'Edit value' }))
    await user.selectOptions(screen.getByRole('combobox', { name: 'Datatype of value' }), 'xsd:boolean')
    await user.clear(screen.getByRole('combobox', { name: 'New value of value' }))
    await user.type(screen.getByRole('combobox', { name: 'New value of value' }), 'true{Enter}')
    await waitFor(() => expect(entityStored(SENSOR).value.value).toBe(true))
  })

  test('a declared value shows its datatype, and becomes a plain string when that is chosen', async () => {
    const user = userEvent.setup()
    openEntity(MACHINE)
    store.update((s) => {
      s.entities.find((e) => e.id === MACHINE).power = { type: 'Property', value: { type: `${XSD}double`, '@value': 42.5 } }
      return s
    })
    await waitFor(() => expect(attribute('power')).not.toBeNull())
    expect(within(attribute('power')).getByTestId('datatype')).toHaveTextContent('xsd:double')
    await user.click(within(attribute('power')).getByRole('button', { name: /^Value of power:/ }))
    await user.selectOptions(screen.getByRole('combobox', { name: 'Datatype of power' }), 'xsd:string')
    await user.type(screen.getByRole('combobox', { name: 'New value of power' }), '{Enter}')
    await waitFor(() => expect(entityStored(MACHINE).power.value).toBe('42.5'))
    expect(within(attribute('power')).getByTestId('datatype')).toHaveTextContent('xsd:string · number text')
  })

  test('any other datatype is named by its IRI, and its value is declared with it', async () => {
    const user = userEvent.setup()
    openEntity(MACHINE)
    await waitFor(() => expect(attribute('status')).not.toBeNull())
    await user.click(within(attribute('status')).getByRole('button', { name: 'Edit status' }))
    await user.selectOptions(screen.getByRole('combobox', { name: 'Datatype of status' }), 'Other IRI…')
    await user.click(screen.getByRole('button', { name: 'Save status' }))
    expect(await within(attribute('status')).findByRole('alert')).toHaveTextContent('Enter the IRI of the datatype.')
    await user.type(screen.getByRole('textbox', { name: 'Datatype IRI of status' }), 'xsd:token')
    await user.click(screen.getByRole('button', { name: 'Save status' }))
    await waitFor(() => expect(entityStored(MACHINE).status.value).toEqual({ '@value': expect.any(String), '@type': `${XSD}token` }))
  })

  test('a value the checks refuse can be saved anyway, after the warning', async () => {
    const user = userEvent.setup()
    openEntity(MACHINE)
    await waitFor(() => expect(attribute('status')).not.toBeNull())
    await user.click(within(attribute('status')).getByRole('button', { name: 'Edit status' }))
    expect(screen.getByRole('combobox', { name: 'Datatype of status' })).toHaveDisplayValue('xsd:string')
    await user.clear(screen.getByRole('combobox', { name: 'New value of status' }))
    await user.click(screen.getByRole('button', { name: 'Save status' }))
    const warning = await within(attribute('status')).findByRole('alert')
    expect(warning).toHaveTextContent('Not saved: status cannot be empty.')
    await user.click(within(warning).getByRole('button', { name: 'Save anyway' }))
    await waitFor(() => expect(entityStored(MACHINE).status.value).toBe(''))
  })

  test('a rejected change keeps the input open with the entered value and the reason', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    // A fractional value, read as xsd:double: the simulated one is sometimes whole.
    store.update((s) => { s.entities.find((e) => e.id === SENSOR).value.value = 21.5; return s })
    await waitFor(() => expect(within(attribute('value')).getByTestId('datatype')).toHaveTextContent('xsd:double'))
    await user.click(within(attribute('value')).getByRole('button', { name: 'Edit value' }))
    const input = screen.getByRole('combobox', { name: 'New value of value' })
    await user.clear(input)
    await user.type(input, 'high')
    await user.click(screen.getByRole('button', { name: 'Save value' }))
    expect(await within(attribute('value')).findByRole('alert')).toHaveTextContent('Not saved: “high” is not a value of xsd:double.')
    expect(screen.getByRole('combobox', { name: 'New value of value' })).toHaveValue('high')
    expect(input).toHaveAttribute('aria-invalid', 'true')
  })

  test('a sub-attribute value is edited in place', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    await waitFor(() => expect(attribute('value')).not.toBeNull())
    await user.click(within(attribute('value')).getByRole('button', { name: '2 sub-attributes of value' }))
    await user.click(screen.getByRole('button', { name: /^Value of sub-attribute accuracy of value:/ }))
    const input = screen.getByRole('combobox', { name: 'New value of accuracy of value' })
    await user.clear(input)
    await user.type(input, '0.5{Enter}')
    await waitFor(() => expect(entityStored(SENSOR).value.accuracy.value).toBe(0.5))
    expect(entityStored(SENSOR).value.accuracy.unitCode).toBe('l/min')
    expect(entityStored(SENSOR).value.calibratedAt).toBeDefined()
  })

  test('deleting a sub-attribute after confirmation removes only that sub-attribute', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    await waitFor(() => expect(attribute('value')).not.toBeNull())
    await user.click(within(attribute('value')).getByRole('button', { name: '2 sub-attributes of value' }))
    await user.click(screen.getByRole('button', { name: 'Delete sub-attribute accuracy of value' }))
    const dialog = screen.getByRole('dialog', { name: 'Delete the sub-attribute accuracy?' })
    expect(dialog).toHaveTextContent('value and its other sub-attributes remain')
    await user.click(within(dialog).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(attribute('value.accuracy')).toBeNull())
    expect(attribute('value')).not.toBeNull()
    expect(attribute('value')).toHaveTextContent('1 sub-attribute')
    expect(entityStored(SENSOR).value.accuracy).toBeUndefined()
    expect(entityStored(SENSOR).value.calibratedAt).toBeDefined()
    expect(entityStored(SENSOR).value.value).toEqual(expect.any(Number))
  })

  test('adding an attribute and a sub-attribute with inline forms', async () => {
    const user = userEvent.setup()
    openEntity(MACHINE)
    await waitFor(() => expect(attribute('status')).not.toBeNull())
    await user.click(screen.getByRole('button', { name: 'Add attribute to Press brake 01' }))
    let form = screen.getByRole('form', { name: 'Add an attribute to Press brake 01' })
    expect(within(form).getByLabelText('Name')).toHaveFocus()
    expect(form.compareDocumentPosition(node(MACHINE).querySelector('.entity-doc')) & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy()
    await user.type(within(form).getByLabelText('Name'), 'maxStroke')
    await user.type(within(form).getByLabelText('Value'), '250')
    await user.type(within(form).getByLabelText('Unit (optional)'), 'mm')
    await user.click(within(form).getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(attribute('maxStroke')).toHaveTextContent('maxStroke = Value of maxStroke: 250 mm'))
    expect(screen.queryByRole('form', { name: 'Add an attribute to Press brake 01' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Add sub-attribute to status' }))
    form = within(attribute('status')).getByRole('form', { name: 'Add a sub-attribute to status' })
    await user.type(within(form).getByLabelText('Name'), 'reason')
    await user.type(within(form).getByLabelText('Value'), 'Planned')
    await user.click(within(form).getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(attribute('status')).toHaveTextContent('1 sub-attribute'))
    expect(within(attribute('status')).getByRole('button', { name: '1 sub-attribute of status' })).toHaveAttribute('aria-expanded', 'true')
    expect(attribute('status.reason')).toHaveTextContent(/^Property reason = .*"Planned"/)
  })

  test('adding an existing attribute keeps the form open with the reason', async () => {
    const user = userEvent.setup()
    openEntity(MACHINE)
    await user.click(await screen.findByRole('button', { name: 'Add attribute to Press brake 01' }))
    const form = await screen.findByRole('form', { name: 'Add an attribute to Press brake 01' })
    await user.type(within(form).getByLabelText('Name'), 'status')
    await user.type(within(form).getByLabelText('Value'), 'x')
    await user.click(within(form).getByRole('button', { name: 'Add' }))
    expect(await within(form).findByRole('alert')).toHaveTextContent(`${MACHINE} already has an attribute status.`)
    expect(within(form).getByLabelText('Name')).toHaveValue('status')
  })

  test('deleting an attribute and the entity, each after confirmation', async () => {
    const user = userEvent.setup()
    openEntity(MACHINE, '?type=Machine')
    await waitFor(() => expect(attribute('manufacturer')).not.toBeNull())
    await user.click(screen.getByRole('button', { name: 'Delete manufacturer' }))
    await user.click(within(screen.getByRole('dialog', { name: 'Delete the attribute manufacturer?' })).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(attribute('manufacturer')).toBeNull())

    await user.click(screen.getByRole('button', { name: 'Delete entity Press brake 01' }))
    await user.click(within(screen.getByRole('dialog', { name: 'Delete this entity?' })).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(window.location.pathname).toBe('/explorer'))
    expect(window.location.search).toBe('?type=Machine')
    await waitFor(async () => expect(await nodeHeadings()).toHaveLength(7))
    expect(entityStored(MACHINE)).toBeUndefined()
  })
})

describe('attribute history', () => {
  test('numeric history: chart and table with the unit over the chosen range, below the line', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    await waitFor(() => expect(attribute('value')).not.toBeNull())
    await user.click(screen.getByRole('button', { name: 'History of value' }))
    const pane = await screen.findByRole('region', { name: 'History of value' })
    expect(attribute('value')).toContainElement(pane)
    expect(within(pane).getByRole('heading', { level: 4, name: 'History of value' })).toBeVisible()
    await user.selectOptions(within(pane).getByLabelText('Time range'), 'Last hour')
    const table = await within(pane).findByRole('table')
    await waitFor(() => expect(within(table).getAllByRole('row').length).toBeGreaterThanOrEqual(12))
    expect(within(table).getByRole('columnheader', { name: 'Value (l/min)' })).toBeVisible()
    expect(within(table).getByText(/values from .* newest first \(the same values as in the chart\)/)).toBeVisible()
    expect(await within(pane).findByRole('img', { name: /^Line chart of value in l\/min from/ })).toBeVisible()
  })

  test('text history is shown as a table only', async () => {
    const user = userEvent.setup()
    openEntity(MACHINE)
    await user.click(await screen.findByRole('button', { name: 'History of status' }))
    const pane = await screen.findByRole('region', { name: 'History of status' })
    await within(pane).findByRole('table')
    expect(within(pane).queryByRole('img')).not.toBeInTheDocument()
  })

  test('a range without recorded values says so', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    await user.click(await screen.findByRole('button', { name: 'History of value' }))
    const pane = await screen.findByRole('region', { name: 'History of value' })
    await within(pane).findByRole('table')
    await user.selectOptions(within(pane).getByLabelText('Time range'), 'Custom range')
    fireEvent.change(within(pane).getByLabelText('From'), { target: { value: '2020-01-01T00:00' } })
    fireEvent.change(within(pane).getByLabelText('To'), { target: { value: '2020-01-02T00:00' } })
    await user.click(within(pane).getByRole('button', { name: 'Show range' }))
    expect(await within(pane).findByText('There is no data in this time range.')).toBeVisible()
  })
})

describe('time-shift', () => {
  test('a past moment shows types and entities as they were, without editing, and a way back', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR, '?type=Sensor')
    await screen.findByRole('button', { name: 'Edit value' })
    const moment = new Date(Date.now() - 3 * 24 * 3600_000)
    const local = new Date(moment.getTime() - moment.getTimezoneOffset() * 60_000).toISOString().slice(0, 16)
    fireEvent.change(screen.getByLabelText('View as of'), { target: { value: local } })
    await user.click(screen.getByRole('button', { name: 'Show' }))

    const banner = await screen.findByRole('region', { name: 'Historical view' })
    expect(banner).toHaveTextContent('Historical view: entity types and entities of the type Sensor as they were on')
    expect(banner).toHaveTextContent('Editing is disabled.')
    expect(new URLSearchParams(window.location.search).get('at')).toBe(new Date(local).toISOString())
    await expandedNode('Process chiller 01 flow')
    await waitFor(() => expect(attribute('value')).not.toBeNull())
    expect(screen.queryByRole('button', { name: 'Edit value' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Value of value/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Delete entity/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Add attribute/ })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'History of value' })).toBeVisible()
    expect(screen.getByRole('button', { name: 'Import…' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Raw JSON of Process chiller 01 flow' }))
    expect(screen.getByLabelText('Entity JSON')).toHaveAttribute('readonly')
    expect(screen.getByRole('button', { name: 'Copy JSON' })).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Save JSON' })).not.toBeInTheDocument()
    await typeOffers('Camera')
    await waitFor(async () => expect((await nodeHeadings()).map((h) => h.textContent).join()).toContain('Press brake 01 noise'))
    expect((await nodeHeadings()).map((h) => h.textContent).join()).not.toContain('Laser cutter 02 power')
    expect(screen.getByText('Live updates paused (historical view)')).toBeVisible()

    await user.click(within(banner).getByRole('button', { name: 'Return to the present' }))
    expect(screen.queryByRole('region', { name: 'Historical view' })).not.toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'Edit value' })).toBeVisible()
    expect(window.location.search).toBe('?type=Sensor')
  })

  test('a moment in the future is refused', async () => {
    const user = userEvent.setup()
    open(paths.explorer())
    fireEvent.change(await screen.findByLabelText('View as of'), { target: { value: '2999-01-01T00:00' } })
    await user.click(screen.getByRole('button', { name: 'Show' }))
    expect(screen.getByText('Choose a moment in the past.')).toBeVisible()
    expect(window.location.search).toBe('')
  })
})

describe('import and bulk delete', () => {
  const file = (text, name = 'entities.json') => new File([text], name, { type: 'application/json' })

  test('import from a file: preview, then the result per entity', async () => {
    const user = userEvent.setup()
    open(`${paths.explorer()}?type=Machine`)
    await waitFor(async () => expect(await nodeHeadings()).toHaveLength(8))
    await user.click(screen.getByRole('button', { name: 'Import…' }))
    const dialog = screen.getByRole('dialog', { name: 'Import entities' })
    const doc = [
      { id: 'urn:ngsi-ld:Machine:saw-01', type: 'Machine', name: { type: 'Property', value: 'Band saw 01' } },
      { id: MACHINE, type: 'Machine', name: { type: 'Property', value: 'Press brake 01 (renamed)' } },
      { id: 'urn:ngsi-ld:Machine:bad-01', type: 'Machine', status: { type: 'Relationship', object: 'not a uri' } },
    ]
    await user.upload(within(dialog).getByLabelText('File with NGSI-LD entities (JSON)'), file(JSON.stringify(doc)))
    const preview = await within(dialog).findByRole('region', { name: 'Preview' })
    expect(preview).toHaveTextContent('3 entities are ready to import.')
    expect(within(preview).getAllByRole('row')).toHaveLength(4)
    await user.click(within(dialog).getByRole('button', { name: 'Import 3 entities' }))
    const results = await within(dialog).findByRole('region', { name: 'Import results' })
    expect(results).toHaveTextContent('Import finished: 1 created, 1 updated, 1 failed.')
    const rows = within(results).getAllByRole('row').slice(1).map((r) => r.textContent)
    expect(rows[0]).toContain('Created')
    expect(rows[1]).toContain('Updated')
    expect(rows[2]).toMatch(/Failed.*must be an entity ID/)
    await user.click(within(dialog).getByRole('button', { name: 'Done' }))
    await waitFor(async () => expect(await nodeHeadings()).toHaveLength(9))
  })

  test.each([
    ['not JSON', '{ "id": ', 'The file is not valid JSON'],
    ['without type', JSON.stringify([{ id: 'urn:ngsi-ld:Machine:x' }]), 'Entry 1 (urn:ngsi-ld:Machine:x) has no type.'],
    ['without ID', JSON.stringify([{ type: 'Machine' }]), 'Entry 1 has no ID'],
  ])('an invalid file (%s) is explained and import is not offered', async (_name, text, problem) => {
    const user = userEvent.setup()
    open(paths.explorer())
    await user.click(await screen.findByRole('button', { name: 'Import…' }))
    const dialog = screen.getByRole('dialog', { name: 'Import entities' })
    await user.upload(within(dialog).getByLabelText('File with NGSI-LD entities (JSON)'), file(text))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(problem)
    expect(within(dialog).queryByRole('button', { name: /^Import \d+/ })).not.toBeInTheDocument()
  })

  test('import from a URL', async () => {
    const user = userEvent.setup()
    open(paths.explorer())
    await user.click(await screen.findByRole('button', { name: 'Import…' }))
    const dialog = screen.getByRole('dialog', { name: 'Import entities' })
    await user.click(within(dialog).getByLabelText('URL'))
    await user.type(within(dialog).getByLabelText('Document URL'), 'https://elsewhere.example.org/x.json')
    await user.click(within(dialog).getByRole('button', { name: 'Fetch' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('could not be fetched')
    await user.clear(within(dialog).getByLabelText('Document URL'))
    await user.type(within(dialog).getByLabelText('Document URL'), 'https://samples.example.org/ngsi-ld/line-d.json')
    await user.click(within(dialog).getByRole('button', { name: 'Fetch' }))
    expect(await within(dialog).findByText('3 entities are ready to import.', { exact: false })).toBeVisible()
  })

  test('delete by type: the confirmation counts the entities per type and in total, then the number deleted', async () => {
    const user = userEvent.setup()
    open(`${paths.explorer()}?type=Sensor`)
    await waitFor(async () => expect(await nodeHeadings()).toHaveLength(13))
    await user.click(screen.getByRole('button', { name: 'Delete by type…' }))
    const dialog = screen.getByRole('dialog', { name: 'Delete entities by type' })
    await user.click(within(dialog).getByLabelText('Sensor'))
    await user.click(within(dialog).getByLabelText('Component'))
    await user.click(within(dialog).getByRole('button', { name: 'Delete entities…' }))
    const counted = await within(dialog).findByRole('list', { name: 'Entities to delete' })
    expect(counted).toHaveTextContent('Sensor: 13 entities')
    expect(counted).toHaveTextContent('Component: 18 entities')
    expect(dialog).toHaveTextContent('31 entities are deleted. This cannot be undone.')
    await user.click(within(dialog).getByRole('button', { name: 'Delete 31 entities' }))
    const done = await within(dialog).findByRole('region', { name: 'Deleted entities' })
    expect(done).toHaveTextContent('Sensor: 13 entities deleted')
    expect(done).toHaveTextContent('Component: 18 entities deleted')
    expect(done).not.toHaveTextContent('changed')
    expect(done).toHaveTextContent('The deletion is recorded on the System page.')
    expect(await within(await listRegion()).findByText('No entities matched the query.')).toBeVisible()
  })

  test('delete by type: a count that changed before the delete is named in the result', async () => {
    const user = userEvent.setup()
    open(`${paths.explorer()}?type=Sensor`)
    await waitFor(async () => expect(await nodeHeadings()).toHaveLength(13))
    await user.click(screen.getByRole('button', { name: 'Delete by type…' }))
    const dialog = screen.getByRole('dialog', { name: 'Delete entities by type' })
    await user.click(within(dialog).getByLabelText('Sensor'))
    await user.click(within(dialog).getByRole('button', { name: 'Delete entities…' }))
    await within(dialog).findByRole('button', { name: 'Delete 13 entities' })
    await entities.importEntities([{ id: 'urn:ngsi-ld:Sensor:late-arrival', type: 'Sensor' }])
    await user.click(within(dialog).getByRole('button', { name: 'Delete 13 entities' }))
    const done = await within(dialog).findByRole('region', { name: 'Deleted entities' })
    expect(done).toHaveTextContent('Sensor: 14 entities deleted (13 were counted: the count changed before the delete)')
  })

  test('delete by type: nothing is deleted when the count cannot be read', async () => {
    const user = userEvent.setup()
    const counting = vi.spyOn(entities, 'countByTypes').mockRejectedValue(new Error('The broker is unavailable.'))
    const deleting = vi.spyOn(entities, 'deleteByTypes')
    try {
      render(<DeleteByTypeDialog open types={['https://example.org/Only']} onClose={() => {}} onDeleted={() => {}} />)
      const dialog = screen.getByRole('dialog', { name: 'Delete entities by type' })
      await user.click(within(dialog).getAllByRole('checkbox')[0])
      await user.click(within(dialog).getByRole('button', { name: 'Delete entities…' }))
      expect(await within(dialog).findByRole('alert')).toHaveTextContent('The broker is unavailable.')
      expect(within(dialog).queryByRole('button', { name: /^Delete \d/ })).toBeNull()
      expect(deleting).not.toHaveBeenCalled()
    } finally {
      counting.mockRestore()
      deleting.mockRestore()
    }
  })

  test('delete by type: types without entities leave nothing to delete', async () => {
    const user = userEvent.setup()
    render(<DeleteByTypeDialog open types={['https://example.org/Nothing']} onClose={() => {}} onDeleted={() => {}} />)
    const dialog = screen.getByRole('dialog', { name: 'Delete entities by type' })
    await user.click(within(dialog).getAllByRole('checkbox')[0])
    await user.click(within(dialog).getByRole('button', { name: 'Delete entities…' }))
    expect(await within(dialog).findByText('These types have no entities: there is nothing to delete.')).toBeVisible()
    expect(within(dialog).queryByRole('button', { name: /^Delete \d/ })).toBeNull()
  })

  test('delete by type: "Select all types" selects every type, half-ticked when some are', async () => {
    const user = userEvent.setup()
    open(`${paths.explorer()}?type=Sensor`)
    await waitFor(async () => expect(await nodeHeadings()).toHaveLength(13))
    await user.click(screen.getByRole('button', { name: 'Delete by type…' }))
    const dialog = screen.getByRole('dialog', { name: 'Delete entities by type' })
    const all = within(dialog).getByRole('checkbox', { name: 'Select all types' })
    const types = within(dialog).getAllByRole('checkbox').filter((box) => box !== all)
    expect(types.length).toBeGreaterThan(1)
    expect(all).not.toBeChecked()
    expect(all.indeterminate).toBe(false)

    await user.click(within(dialog).getByLabelText('Sensor'))
    expect(all).not.toBeChecked()
    expect(all.indeterminate).toBe(true)

    await user.click(all)
    expect(all).toBeChecked()
    expect(all.indeterminate).toBe(false)
    for (const box of types) expect(box).toBeChecked()

    await user.click(all)
    for (const box of types) expect(box).not.toBeChecked()
    expect(within(dialog).getByRole('button', { name: 'Delete entities…' })).toBeDisabled()

    await user.click(all)
    await user.click(within(dialog).getByRole('button', { name: 'Delete entities…' }))
    expect(dialog).toHaveTextContent('Sensor')
    expect(dialog).toHaveTextContent('Component')
    await user.click(await within(dialog).findByRole('button', { name: /^Delete \d+ entities$/ }))
    const done = await within(dialog).findByRole('region', { name: 'Deleted entities' })
    expect(within(done).getAllByRole('listitem')).toHaveLength(types.length)
    expect(done).toHaveTextContent('Sensor: 13 entities deleted')
    expect(done).toHaveTextContent('Component: 18 entities deleted')
  })

  test('delete by type: no "Select all types" for a single type', async () => {
    const user = userEvent.setup()
    render(<DeleteByTypeDialog open types={['https://example.org/Only']} onClose={() => {}} onDeleted={() => {}} />)
    const dialog = screen.getByRole('dialog', { name: 'Delete entities by type' })
    expect(within(dialog).queryByRole('checkbox', { name: 'Select all types' })).toBeNull()
    await user.click(within(dialog).getAllByRole('checkbox')[0])
    expect(within(dialog).getByRole('button', { name: 'Delete entities…' })).toBeEnabled()
  })
})

describe('live updates', () => {
  afterEach(() => vi.useRealTimers())

  test('a changed value appears without reload and is highlighted briefly', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    openEntity(SENSOR)
    writeControls({ speed: 10 })
    await waitFor(() => expect(attribute('value')).not.toBeNull())
    expect(await screen.findByText('Live updates working')).toBeVisible()
    const before = entityStored(SENSOR).value.value
    await act(() => vi.advanceTimersByTimeAsync(LIVE_UPDATE_MS / 10 + 50))
    const after = entityStored(SENSOR).value.value
    expect(after).not.toBe(before)
    await waitFor(() => expect(attribute('value')).toHaveTextContent(`value[live] = Value of value: ${after} l/min`))
    expect(lineOf('value')).toHaveClass('attr-line--changed')
    expect(within(attribute('value')).getByText('Updated')).toBeVisible()
    writeControls({ liveUpdates: 'unavailable' })
    await act(() => vi.advanceTimersByTimeAsync(HIGHLIGHT_MS + 50))
    expect(lineOf('value')).not.toHaveClass('attr-line--changed')
  })

  test('every expanded node receives live updates', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    const OTHER = 'urn:ngsi-ld:Sensor:chiller-01-coolant-temperature'
    openEntity(SENSOR, '?type=Sensor')
    writeControls({ speed: 10 })
    await screen.findByText('Live updates working')
    await user.click(await screen.findByRole('button', { name: 'Process chiller 01 coolant temperature' }))
    await waitFor(() => expect(attribute('value', node(OTHER))).not.toBeNull())
    await act(() => vi.advanceTimersByTimeAsync(LIVE_UPDATE_MS / 10 + 50))
    await waitFor(() => expect(lineOf('value', node(OTHER))).toHaveClass('attr-line--changed'))
    expect(lineOf('value', node(SENSOR))).toHaveClass('attr-line--changed')
  })

  test('an entity expanded in place under a relationship receives live updates too', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    openEntity(CHILLER)
    store.update((s) => {
      s.entities.find((e) => e.id === CHILLER).monitoredBy = { type: 'Relationship', object: SENSOR }
      return s
    })
    writeControls({ speed: 10 })
    await screen.findByText('Live updates working')
    await waitFor(() => expect(attribute('monitoredBy')).not.toBeNull())
    await user.click(within(attribute('monitoredBy')).getByRole('button', { name: `Expand ${SENSOR} in place` }))
    const nested = await waitFor(() => {
      const el = attribute('monitoredBy').querySelector(`.attr-line__nested [data-entity="${SENSOR}"]`)
      expect(attribute('value', el)).not.toBeNull()
      return el
    })
    await act(() => vi.advanceTimersByTimeAsync(LIVE_UPDATE_MS / 10 + 50))
    const after = entityStored(SENSOR).value.value
    await waitFor(() => expect(attribute('value', nested)).toHaveTextContent(`${after} l/min`))
    expect(lineOf('value', nested)).toHaveClass('attr-line--changed')
  })

  test('when live updates cannot be delivered the indicator says so and the explorer keeps working', async () => {
    const user = userEvent.setup()
    open(`${paths.explorer()}?type=Machine`, { liveUpdates: 'unavailable' })
    expect(await screen.findByText('Live updates unavailable')).toBeVisible()
    await waitFor(async () => expect(await nodeHeadings()).toHaveLength(8))
    await user.click(screen.getByRole('button', { name: 'Laser cutter 01' }))
    await waitFor(() => expect(attribute('status', node('urn:ngsi-ld:Machine:laser-cutter-01'))).not.toBeNull())
  })

  test('live updates can be switched off', async () => {
    const user = userEvent.setup()
    openEntity(SENSOR)
    await screen.findByText('Live updates working')
    await user.click(screen.getByLabelText('Live updates'))
    expect(screen.getByText('Live updates off')).toBeVisible()
  })
})

describe('latest recorded state of an attribute', () => {
  const states = { 'https://x.example/temp': { deleted: true, observedAt: 't' }, 'status': { deleted: false, observedAt: 't' } }

  test.each([
    ['status', states.status],
    ['https://x.example/temp', states['https://x.example/temp']],
    ['temp', states['https://x.example/temp']],
    ['other', null],
  ])('%s', (name, expected) => expect(statusOf(states, name)).toEqual(expected))

  test('nothing recorded', () => expect(statusOf(undefined, 'a')).toBeNull())
})

describe('limits on what was searched', () => {
  test('a search that stopped early says so', async () => {
    renderApp({ path: '/explorer?type=Sensor&q=value%3E-100', controls: { authEnabled: false, searchCap: 3 } })
    const status = await screen.findByText(/Only the first 3 of \d+ entities were searched/)
    expect(status).toHaveAttribute('role', 'status')
  })

  test('without a limit nothing is said', async () => {
    renderApp({ path: '/explorer?type=Sensor&q=value%3E-100', controls: { authEnabled: false } })
    await screen.findByRole('list', { name: 'Matching entities' })
    expect(screen.queryByText(/entities were searched/)).toBeNull()
  })
})

describe('value editor, Enter straight after picking a suggestion', () => {
  test('saves the picked value: the second Enter does not pick again', async () => {
    const saved = []
    render(<ValueEditor label="status" initial="running" entityType="Machine" attribute="status" onSave={(v) => { saved.push(v); return Promise.resolve() }} onCancel={() => {}} />)
    const option = await screen.findAllByRole('option')
    const input = screen.getByRole('combobox')
    const press = (key) => input.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }))
    // Outside act, as in a browser: effects scheduled by the first key may not have run at the second.
    const environment = globalThis.IS_REACT_ACT_ENVIRONMENT
    globalThis.IS_REACT_ACT_ENVIRONMENT = false
    try {
      press('ArrowDown')
      await new Promise((resolve) => { setTimeout(resolve, 0) })
      flushSync(() => press('Enter'))
      press('Enter')
    } finally {
      globalThis.IS_REACT_ACT_ENVIRONMENT = environment
    }
    await waitFor(() => expect(saved).toEqual([option[0].textContent]))
  })
})

describe('history button', () => {
  test('is offered for an attribute the store holds, with no observation time of its own', () => {
    const attr = { type: 'Property', value: 1 }
    expect(hasHistory(attr)).toBe(false)
    expect(hasHistory(attr, true)).toBe(true)
    expect(hasHistory({ type: 'Relationship', object: 'urn:a' }, true)).toBe(true)
    expect(hasHistory({ type: 'GeoProperty', value: {} }, true)).toBe(false)
    expect(hasHistory([attr], true)).toBe(false)
  })
})

describe('comparing attribute values', () => {
  test('same values in any member order, and differences at any depth', () => {
    expect(sameValue({ a: 1, b: { c: [1, 2] } }, { b: { c: [1, 2] }, a: 1 })).toBe(true)
    expect(sameValue({ a: 1 }, { a: 2 })).toBe(false)
    expect(sameValue({ a: { b: 1 } }, { a: { b: 2 } })).toBe(false)
    expect(sameValue({ a: 1 }, { a: 1, b: 2 })).toBe(false)
    expect(sameValue([1], { 0: 1 })).toBe(false)
    expect(sameValue(undefined, { a: 1 })).toBe(false)
  })
})

describe('paging, attributes to return and has-attribute', () => {
  const kind = 'PagedThing'
  const things = (n = 23) => Array.from({ length: n }, (_, i) => ({
    id: `urn:test:paged:${String(i).padStart(2, '0')}`,
    type: kind,
    n: { type: 'Property', value: i },
    ...(i % 3 === 0 ? { mark: { type: 'Property', value: 'x' } } : {}),
  }))
  const ids = async () => (await nodeHeadings()).map((h) => h.closest('[data-entity]')?.getAttribute('data-entity'))

  test('pages forwards and backwards to the end, with the page in the URL', async () => {
    const user = userEvent.setup()
    const all = things()
    open(`${paths.explorer()}?type=${kind}&limit=10`)
    addEntities(...all)
    await user.click(await screen.findByRole('button', { name: 'Search' }))
    await waitFor(async () => expect(await nodeHeadings()).toHaveLength(10))
    expect(within(await listRegion()).getByText('Entities 1–10 of 23')).toBeVisible()
    const seen = await ids()
    await user.click(screen.getByRole('button', { name: 'Next page' }))
    await waitFor(() => expect(within(screen.getByRole('region', { name: 'Entities' })).getByText('Entities 11–20 of 23')).toBeVisible())
    expect(window.location.search).toContain('offset=10')
    seen.push(...await ids())
    await user.click(screen.getByRole('button', { name: 'Next page' }))
    await waitFor(() => expect(within(screen.getByRole('region', { name: 'Entities' })).getByText('Entities 21–23 of 23')).toBeVisible())
    seen.push(...await ids())
    expect(screen.getByRole('button', { name: 'Next page' })).toBeDisabled()
    expect(seen).toEqual(all.map((e) => e.id))
    await user.click(screen.getByRole('button', { name: 'Previous page' }))
    await waitFor(() => expect(within(screen.getByRole('region', { name: 'Entities' })).getByText('Entities 11–20 of 23')).toBeVisible())
  })

  test('a URL with a page opens that page, and a new query starts at the first', async () => {
    const user = userEvent.setup()
    open(`${paths.explorer()}?type=${kind}&limit=10&offset=20`)
    addEntities(...things())
    await user.click(await screen.findByRole('button', { name: 'Search' }))
    await waitFor(async () => expect(await nodeHeadings()).toHaveLength(10))
    expect(window.location.search).not.toContain('offset=')
  })

  test('the page from the URL is shown', async () => {
    renderAppWith(() => addEntities(...things()), { path: `${paths.explorer()}?type=${kind}&limit=10&offset=20`, controls })
    await waitFor(async () => expect(await nodeHeadings()).toHaveLength(3))
    expect(within(await listRegion()).getByText('Entities 21–23 of 23')).toBeVisible()
  })

  test('has attribute lists only entities that have it, each whole', async () => {
    const user = userEvent.setup()
    renderAppWith(() => addEntities(...things()), { path: `${paths.explorer()}?type=${kind}&limit=50`, controls })
    await moreFilters(user)
    const has = await screen.findByLabelText('Has attribute')
    await waitFor(() => expect(offered(has)).toContain('mark'))
    await user.type(has, 'mark')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    await waitFor(async () => expect(await nodeHeadings()).toHaveLength(8))
    expect(window.location.search).toContain('hasAttr=mark')
    const found = await entities.queryEntities({ type: kind, hasAttr: 'mark', limit: 50 })
    expect(found.every((e) => 'mark' in e && 'n' in e)).toBe(true)
  })

  test('attributes to return keep only those attributes', async () => {
    const user = userEvent.setup()
    renderAppWith(() => addEntities(...things()), { path: `${paths.explorer()}?type=${kind}&limit=50`, controls })
    await moreFilters(user)
    const select = await screen.findByLabelText('Attributes to return')
    await waitFor(() => expect(offered(select)).toContain('mark'))
    await user.type(select, 'mark{Enter}')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    await waitFor(async () => expect(await nodeHeadings()).toHaveLength(8))
    expect(window.location.search).toContain('attrs=mark')
    const found = await entities.queryEntities({ type: kind, attrs: 'mark', limit: 50 })
    expect(found.every((e) => Object.keys(e).sort().join() === 'id,mark,type')).toBe(true)
  })

  test('the import dialog says that import replaces, and re-importing without an attribute removes it', async () => {
    const user = userEvent.setup()
    open(paths.explorer())
    await user.click(await screen.findByRole('button', { name: 'Import…' }))
    const dialog = await screen.findByRole('dialog', { name: 'Import entities' })
    const doc = [{ id: MACHINE, type: 'Machine', name: { type: 'Property', value: 'Renamed' } }]
    const file = new File([JSON.stringify(doc)], 'machine.json', { type: 'application/json' })
    await user.upload(within(dialog).getByLabelText('File with NGSI-LD entities (JSON)'), file)
    expect(await within(dialog).findByText(/Import replaces:/)).toBeVisible()
    expect(Object.keys(entityStored(MACHINE)).length).toBeGreaterThan(3)
    await user.click(within(dialog).getByRole('button', { name: /^Import 1 entities$/ }))
    expect(await within(dialog).findByText(/Import finished: 0 created, 1 updated, 0 failed/)).toBeVisible()
    expect(Object.keys(entityStored(MACHINE)).sort()).toEqual(['id', 'name', 'type'])
  })
})

describe('time series ahead of the broker', () => {
  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  test('compares the instants, whatever their notation, and a later deletion wins', () => {
    const at = (observedAt, datasetId) => ({ observedAt, datasetId })
    expect(timeSeriesAhead({ deleted: false, observedAt: '2026-11-15T11:42:09.221+00:00' }, at('2026-11-15T11:42:09.221Z'))).toBeNull()
    expect(timeSeriesAhead({ deleted: false, observedAt: '2026-11-15T11:42:41.093+00:00' }, at('2026-11-15T11:42:09.221Z'))).toBe('newer')
    expect(timeSeriesAhead({ deleted: false, observedAt: '2026-11-15T11:40:00+00:00' }, at('2026-11-15T11:42:09.221Z'))).toBeNull()
    expect(timeSeriesAhead({ deleted: true, observedAt: '2026-11-15T11:50:00+00:00' }, at('2026-11-15T11:42:09.221Z'))).toBe('deleted')
    expect(timeSeriesAhead(null, at('2026-11-15T11:42:09.221Z'))).toBeNull()
    expect(timeSeriesAhead({ deleted: false, observedAt: '2026-11-15T11:42:41Z' }, at(undefined))).toBeNull()
  })

  test('each instance is compared with its own dataset: the default one deleted leaves another one unmarked', () => {
    const state = {
      deleted: true,
      observedAt: '2026-11-15T11:15:18.21+00:00',
      datasets: {
        '@none': { deleted: true, observedAt: '2026-11-15T11:15:18.21+00:00' },
        'urn:d:sensor1': { deleted: false, observedAt: '2026-11-15T11:15:17.357+00:00' },
      },
    }
    expect(timeSeriesAhead(state, { datasetId: 'urn:d:sensor1', observedAt: '2026-11-15T11:15:17.357Z' })).toBeNull()
    expect(timeSeriesAhead(state, { observedAt: '2026-11-14T16:21:45.81Z' })).toBe('deleted')
    expect(timeSeriesAhead(state, { datasetId: 'urn:d:other', observedAt: '2026-11-15T11:00:00Z' })).toBeNull() // no row for this instance
    // Deleted, then written again: the value shown is later than the deletion, so the time series lags.
    expect(timeSeriesAhead(state, { observedAt: '2026-11-15T11:20:00Z' })).toBeNull()
    expect(timeSeriesAhead({ deleted: true, observedAt: '2026-11-15T11:15:18Z' }, { observedAt: '2026-11-15T11:15:18Z' })).toBe('deleted')
    expect(timeSeriesAhead({ deleted: true, observedAt: '2026-11-15T11:15:18Z' }, {})).toBe('deleted')
  })

  test('a newer value in the time series is marked beside the value, which is shown faint', async () => {
    const shown = entityStored(SENSOR).value.observedAt
    const later = new Date(Date.parse(shown) + 60_000).toISOString().replace('Z', '+00:00')
    vi.spyOn(entities, 'getAttributeStatus').mockResolvedValue({ value: { deleted: false, observedAt: later } })
    openEntity(SENSOR)
    const mark = await waitFor(() => within(attribute('value')).getByRole('img', { name: /^The time series holds a more recent value/ }))
    expect(mark).toHaveAttribute('title', mark.getAttribute('aria-label'))
    expect(mark).toHaveAttribute('tabindex', '0')
    expect(lineOf('value')).toHaveClass('attr-line--behind')
  })

  test('an attribute the time series records as deleted is marked', async () => {
    // Deleted after the value shown was observed.
    vi.spyOn(entities, 'getAttributeStatus').mockResolvedValue({ value: { deleted: true, observedAt: new Date(Date.now() + 3_600_000).toISOString() } })
    openEntity(SENSOR)
    await waitFor(() => expect(within(attribute('value')).getByRole('img', { name: /time series records it as deleted/ })).toBeVisible())
  })

  test('after a save the time-series state is read again, so the mark follows the save', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    const shown = entityStored(SENSOR).value.observedAt
    const later = new Date(Date.parse(shown) + 60_000).toISOString()
    const status = vi.spyOn(entities, 'getAttributeStatus').mockResolvedValue({ value: { deleted: false, observedAt: later } })
    openEntity(SENSOR)
    await waitFor(() => expect(lineOf('value')).toHaveClass('attr-line--behind'))
    const reads = status.mock.calls.length
    await user.click(within(attribute('value')).getByRole('button', { name: 'Edit value' }))
    const input = screen.getByRole('combobox', { name: 'New value of value' })
    await user.clear(input)
    await user.type(input, '12.5')
    await user.click(screen.getByRole('button', { name: 'Save value' }))
    // The save itself reads again at once, which can be before the time series has recorded it:
    // one more read follows a moment later.
    await act(() => vi.advanceTimersByTimeAsync(500))
    // Now the time series has recorded the saved value.
    status.mockResolvedValue({ value: { deleted: false, observedAt: entityStored(SENSOR).value.observedAt ?? null } })
    const afterSave = status.mock.calls.length
    expect(afterSave).toBeGreaterThanOrEqual(reads)
    await act(() => vi.advanceTimersByTimeAsync(1700))
    await waitFor(() => expect(status.mock.calls.length).toBeGreaterThan(afterSave))
    await waitFor(() => expect(lineOf('value')).not.toHaveClass('attr-line--behind'))
    // And once more a little later, for a store that takes longer to record it.
    const second = status.mock.calls.length
    await act(() => vi.advanceTimersByTimeAsync(4100))
    await waitFor(() => expect(status.mock.calls.length).toBeGreaterThan(second))
  })

  test('a live update with a value as recent as the time series removes the mark', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    // Just after the value shown when first read: any live update is observed later still.
    let recorded = null
    vi.spyOn(entities, 'getAttributeStatus').mockImplementation(async () => {
      recorded ??= new Date(Date.parse(entityStored(SENSOR).value.observedAt) + 1).toISOString()
      return { value: { deleted: false, observedAt: recorded } }
    })
    openEntity(SENSOR)
    await waitFor(() => expect(lineOf('value')).toHaveClass('attr-line--behind'))
    const before = entityStored(SENSOR).value.observedAt
    await act(() => vi.advanceTimersByTimeAsync(LIVE_UPDATE_MS + 50))
    expect(entityStored(SENSOR).value.observedAt).not.toBe(before)
    await waitFor(() => expect(lineOf('value')).not.toHaveClass('attr-line--behind'))
    expect(within(attribute('value')).queryByRole('img', { name: /time series/ })).toBeNull()
  })

  test('deleting an attribute reads the time-series state again a moment later', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    const status = vi.spyOn(entities, 'getAttributeStatus')
    openEntity(MACHINE)
    await waitFor(() => expect(attribute('manufacturer')).not.toBeNull())
    await user.click(screen.getByRole('button', { name: 'Delete manufacturer' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(attribute('manufacturer')).toBeNull())
    await act(() => vi.advanceTimersByTimeAsync(500))
    const afterDelete = status.mock.calls.length
    await act(() => vi.advanceTimersByTimeAsync(1700))
    await waitFor(() => expect(status.mock.calls.length).toBeGreaterThan(afterDelete))
  })

  test('nothing is marked while the time series holds the value shown', async () => {
    openEntity(SENSOR)
    await waitFor(() => expect(attribute('value')).not.toBeNull())
    await act(async () => {})
    expect(document.querySelector('.attr-line--behind')).toBeNull()
  })
})
