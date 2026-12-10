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
// The Data Explorer's import takes a KMS package too: its main model is imported through the platform's deployer.
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { paths } from '../../src/app/router'
import { areas } from '../../src/data'
import { renderAppWith, signInMock } from '../helpers'

const open = (kms = {}) =>
  renderAppWith(signInMock, { path: `${paths.explorer()}?type=Machine`, controls: { authEnabled: true, kms } })
const zip = (name = 'example-1.1.0.kms.zip') => new File(['PK'], name, { type: 'application/zip' })

async function importDialog(options = {}) {
  const user = userEvent.setup(options)
  await user.click(await screen.findByRole('button', { name: 'Import…' }))
  return { user, dialog: screen.getByRole('dialog', { name: 'Import entities' }) }
}

async function dryRun(dialog) {
  const region = await within(dialog).findByRole('region', { name: 'KMS package' })
  await within(region).findByTestId('kms-dry-run', {}, { timeout: 3000 })
  return region
}

describe('import a KMS package into the Data Explorer', () => {
  test('a .kms.zip: uploaded, dry run with the counts, then the import with its progress and result', async () => {
    open()
    const { user, dialog } = await importDialog()
    const input = within(dialog).getByLabelText('File with NGSI-LD entities (JSON)')
    expect(input).toHaveAttribute('accept', expect.stringContaining('.zip'))
    expect(within(dialog).getByText('Or a KMS package (.kms.zip): its main model is imported.')).toBeVisible()
    await user.upload(input, zip())
    const region = await dryRun(dialog)
    expect(region).toHaveTextContent(/Imports the main model of example 1\.1\.0 \(sha256:/)
    expect(region).toHaveTextContent('its entities are created, or updated where they exist; their other attributes stay, and nothing else is changed or removed.')
    // A package merges: the JSON import's warning that it replaces entities is not shown.
    expect(within(dialog).queryByText(/Import replaces/)).toBeNull()
    expect(within(region).getByTestId('kms-count-entities')).toHaveTextContent('14')
    expect(within(region).getByTestId('kms-count-create')).toHaveTextContent('14')
    expect(within(region).getByTestId('kms-count-update')).toHaveTextContent('0')
    await user.click(within(region).getByRole('button', { name: 'Import' }))
    expect(within(dialog).getByRole('button', { name: 'Close (the import goes on)' })).toBeVisible()
    const result = await within(dialog).findByTestId('kms-result', {}, { timeout: 3000 })
    expect(result).toHaveTextContent('Succeeded')
    expect(within(dialog).getByTestId('kms-steps')).toHaveTextContent(/Completedlease.*Completedfetch.*Completedverify.*Completedimport/)
    await user.click(within(dialog).getByRole('button', { name: 'Done' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    const { actions, packages } = await areas.kms.getKmsState()
    expect(packages[0]).toMatchObject({ name: 'example', version: '1.1.0' })
    expect(actions[0]).toMatchObject({ target: 'model', action: 'import', dryRun: false, outcome: 'succeeded' })
  })

  test('a .kms.zip is verified before its dry run; a rejected one shows its problems and offers no import', async () => {
    open({ rejectVerify: true })
    const { user, dialog } = await importDialog()
    await user.upload(within(dialog).getByLabelText('File with NGSI-LD entities (JSON)'), zip())
    const region = await within(dialog).findByRole('region', { name: 'KMS package' })
    expect(await within(region).findByTestId('kms-verification')).toHaveTextContent('Verifying…')
    await waitFor(() => expect(within(region).getByTestId('kms-verification')).toHaveTextContent('Rejected'), { timeout: 4000 })
    expect(within(region).getByTestId('kms-problems')).toHaveTextContent('ex:Pump has no sh:NodeShape')
    expect(within(region).queryByTestId('kms-dry-run')).toBeNull()
    expect(within(region).queryByRole('button', { name: 'Import' })).toBeNull()
  })

  test('an uploaded package: chosen from the list; importing it again only updates', async () => {
    open()
    let { user, dialog } = await importDialog()
    await user.upload(within(dialog).getByLabelText('File with NGSI-LD entities (JSON)'), zip())
    let region = await dryRun(dialog)
    await user.click(within(region).getByRole('button', { name: 'Import' }))
    await within(dialog).findByTestId('kms-result', {}, { timeout: 3000 })
    await user.click(within(dialog).getByRole('button', { name: 'Done' }))
    ;({ user, dialog } = await importDialog())
    await user.click(within(dialog).getByLabelText('Uploaded KMS package'))
    await user.selectOptions(within(dialog).getByLabelText('KMS package'), within(dialog).getByRole('option', { name: /^example 1\.1\.0/ }))
    region = await dryRun(dialog)
    expect(within(region).getByTestId('kms-count-create')).toHaveTextContent('0')
    expect(within(region).getByTestId('kms-count-update')).toHaveTextContent('14')
  })

  test('busy: the dry run names the holder and offers no import', async () => {
    open({ busy: 'model' })
    const { user, dialog } = await importDialog()
    await user.upload(within(dialog).getByLabelText('File with NGSI-LD entities (JSON)'), zip())
    const region = await dryRun(dialog)
    expect(within(region).getByTestId('kms-dry-run')).toHaveTextContent(/Busy.*Another action holds this target/)
    expect(within(region).getByRole('button', { name: 'Import' })).toBeDisabled()
  })

  test('a file that is no package is refused with the reason', async () => {
    open()
    const { user, dialog } = await importDialog()
    await user.upload(within(dialog).getByLabelText('File with NGSI-LD entities (JSON)'), zip('notes.zip'))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('notes.zip was refused: The archive has no kms.yaml')
    expect(within(dialog).queryByRole('region', { name: 'KMS package' })).toBeNull()
  })

  test('without Factory-Admin or kms-admin: no KMS package, and a .zip is refused with the roles', async () => {
    open({ notAdmin: true, noImportRole: true })
    const { user, dialog } = await importDialog({ applyAccept: false })
    const input = within(dialog).getByLabelText('File with NGSI-LD entities (JSON)')
    await waitFor(() => expect(input).not.toHaveAttribute('aria-describedby'))
    expect(input.getAttribute('accept')).not.toContain('.zip')
    expect(within(dialog).queryByLabelText('Uploaded KMS package')).toBeNull()
    await user.upload(input, zip())
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('example-1.1.0.kms.zip was refused: Only an operator with the role Factory-Admin or kms-admin can do this.')
  })

  test('KMS deployment off: the import takes JSON only', async () => {
    open({ off: true })
    const { user, dialog } = await importDialog({ applyAccept: false })
    const input = within(dialog).getByLabelText('File with NGSI-LD entities (JSON)')
    await user.upload(input, zip())
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('example-1.1.0.kms.zip was refused: KMS deployment is off in this XANA.')
  })
})
