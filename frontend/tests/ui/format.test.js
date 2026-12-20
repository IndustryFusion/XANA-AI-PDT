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

import { afterAll, beforeAll, describe, expect, test } from 'vitest'
import { formatDate, formatUtcDate, formatUtcTime } from '../../src/ui/format'

// The incident history shows its dates in UTC, the days its date filter matches (#178).
describe('UTC dates near midnight, in a time zone east of UTC', () => {
  const zone = process.env.TZ
  beforeAll(() => { process.env.TZ = 'Europe/Berlin' })
  afterAll(() => { if (zone === undefined) delete process.env.TZ; else process.env.TZ = zone })

  const late = '2026-11-03T23:30:00Z'

  test('the local date is already the next day, so the zone matters for this time', () => {
    expect(formatDate(late)).toMatch(/04/)
  })

  test('a closing date shows its UTC day and says UTC', () => {
    const text = formatUtcDate(late)
    expect(text).toMatch(/03/)
    expect(text).toMatch(/Nov/)
    expect(text).toMatch(/2026/)
    expect(text).toMatch(/ UTC$/)
    expect(text).not.toMatch(/04/)
  })

  test('a time shows its UTC hour and says UTC', () => {
    const text = formatUtcTime(late)
    expect(text).toMatch(/03/)
    // 23:30 in a 24-hour locale, 11:30 PM in a 12-hour one; in Berlin it would be 00:30 on the 4th
    expect(text).toMatch(/23:30|11:30\s?PM/)
    expect(text).not.toMatch(/04/)
    expect(text).toMatch(/ UTC$/)
  })

  test('no time gives no text', () => {
    expect(formatUtcDate(undefined)).toBe('')
    expect(formatUtcTime('')).toBe('')
  })
})
