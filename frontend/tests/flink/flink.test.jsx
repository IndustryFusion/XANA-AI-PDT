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
import { vi } from 'vitest'
import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { areas } from '../../src/data'
import { writeControls } from '../../src/data/sources/mock/controls'
import { renderApp } from '../helpers'

const open = (streaming = {}, controls = {}) =>
  renderApp({ path: '/flink', controls: { authEnabled: false, streaming, ...controls } })
// The pane each section is on: Health is shown first.
const PANE = { Cluster: 'Health', Kafka: 'Health', Jobs: 'Deployment' }

/** Chooses a pane unless it is shown. */
async function show(label) {
  const tab = await screen.findByRole('tab', { name: label })
  if (tab.getAttribute('aria-selected') !== 'true') await userEvent.click(tab)
}

async function region(name) {
  await show(PANE[name])
  return screen.findByRole('region', { name })
}

/** The Kafka section with its topics and consumers shown. */
async function kafka() {
  const section = await region('Kafka')
  await within(section).findByTestId('kafka-health')
  const summary = within(section).queryByText('Topics and consumers')
  if (summary && !summary.closest('details').open) await userEvent.click(summary)
  return section
}

async function jobs() {
  const section = await region('Jobs')
  await within(section).findByRole('table', { name: 'Jobs' })
  return section
}

/** The Cluster section with the verdict on stream processing shown: the one place it is. */
async function health() {
  const section = await region('Cluster')
  await within(section).findByTestId('stream-health')
  return section
}

