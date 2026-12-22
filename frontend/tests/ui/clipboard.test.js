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

import { afterEach, vi } from 'vitest'
import { copyText } from '../../src/ui/clipboard'

const original = Object.getOwnPropertyDescriptor(globalThis.navigator, 'clipboard')

afterEach(() => {
  if (original) Object.defineProperty(globalThis.navigator, 'clipboard', original)
  vi.restoreAllMocks()
  delete document.execCommand
})

test('copies with the Clipboard API where there is one', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined)
  Object.defineProperty(globalThis.navigator, 'clipboard', { value: { writeText }, configurable: true })
  expect(await copyText('urn:ifric:x')).toBe(true)
  expect(writeText).toHaveBeenCalledWith('urn:ifric:x')
})

test('without the Clipboard API (plain HTTP) it copies a selected hidden field, and focus goes back', async () => {
  Object.defineProperty(globalThis.navigator, 'clipboard', { value: undefined, configurable: true })
  const copied = []
  document.execCommand = vi.fn((command) => { copied.push([command, document.querySelector('textarea')?.value]); return true })
  const button = document.createElement('button')
  document.body.appendChild(button)
  button.focus()
  expect(await copyText('urn:ifric:x')).toBe(true)
  expect(copied).toEqual([['copy', 'urn:ifric:x']])
  expect(document.querySelector('textarea')).toBeNull()
  expect(document.activeElement).toBe(button)
})

test('when neither works it says so', async () => {
  Object.defineProperty(globalThis.navigator, 'clipboard', { value: { writeText: () => Promise.reject(new Error('denied')) }, configurable: true })
  document.execCommand = vi.fn(() => false)
  expect(await copyText('x')).toBe(false)
})
