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

import '@testing-library/jest-dom/vitest'
import { afterEach, vi } from 'vitest'
import { cleanup } from '@testing-library/react'
import { forgetPaths } from '../src/app/lastPath'
import { registry } from '../src/features/explorer/prefixes'
import { resetExplorerState } from '../src/features/explorer/store'
import { resetAlertsState } from '../src/features/alerts/kept'

// jsdom does not implement scrolling.
window.scrollTo = () => {}

afterEach(() => {
  cleanup()
  // Every test starts with fresh spies: since vitest 4, vi.spyOn on a method that
  // is a spy already returns that spy, with the calls of the tests before.
  vi.restoreAllMocks()
  localStorage.clear()
  sessionStorage.clear()
  forgetPaths()
  resetExplorerState()
  resetAlertsState()
  registry.reset()
})
