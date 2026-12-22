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
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { areas } from '../../src/data'
import { renderAppWith, signInMock } from '../helpers'

const open = (kms = {}, controls = {}) =>
  renderAppWith(signInMock, { path: '/flink#deployment', controls: { authEnabled: true, kms, ...controls } })
const section = () => screen.findByRole('region', { name: 'KMS packages' })
const target = async () => within(await section()).findByTestId('kms-target-validation')
const jobs = () => screen.findByRole('region', { name: 'Jobs' })
const dialog = () => screen.findByRole('dialog')

async function dryRunOf(button) {
  const user = userEvent.setup()
  await user.click(await within(await section()).findByRole('button', { name: button }))
  const d = await dialog()
  // A deploy offers its dry run as an option; an undeploy starts with it.
  const optional = within(d).queryByRole('button', { name: 'Dry run' })
  if (optional) await user.click(optional)
  await within(d).findByTestId('kms-dry-run', {}, { timeout: 3000 })
  return { user, d }
}

async function deployDialog(button) {
  const user = userEvent.setup()
  await user.click(await within(await section()).findByRole('button', { name: button }))
  return { user, d: await dialog() }
}

describe('KMS packages', () => {
  test('what the validation holds, the uploaded packages and the record', async () => {
    open()
    expect(await target()).toHaveTextContent(/Validation \(Flink\)example 0\.9\.0 sha256:999999999999….*Idle/)
    const s = await section()
    // The model is imported in the Data Explorer, not deployed here.
    expect(within(s).queryByText(/Data Explorer \(model\)/)).toBeNull()
    expect(within(s).getAllByTestId('kms-package')[0]).toHaveTextContent(/example 1\.0\.0.*by operator/)
    expect(within(s).getAllByTestId('kms-action')[0]).toHaveTextContent(/operator.*Dry run: Deploy to Validation \(Flink\).*example 1\.0\.0.*Succeeded/)
    expect(within(s).getByLabelText('Upload a package (.kms.zip)')).toBeVisible()
    expect(within(s).queryByRole('button', { name: /Undeploy/ })).toBeNull()
  })

  test('without kms-admin but allowed to import: upload, no deploy', async () => {
    open({ notAdmin: true })
    const s = await section()
    expect(await within(s).findByTestId('kms-no-deploy')).toHaveTextContent('Only an operator with the role kms-admin can deploy to the validation.')
    expect(within(s).queryByRole('button', { name: /Deploy|Undeploy/ })).toBeNull()
    expect(within(s).getByLabelText('Upload a package (.kms.zip)')).toBeVisible()
    await expect(areas.kms.startAction({ target: 'validation', action: 'undeploy' })).rejects.toMatchObject({ kind: 'unauthorized' })
  })

  test('without any role: the state only, and who may act', async () => {
    open({ notAdmin: true, noImportRole: true })
    const s = await section()
    expect(await within(s).findByTestId('kms-no-role')).toHaveTextContent('Only an operator with the role Factory-Admin or kms-admin can upload packages.')
    expect(within(s).queryByLabelText(/Upload/)).toBeNull()
    expect(within(s).queryByRole('button', { name: /^Remove / })).toBeNull()
  })

  test('an upload is checked and built once: Preparing…, then Ready to deploy; the check is recorded', async () => {
    const user = userEvent.setup()
    open()
    const s = await section()
    expect(await within(s).findByRole('columnheader', { name: 'Status' })).toBeVisible()
    await user.upload(await within(s).findByLabelText('Upload a package (.kms.zip)'), new File(['PK'], 'example-1.1.0.kms.zip', { type: 'application/zip' }))
    const row = async () => (await within(s).findAllByTestId('kms-package')).find((r) => r.textContent.includes('example 1.1.0'))
    expect(within(await row()).getByTestId('kms-status')).toHaveTextContent('Preparing…')
    expect(within(await row()).getByRole('button', { name: 'Deploy example 1.1.0 to Validation (Flink)…' })).toBeDisabled()
    await waitFor(async () => expect(within(await row()).getByTestId('kms-status')).toHaveTextContent('Ready to deploy'), { timeout: 4000 })
    expect(within(await row()).getByRole('button', { name: 'Deploy example 1.1.0 to Validation (Flink)…' })).toBeEnabled()
    expect(within(await row()).queryByRole('button', { name: /again$/ })).toBeNull()
    await waitFor(() => expect(within(s).getAllByTestId('kms-action')[0]).toHaveTextContent(/Verifyexample 1\.1\.0.*Succeeded/))
  })

  test('a rejected package shows its problems; it cannot be deployed, but can be removed', async () => {
    const user = userEvent.setup()
    open({ rejectVerify: true })
    const s = await section()
    await user.upload(await within(s).findByLabelText('Upload a package (.kms.zip)'), new File(['PK'], 'example-1.1.0.kms.zip', { type: 'application/zip' }))
    const row = async () => (await within(s).findAllByTestId('kms-package')).find((r) => r.textContent.includes('example 1.1.0'))
    await waitFor(async () => expect(within(await row()).getByTestId('kms-status')).toHaveTextContent('Rejected'), { timeout: 4000 })
    expect(within(await row()).getByTestId('kms-problems')).toHaveTextContent('error: ex:Pump has no sh:NodeShape (shacl.ttl)')
    const deploy = within(await row()).getByRole('button', { name: 'Deploy example 1.1.0 to Validation (Flink)…' })
    expect(deploy).toBeDisabled()
    expect(deploy).toHaveAttribute('title', 'The verification rejected this package.')
    expect(within(await row()).queryByRole('button', { name: /again$/ })).toBeNull()
    expect(within(await row()).getByRole('button', { name: 'Remove example 1.1.0…' })).toBeEnabled()
  })

  test('a check that could not run is a failed preparation, offered again', async () => {
    const user = userEvent.setup()
    open({ failVerify: true })
    const s = await section()
    await user.upload(await within(s).findByLabelText('Upload a package (.kms.zip)'), new File(['PK'], 'example-1.1.0.kms.zip', { type: 'application/zip' }))
    const row = async () => (await within(s).findAllByTestId('kms-package')).find((r) => r.textContent.includes('example 1.1.0'))
    await waitFor(async () => expect(within(await row()).getByTestId('kms-status')).toHaveTextContent(/Prepare failed.*could not fetch the package/), { timeout: 4000 })
    // Not prepared is not rejected: the deploy checks and builds the package itself.
    expect(within(await row()).getByRole('button', { name: 'Deploy example 1.1.0 to Validation (Flink)…' })).toBeEnabled()
    await user.click(within(await row()).getByRole('button', { name: 'Prepare example 1.1.0 again' }))
    await waitFor(async () => expect(within(await row()).getByTestId('kms-status')).toHaveTextContent('Preparing…'))
  })

  test('a check the platform refused to start: the upload stays, Not prepared, offered again, still deployable', async () => {
    // The backend keeps the upload unverified when the platform refuses the verify Job; nothing ran, so no reason.
    const original = areas.kms.getKmsState
    const state = vi.spyOn(areas.kms, 'getKmsState').mockImplementation(async (...args) => {
      const answer = await original(...args)
      return {
        ...answer,
        packages: answer.packages.map((p) => (p.version === '1.0.0'
          ? { ...p, verification: { status: 'unverified', sdk: null, problems: [], truncated: false, message: null }, preparation: { status: 'not_prepared', build: null, message: null } }
          : p)),
      }
    })
    try {
      open()
      const s = await section()
      const row = async () => (await within(s).findAllByTestId('kms-package')).find((r) => r.textContent.includes('example 1.0.0'))
      await waitFor(async () => expect(within(await row()).getByTestId('kms-status')).toHaveTextContent(/^Not prepared$/))
      expect(within(await row()).getByRole('button', { name: 'Prepare example 1.0.0 again' })).toBeEnabled()
      expect(within(await row()).getByRole('button', { name: 'Deploy example 1.0.0 to Validation (Flink)…' })).toBeEnabled()
    } finally {
      state.mockRestore()
    }
  })

  test('a failed build does not reject the package: Prepare failed with the reason, still deployable', async () => {
    const user = userEvent.setup()
    open({ failPrepare: true })
    const s = await section()
    await user.upload(await within(s).findByLabelText('Upload a package (.kms.zip)'), new File(['PK'], 'example-1.1.0.kms.zip', { type: 'application/zip' }))
    const row = async () => (await within(s).findAllByTestId('kms-package')).find((r) => r.textContent.includes('example 1.1.0'))
    await waitFor(async () => expect(within(await row()).getByTestId('kms-status')).toHaveTextContent('Prepare failed: helmfile template failed (simulated)'), { timeout: 4000 })
    expect(within(await row()).getByRole('button', { name: 'Deploy example 1.1.0 to Validation (Flink)…' })).toBeEnabled()
    expect(within(await row()).getByRole('button', { name: 'Prepare example 1.1.0 again' })).toBeEnabled()
  })

  test('a new deployer build prepares the packages again by itself, recorded as XANA', async () => {
    open({ newBuild: true })
    const s = await section()
    const row = async () => (await within(s).findAllByTestId('kms-package')).find((r) => r.textContent.includes('example 1.0.0'))
    expect(within(await row()).getByTestId('kms-status')).toHaveTextContent('Preparing…')
    // Still verified while it is built again: it can be deployed meanwhile (the deploy builds itself).
    expect(within(await row()).getByRole('button', { name: 'Deploy example 1.0.0 to Validation (Flink)…' })).toBeEnabled()
    await waitFor(async () => expect(within(await row()).getByTestId('kms-status')).toHaveTextContent('Ready to deploy'), { timeout: 4000 })
    expect(within(s).getAllByTestId('kms-action')[0]).toHaveTextContent(/xanaVerifyexample 1\.0\.0.*Succeeded/)
  })

  test('remove a package from the list: confirmation, then gone, and the removal is recorded', async () => {
    const user = userEvent.setup()
    open()
    const s = await section()
    await user.click(await within(s).findByRole('button', { name: 'Remove example 1.0.0…' }))
    const d = await screen.findByRole('dialog', { name: 'Remove example 1.0.0?' })
    expect(d).toHaveTextContent('XANA forgets the uploaded file. The validation, the imported entities and the deployer runs stay as they are.')
    await user.click(within(d).getByRole('button', { name: 'Remove' }))
    expect(await within(s).findByText('No package uploaded.')).toBeVisible()
    await waitFor(() => expect(within(s).getAllByTestId('kms-action')[0]).toHaveTextContent(/operatorRemoved from the listexample 1\.0\.0.*Succeeded/))
  })

  test('the package the validation runs cannot be removed', async () => {
    open()
    const { user, d } = await dryRunOf('Deploy example 1.0.0 to Validation (Flink)…')
    await user.click(within(d).getByRole('button', { name: 'Deploy' }))
    await within(d).findByTestId('kms-result', {}, { timeout: 3000 })
    await user.click(within(d).getByRole('button', { name: 'Close' }))
    await waitFor(async () => expect(await target()).toHaveTextContent('example 1.0.0'))
    const s = await section()
    const remove = within(s).getByRole('button', { name: 'Remove example 1.0.0…' })
    expect(remove).toBeDisabled()
    expect(remove).toHaveAttribute('title', 'The validation runs this package: undeploy it or deploy another one first.')
    const digest = within(s).getAllByTestId('kms-package')[0].dataset.digest
    await expect(areas.kms.removePackage(digest)).rejects.toMatchObject({ kind: 'conflict' })
  })

  test('KMS deployment off', async () => {
    open({ off: true })
    expect(await within(await section()).findByTestId('kms-off')).toHaveTextContent('KMS deployment is off in this XANA.')
  })

  test('a busy validation names the holder', async () => {
    open({ busy: 'validation' })
    expect(await target()).toHaveTextContent(/Busy.*kms-deploy-other\/kms-deploy-other-x1 since/)
  })

  test('upload: a package is listed; a file that is not one is refused with the reason', async () => {
    const user = userEvent.setup()
    open()
    const input = await within(await section()).findByLabelText('Upload a package (.kms.zip)')
    await user.upload(input, new File(['PK'], 'example-1.1.0.kms.zip', { type: 'application/zip' }))
    expect(await within(await section()).findByText(/example 1\.1\.0 uploaded/)).toBeVisible()
    await waitFor(async () => expect(within(await section()).getAllByTestId('kms-package')[0]).toHaveTextContent('example 1.1.0'))
    await user.upload(input, new File(['PK'], 'notes.zip', { type: 'application/zip' }))
    expect(await within(await section()).findByText('notes.zip was refused: The archive has no kms.yaml: it is not a KMS package.')).toBeVisible()
  })

  test('deploy to the validation: dry run with what it replaces, then confirm, progress and result', async () => {
    open()
    const { user, d } = await dryRunOf('Deploy example 1.0.0 to Validation (Flink)…')
    expect(within(d).getByTestId('kms-holds')).toHaveTextContent(/^Replaces example 0\.9\.0 \(sha256:999999999999…\)\.$/)
    expect(within(d).getByTestId('kms-decision')).toHaveTextContent('Replace: the validation job is replaced')
    expect(await target()).toHaveTextContent('example 0.9.0')
    await user.click(within(d).getByRole('button', { name: 'Deploy' }))
    const result = await within(d).findByTestId('kms-result', {}, { timeout: 3000 })
    expect(result).toHaveTextContent('Succeeded')
    expect(within(d).getByTestId('kms-steps')).toHaveTextContent(/Completedlease.*Completedfetch.*Completedverify.*Completeddeploy/)
    expect(within(d).getByTestId('kms-log')).toHaveTextContent('kms-deployer: deploy completed')
    await user.click(within(d).getByRole('button', { name: 'Close' }))
    await waitFor(async () => expect(await target()).toHaveTextContent('example 1.0.0'))
    const record = within(await section()).getAllByTestId('kms-action')
    expect(record[0]).toHaveTextContent(/^.*operatorDeploy to Validation \(Flink\)example 1\.0\.0.*Succeeded/)
    expect(record[1]).toHaveTextContent('Dry run: Deploy to Validation (Flink)')
  })

  test('a deploy reports Deployed, catching up with the resync step, then its outcome; others are busy meanwhile', async () => {
    open()
    const { user, d } = await dryRunOf('Deploy example 1.0.0 to Validation (Flink)…')
    await user.click(within(d).getByRole('button', { name: 'Deploy' }))
    const catching = await within(d).findByTestId('kms-catching-up', {}, { timeout: 3000 })
    expect(catching).toHaveTextContent(/Deployed, catching up.*Step 7 of 9: trigger a complete re-snapshot/)
    // Deployed already; the Lease stays held until the catch-up ends.
    const [validation] = (await areas.kms.getKmsState()).targets
    expect(validation.deployed).toMatchObject({ version: '1.0.0' })
    expect(validation.busy.holder).toMatch(/^kms-xana-validation-deploy-mock/)
    const result = await within(d).findByTestId('kms-result', {}, { timeout: 4000 })
    expect(result).toHaveTextContent('Succeeded')
    expect(within(d).getByTestId('kms-caught-up')).toHaveTextContent('Deployed and caught up')
    expect(within(d).queryByTestId('kms-catching-up')).toBeNull()
  })

  test('a catch-up that fails after the deploy says so: deployed, catch-up failed', async () => {
    open({ failCatchUp: true })
    const { user, d } = await dryRunOf('Deploy example 1.0.0 to Validation (Flink)…')
    await user.click(within(d).getByRole('button', { name: 'Deploy' }))
    const result = await within(d).findByTestId('kms-result', {}, { timeout: 5000 })
    expect(result).toHaveTextContent(/Failed.*RESYNC FAILED in step 8\/9/)
    expect(within(d).getByTestId('kms-caught-up')).toHaveTextContent('Deployed, catch-up failed')
  })

  test('a ready package: the decision at once, and Deploy without waiting for a dry run', async () => {
    open()
    const { user, d } = await deployDialog('Deploy example 1.0.0 to Validation (Flink)…')
    expect(within(d).getByTestId('kms-instant-decision')).toHaveTextContent('Replaces the running validation: its alerts are raised again.')
    expect(within(d).getByRole('button', { name: 'Deploy' })).toBeEnabled()
    expect(within(d).queryByTestId('kms-dry-run')).toBeNull()
    const before = (await areas.kms.getKmsState()).actions.length
    await user.click(within(d).getByRole('button', { name: 'Deploy' }))
    expect(await within(d).findByTestId('kms-result', {}, { timeout: 5000 })).toHaveTextContent('Succeeded')
    const { actions } = await areas.kms.getKmsState()
    expect(actions.length).toBe(before + 1)
    expect(actions[0]).toMatchObject({ action: 'deploy', dryRun: false })
    await user.click(within(d).getByRole('button', { name: 'Close' }))
    // The validation runs it now: deploying it again re-applies the release.
    const again = await deployDialog('Deploy example 1.0.0 to Validation (Flink)…')
    expect(within(again.d).getByTestId('kms-instant-decision')).toHaveTextContent('Unchanged: re-applies the release if the validation runs all its tasks, else replaces it.')
  })

  test('the dry run is an option of a deploy', async () => {
    open()
    const { user, d } = await deployDialog('Deploy example 1.0.0 to Validation (Flink)…')
    await user.click(within(d).getByRole('button', { name: 'Dry run' }))
    expect(await within(d).findByTestId('kms-dry-run', {}, { timeout: 3000 })).toHaveTextContent('Succeeded')
    expect(within(d).queryByTestId('kms-instant-decision')).toBeNull()
    await user.click(within(d).getByRole('button', { name: 'Deploy' }))
    expect(await within(d).findByTestId('kms-result', {}, { timeout: 5000 })).toHaveTextContent('Succeeded')
  })

  test('a package not prepared yet can be deployed at once, and says it takes longer', async () => {
    const user = userEvent.setup()
    open({ failPrepare: true })
    const s = await section()
    await user.upload(await within(s).findByLabelText('Upload a package (.kms.zip)'), new File(['PK'], 'example-1.1.0.kms.zip', { type: 'application/zip' }))
    const row = async () => (await within(s).findAllByTestId('kms-package')).find((r) => r.textContent.includes('example 1.1.0'))
    await waitFor(async () => expect(within(await row()).getByTestId('kms-status')).toHaveTextContent('Prepare failed'), { timeout: 4000 })
    const { d } = await deployDialog('Deploy example 1.1.0 to Validation (Flink)…')
    expect(within(d).getByTestId('kms-instant-decision')).toHaveTextContent('Not prepared: the deployer checks and builds the package first, so this deploy takes longer.')
    expect(within(d).getByRole('button', { name: 'Deploy' })).toBeEnabled()
  })

  test('cancel after the dry run starts nothing else', async () => {
    open()
    const { user, d } = await dryRunOf('Deploy example 1.0.0 to Validation (Flink)…')
    await user.click(within(d).getByRole('button', { name: 'Cancel' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    // The seeded record: one verify at upload, then dry runs only.
    const record = within(await section()).getAllByTestId('kms-action').filter((r) => !/Verify/.test(r.textContent))
    expect(record).toHaveLength(2)
    expect(record.every((r) => r.textContent.includes('Dry run'))).toBe(true)
  })

  test('busy: the dry run names the holder and offers no confirm', async () => {
    open({ busy: 'validation' })
    const { d } = await dryRunOf('Deploy example 1.0.0 to Validation (Flink)…')
    expect(within(d).getByTestId('kms-dry-run')).toHaveTextContent(/Busy.*in step lease.*Another action holds this target: kms-deploy-other\/kms-deploy-other-x1 since/)
    expect(within(d).getByRole('button', { name: 'Deploy' })).toBeDisabled()
  })

  test('a failing deploy names the step and the reason', async () => {
    open({ fail: 'validation' })
    const { user, d } = await dryRunOf('Deploy example 1.0.0 to Validation (Flink)…')
    await user.click(within(d).getByRole('button', { name: 'Deploy' }))
    const result = await within(d).findByTestId('kms-result', {}, { timeout: 3000 })
    expect(result).toHaveTextContent(/Failed.*in step deploy.*the broker refused the batch \(simulated\)/)
    expect(within(d).getByTestId('kms-steps')).toHaveTextContent(/Faileddeploy/)
    // A failure opens the log by itself: the deployer's reason is in it.
    const log = within(within(d).getByRole('region', { name: 'Progress' })).getByTestId('kms-log')
    expect(log).toBeVisible()
    expect(log.closest('details')).toHaveAttribute('open')
    expect(log).toHaveTextContent('deploy failed')
  })

  test('a failing dry run shows its log, opened, and the action cannot be started', async () => {
    open({ failDryRun: 'validation' })
    const { d } = await dryRunOf('Deploy example 1.0.0 to Validation (Flink)…')
    const dry = within(d).getByRole('region', { name: 'Dry run' })
    expect(within(dry).getByTestId('kms-dry-run')).toHaveTextContent(/Failed.*in step deploy.*make validation-deploy exited with 2; see the log above/)
    const log = within(dry).getByTestId('kms-log')
    expect(log).toBeVisible()
    expect(log.closest('details')).toHaveAttribute('open')
    expect(log).toHaveTextContent("No rule to make target 'model-instance.jsonld'")
    expect(within(d).getByRole('button', { name: 'Deploy' })).toBeDisabled()
  })

  test('a successful dry run keeps its log closed, on request', async () => {
    open()
    const { d } = await dryRunOf('Deploy example 1.0.0 to Validation (Flink)…')
    const dry = within(d).getByRole('region', { name: 'Dry run' })
    const log = within(dry).getByTestId('kms-log')
    expect(log.closest('details')).not.toHaveAttribute('open')
    expect(log).toHaveTextContent('kms-deployer: deploy completed')
  })

  test('undeploy the validation from its job in the Jobs section, with confirmation', async () => {
    open()
    const user = userEvent.setup()
    const tile = await jobs()
    const row = (await within(tile).findByText('iff/shacl-validation')).closest('tr')
    await user.click(await within(row).findByRole('button', { name: 'Undeploy iff/shacl-validation…' }))
    const d = await dialog()
    expect(within(d).getByTestId('kms-holds')).toHaveTextContent(/^Stops the validation job and removes example 0\.9\.0/)
    await within(d).findByTestId('kms-dry-run', {}, { timeout: 3000 })
    await user.click(within(d).getByRole('button', { name: 'Undeploy' }))
    await within(d).findByTestId('kms-result', {}, { timeout: 3000 })
    await user.click(within(d).getByRole('button', { name: 'Close' }))
    await waitFor(async () => expect(await target()).toHaveTextContent('No package deployed'))
    expect(within(await jobs()).queryByRole('button', { name: /Undeploy/ })).toBeNull()
  })

  test('only kms-admin sees Undeploy on the validation job', async () => {
    open({ notAdmin: true })
    const tile = await jobs()
    await within(tile).findByText('iff/shacl-validation')
    await within(await section()).findByTestId('kms-no-deploy')
    expect(within(tile).queryByRole('button', { name: /Undeploy/ })).toBeNull()
  })

  test('the mock refuses an unknown package, an action a target has not, and an action of nobody', async () => {
    open()
    await section()
    await expect(areas.kms.startAction({ target: 'validation', action: 'deploy', digest: 'sha256:0' })).rejects.toMatchObject({ kind: 'not_found' })
    await expect(areas.kms.startAction({ target: 'model', action: 'deploy', digest: 'sha256:0' })).rejects.toMatchObject({ kind: 'invalid' })
    await expect(areas.kms.getAction('kms-none')).rejects.toMatchObject({ kind: 'not_found' })
  })
})
