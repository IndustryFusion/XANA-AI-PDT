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
import { test, expect } from '@playwright/test'
import { presetControls, setControls } from './helpers'

test.beforeEach(async ({ page }) => {
  await presetControls(page, { authEnabled: false, streaming: {} })
})

test('the Flink area: cluster beside healthy jobs, one Kafka indicator; degraded and backpressured through the controls', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('navigation').getByRole('link', { name: 'Flink' }).click()
  await expect(page).toHaveURL(/\/flink$/)
  await expect(page.getByRole('heading', { name: 'Flink', level: 1 })).toBeVisible()

  const cluster = page.getByRole('region', { name: 'Cluster' })
  await expect(cluster.getByText('1.20.4')).toBeVisible()
  await expect(cluster.getByTestId('slots')).toHaveText('6 slots, 2 free')
  const jobs = page.getByRole('region', { name: 'Jobs' })
  await expect(jobs.getByTestId('stream-health')).toHaveText('Stream processing: Healthy')
  // The cluster left of the jobs.
  const [c, j] = [await cluster.boundingBox(), await jobs.boundingBox()]
  expect(c.x + c.width).toBeLessThanOrEqual(j.x)
  expect(Math.abs(c.y - j.y)).toBeLessThan(2)
  await expect(jobs.getByRole('table', { name: 'Statement sets' })).toHaveCount(0)
  const lag = page.getByRole('region', { name: 'Kafka' })
  await expect(lag.getByTestId('kafka-health')).toContainText('Kafka: Healthy')
  await expect(lag.locator('[data-topic="iff.alerts"]')).toBeHidden()
  await lag.getByText('Topics and consumers').click()
  await expect(lag.locator('[data-topic="iff.alerts"]')).toContainText('alertakafkabridge')
  await expect(lag.locator('[data-topic="iff.alerts.bulk"]')).toContainText('Up to date')

  await setControls(page, { streaming: { validationStopped: true, backpressure: true } })
  await page.getByRole('button', { name: 'Read again' }).click()
  await expect(jobs.getByTestId('stream-health')).toHaveText('Stream processing: Degraded')
  await expect(jobs.getByText('SHACL validation is not running.')).toBeVisible()
  await jobs.getByRole('button', { name: 'Vertices of Core Services' }).click()
  const vertices = jobs.getByRole('table', { name: 'Vertices of Core Services' })
  await expect(vertices.getByRole('row').nth(1)).toContainText('High')

  await page.reload()
  await expect(page.getByRole('heading', { name: 'Flink', level: 1 })).toBeVisible()
  await expect(jobs.getByTestId('stream-health')).toHaveText('Stream processing: Degraded')
})

test('Kafka unreachable: its section says what was tried, the rest stays', async ({ page }) => {
  await page.goto('/flink')
  const lag = page.getByRole('region', { name: 'Kafka' })
  await expect(lag.getByTestId('kafka-health')).toContainText('Kafka: Healthy')
  await setControls(page, { streaming: { lag: true } })
  await page.getByRole('button', { name: 'Read again' }).click()
  await expect(lag.getByTestId('kafka-health')).toContainText('Kafka: Degraded')
  await expect(lag.getByTestId('behind').first()).toContainText('alertakafkabridge')
  await setControls(page, { streaming: { kafkaDown: true } })
  await page.getByRole('button', { name: 'Read again' }).click()
  await expect(lag.getByText(/Kafka can't be read/)).toBeVisible()
  await expect(lag.getByTestId('kafka-health')).toHaveText('Kafka: Unhealthy')
  await expect(lag.getByTestId('probe')).toHaveText('my-cluster-kafka-bootstrap.iff.svc.cluster.local:9092')
  await expect(page.getByRole('region', { name: 'Jobs' }).getByTestId('stream-health')).toHaveText('Stream processing: Healthy')
})