describe('Flink area', () => {
  test('open: cluster, jobs and Kafka, with the time of the reading', async () => {
    open()
    const cluster = await region('Cluster')
    expect(await within(cluster).findByText('1.20.4')).toBeVisible()
    expect(within(cluster).getByTestId('taskmanager-count')).toHaveTextContent('2')
    expect(within(cluster).getByTestId('slots')).toHaveTextContent('6 slots, 2 free')
    expect(within(cluster).getAllByTestId('taskmanager')).toHaveLength(2)
    expect(within(cluster).getAllByTestId('taskmanager')[0]).toHaveTextContent(/3 slots, 1 free/)
    expect(within(cluster).getAllByTestId('taskmanager')[0]).toHaveTextContent(/2\.4 GB/)
    expect(within(await health()).getByTestId('stream-health')).toHaveTextContent('Stream processing: Healthy')
    const section = await jobs()
    const table = within(section).getByRole('table', { name: 'Jobs' })
    expect(within(table).getByText('Core Services')).toBeVisible()
    expect(within(table).getByText('iff/shacl-validation')).toBeVisible()
    expect(within(section).getByTestId('finished-jobs')).toHaveTextContent('31 earlier finished jobs')
    const lag = await kafka()
    expect(within(lag).getByTestId('kafka-health')).toHaveTextContent('Kafka: HealthyAll consumers keep up, on 10 topics')
    expect(within(lag).getByText('iff.alerts')).toBeVisible()
    expect(screen.getAllByText(/Read at/).length).toBeGreaterThan(0)
  })

  test('layout: the cluster left of Kafka in the Health pane; the jobs in the Deployment pane', async () => {
    open()
    const cluster = await region('Cluster')
    const top = cluster.parentElement
    expect(top).toHaveClass('flink__top')
    expect([...top.children]).toEqual([cluster, await region('Kafka')])
    expect(screen.queryByRole('region', { name: 'Jobs' })).toBeNull()
    expect(within(cluster).getByTestId('stream-health')).toHaveTextContent('Stream processing: Healthy')
    await region('Jobs')
    expect(screen.queryByRole('region', { name: 'Cluster' })).toBeNull()
  })

  test('no TaskManager: 0 TaskManagers and 0 slots, marked as a problem', async () => {
    const original = areas.streaming.getFlinkOverview
    const overview = vi.spyOn(areas.streaming, 'getFlinkOverview').mockImplementation(async (...args) => {
      const answer = await original(...args)
      return { ...answer, cluster: { ...answer.cluster, taskmanagers: 0, slotsTotal: 0, slotsFree: 0, taskmanagerList: [] } }
    })
    try {
      open()
      const cluster = await region('Cluster')
      const count = await within(cluster).findByTestId('taskmanager-count')
      expect(count).toHaveTextContent(/^0$/)
      expect(count.querySelector('[data-status="unhealthy"]')).not.toBeNull()
      expect(within(cluster).getByTestId('slots')).toHaveTextContent('0 slots, 0 free')
      expect(within(cluster).queryAllByTestId('taskmanager')).toHaveLength(0)
    } finally {
      overview.mockRestore()
    }
  })

  test('only Core Services: degraded, with the reason', async () => {
    open({ validationStopped: true })
    const section = await health()
    expect(within(section).getByTestId('stream-health')).toHaveTextContent('Stream processing: Degraded')
    expect(within(section).getByText('SHACL validation is not running.')).toBeVisible()
  })

  test('Core Services stopped: unhealthy, and the cancelled job stays listed', async () => {
    open({ coreStopped: true })
    expect(within(await health()).getByTestId('stream-health')).toHaveTextContent('Stream processing: Unhealthy')
    const section = await jobs()
    const core = within(section).getByText('Core Services').closest('tr')
    expect(within(core).getByText('Canceled')).toBeVisible()
  })

  test('running again: after the next reading the health is healthy, and the reason is gone', async () => {
    open({ coreStopped: true })
    const section = await health()
    expect(within(section).getByTestId('stream-health')).toHaveTextContent('Stream processing: Unhealthy')
    writeControls({ streaming: {} })
    await userEvent.click(screen.getByRole('button', { name: 'Read again' }))
    await waitFor(() => expect(within(section).getByTestId('stream-health')).toHaveTextContent('Stream processing: Healthy'))
    expect(within(section).queryByText(/Core Services is not running/)).toBeNull()
  })

  test('Flink not reachable: unhealthy, with what was tried; Kafka lag still shown', async () => {
    open({ flinkDown: true })
    const section = await health()
    expect(within(section).getByTestId('stream-health')).toHaveTextContent('Stream processing: Unhealthy')
    expect(within(section).getByTestId('stream-health-reason')).toHaveTextContent("Flink can't be reached (ConnectError).")
    expect(within(section).getByText('http://flink-deployment-rest.iff.svc.cluster.local:8081')).toBeVisible()
    expect(within(section).getByRole('button', { name: 'Retry' })).toBeVisible()
    // The Jobs section shows the error, and no verdict of its own.
    const jobsSection = await region('Jobs')
    expect(await within(jobsSection).findByText(/Flink can't be reached/)).toBeVisible()
    expect(within(jobsSection).queryByTestId('stream-health')).toBeNull()
    expect(within(jobsSection).getByTestId('health-link')).toHaveAttribute('href', '#health')
    const lag = await kafka()
    expect(within(lag).getByText('iff.alerts')).toBeVisible()
  })

  test('Kafka down: its section shows the error and what was tried; cluster and jobs still shown', async () => {
    open({ kafkaDown: true })
    const lag = await region('Kafka')
    expect(await within(lag).findByText(/Kafka can't be read/)).toBeVisible()
    expect(within(lag).getByTestId('kafka-health')).toHaveTextContent('Kafka: Unhealthy')
    expect(within(lag).getByText('my-cluster-kafka-bootstrap.iff.svc.cluster.local:9092')).toBeVisible()
    expect(await within(await region('Cluster')).findByText('1.20.4')).toBeVisible()
    await jobs()
  })

  test('Kafka back: after the next reading the indicator shows the new reading, and the error is gone', async () => {
    open({ kafkaDown: true })
    const lag = await region('Kafka')
    expect(await within(lag).findByText(/Kafka can't be read/)).toBeVisible()
    writeControls({ streaming: {} })
    await userEvent.click(screen.getByRole('button', { name: 'Read again' }))
    await waitFor(() => expect(within(lag).getByTestId('kafka-health')).toHaveTextContent('Kafka: Healthy'))
    expect(within(lag).queryByText(/Kafka can't be read/)).toBeNull()
  })

  test('backpressure: the job shows its worst level, the vertices on request, the worst first', async () => {
    open({ backpressure: true })
    const section = await jobs()
    const core = within(section).getByText('Core Services').closest('tr')
    expect(await within(core).findByText('High')).toBeVisible()
    await userEvent.click(within(core).getByRole('button', { name: 'Vertices of Core Services' }))
    const vertices = await within(section).findByRole('table', { name: 'Vertices of Core Services' })
    const rows = within(vertices).getAllByRole('row').slice(1)
    expect(within(rows[0]).getByText('High')).toBeVisible()
    expect(rows[0]).toHaveTextContent('90%')
  })

  test('Kafka healthy: one indicator; topics and consumers only when expanded', async () => {
    open()
    const section = await region('Kafka')
    expect(await within(section).findByTestId('kafka-health')).toHaveTextContent('Kafka: Healthy')
    expect(within(section).getByText('iff.alerts')).not.toBeVisible()
    await userEvent.click(within(section).getByText('Topics and consumers'))
    expect(within(section).getByText('iff.alerts')).toBeVisible()
    expect(within(section).getByTestId('grace')).toHaveTextContent('at least 100 records behind where the topic ended 30 s earlier, in 3 readings in a row')
  })

  test('a small, steady lag within the grace is not behind (iff.alerts.bulk read by Core Services)', async () => {
    open()
    const lag = await kafka()
    const bulk = within(lag).getByText('iff.alerts.bulk').closest('[data-topic]')
    const [core] = within(bulk).getAllByTestId('consumer')
    expect(core).toHaveTextContent('Up to date')
    expect(core).toHaveTextContent('13')
  })

  test('lag: degraded with the consumers behind named; in the details behind first, marked; a topic nobody reads says so', async () => {
    open({ lag: true })
    const section = await region('Kafka')
    expect(await within(section).findByTestId('kafka-health')).toHaveTextContent('Kafka: Degraded3 consumers are behind')
    const behind = within(section).getAllByTestId('behind')
    expect(behind[0]).toHaveTextContent('alertakafkabridge · Consumer group on iff.alerts1,250 records')
    expect(behind[1]).toHaveTextContent('iff/shacl-validation · Flink job on iff.ngsild.attributes340 records')
    expect(behind[2]).toHaveTextContent('iff/shacl-validation · Flink job on iff.ngsild.flink.constraint-table340 records')
    const lag = await kafka()
    const alerts = lag.querySelector('[data-topic="iff.alerts"]')
    const consumers = within(alerts).getAllByTestId('consumer')
    expect(consumers[0]).toHaveTextContent('alertakafkabridge')
    expect(consumers[0]).toHaveTextContent('Behind')
    expect(consumers[0]).toHaveTextContent('1,250')
    const idle = lag.querySelector('[data-topic="scorpio.registry"]')
    expect(within(idle).getByText('No consumer')).toBeVisible()
    const flink = lag.querySelector('[data-topic="iff.ngsild.attributes"]')
    expect(within(flink).getAllByText(/Flink job/)).toHaveLength(2)
  })

  test('read-only: in no pane an action but reading again and showing vertices', async () => {
    open()
    const page = () => screen.getByRole('heading', { name: 'Flink', level: 1 }).closest('.page')
    const names = () => within(page()).getAllByRole('button').map((b) => b.getAttribute('aria-label') ?? b.textContent)
    await kafka()
    await jobs()
    await within(await region('Jobs')).findAllByRole('button', { name: /Vertices of / })
    await show('Logs')
    await screen.findByRole('region', { name: 'Job exceptions and restarts' })
    for (const label of ['Health', 'Deployment', 'Logs']) {
      await show(label)
      for (const name of names()) expect(name).toMatch(/^(Vertices of |Read again)/)
    }
  })

  test('read again: every section is read fresh', async () => {
    const overview = vi.spyOn(areas.streaming, 'getFlinkOverview')
    const lag = vi.spyOn(areas.streaming, 'getKafkaLag')
    open()
    await kafka()
    await userEvent.click(screen.getByRole('button', { name: 'Read again' }))
    await waitFor(() => expect(overview).toHaveBeenCalledWith({ fresh: true }))
    expect(lag).toHaveBeenCalledWith({ fresh: true })
    overview.mockRestore()
    lag.mockRestore()
  })

  test('refresh: read again every 15 seconds, keeping what is shown meanwhile', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      const overview = vi.spyOn(areas.streaming, 'getFlinkOverview')
      open()
      await health()
      const before = overview.mock.calls.length
      await act(async () => { await vi.advanceTimersByTimeAsync(15_000) })
      expect(overview.mock.calls.length).toBeGreaterThan(before)
      expect(screen.getByTestId('stream-health')).toBeVisible()
      overview.mockRestore()
    } finally {
      vi.useRealTimers()
    }
  })

  test.each([
    ['Flink up, both jobs running', 'Healthy', {}],
    ['only Core Services running', 'Degraded', { validationStopped: true }],
    ['Flink down', 'Unhealthy', { flinkDown: true }],
  ])('one verdict, shown once: %s gives %s in the Cluster section and none in the Jobs section', async (_, verdict, streaming) => {
    open(streaming)
    const cluster = await health()
    expect(within(cluster).getAllByTestId('stream-health')).toHaveLength(1)
    expect(within(cluster).getByTestId('stream-health')).toHaveTextContent(`Stream processing: ${verdict}`)
    const section = await region('Jobs')
    await within(section).findByTestId('health-link')
    expect(within(section).queryByTestId('stream-health')).toBeNull()
    expect(screen.queryAllByTestId('stream-health')).toHaveLength(0) // the Health pane is hidden now
  })

  test('statement sets are not listed: the jobs\' states are enough', async () => {
    open()
    const section = await jobs()
    expect(within(section).queryByRole('table', { name: 'Statement sets' })).toBeNull()
    expect(within(section).queryByText('shacl-validation')).toBeNull()
  })
})
