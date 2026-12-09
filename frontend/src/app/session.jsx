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

import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { session as sessionApi } from '../data'
import { ErrorState, LoadingState } from '../ui/components'
import SignInScreen from './SignInScreen'
import { endSessionState } from './lastPath'

export const SESSION_CHECK_MS = 60_000
/** How often to look for a backend that could not be reached when the UI loaded. */
export const BACKEND_CHECK_MS = 10_000

export const SessionContext = createContext(null)

/**
 * Shows the sign-in screen when authentication is enabled and there is no
 * valid session; otherwise renders the application. The session is re-checked
 * periodically. The URL is left untouched, so after signing in (again) the
 * operator is on the screen they requested.
 */
export function SessionGate({ children, checkIntervalMs = SESSION_CHECK_MS }) {
  const [state, setState] = useState({ phase: 'loading', authConfig: null, session: null, error: null })
  const [attempt, setAttempt] = useState(0)
  const [signOutError, setSignOutError] = useState(null)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const authConfig = await sessionApi.getAuthConfig()
        const current = await sessionApi.getSession()
        if (cancelled) return
        const signedIn = !authConfig.enabled || current.valid
        setState({ phase: signedIn ? 'ready' : 'signin', authConfig, session: current, error: null })
      } catch (error) {
        if (!cancelled) setState({ phase: 'error', authConfig: null, session: null, error })
      }
    }
    load()
    return () => { cancelled = true }
  }, [attempt])

  // A session that ended (signed out or expired) takes what the areas kept for it along.
  useEffect(() => {
    if (state.phase === 'signin') endSessionState()
  }, [state.phase])

  const authEnabled = state.authConfig?.enabled ?? false
  const backendUnreachable = state.authConfig?.backendUnreachable ?? false

  useEffect(() => {
    if (state.phase !== 'ready' || !backendUnreachable || !checkIntervalMs) return undefined
    const id = setInterval(async () => {
      try {
        const authConfig = await sessionApi.getAuthConfig()
        if (!authConfig.backendUnreachable) setAttempt((a) => a + 1)
      } catch {
        // Still out of reach; check again later.
      }
    }, Math.min(checkIntervalMs, BACKEND_CHECK_MS))
    return () => clearInterval(id)
  }, [state.phase, backendUnreachable, checkIntervalMs])

  useEffect(() => {
    if (state.phase !== 'ready' || !authEnabled || !checkIntervalMs) return undefined
    const id = setInterval(async () => {
      try {
        const current = await sessionApi.getSession()
        setState((s) => ({ ...s, phase: current.valid ? s.phase : 'signin', session: current }))
      } catch {
        // A failed check is not proof of expiry; keep working and check again later.
      }
    }, checkIntervalMs)
    return () => clearInterval(id)
  }, [state.phase, authEnabled, checkIntervalMs])

  const signIn = useCallback(async (credentials) => {
    const current = await sessionApi.signIn(credentials)
    setState((s) => ({ ...s, phase: 'ready', session: current }))
  }, [])

  const signOut = useCallback(async () => {
    setSignOutError(null)
    try {
      await sessionApi.signOut()
      setState((s) => ({ ...s, phase: 'signin', session: null }))
    } catch (error) {
      setSignOutError(error) // the session may still be active, so the sign-in screen would mislead
    }
  }, [])

  if (state.phase === 'loading') {
    return <main className="center-screen"><LoadingState label="Checking session…" /></main>
  }
  if (state.phase === 'error') {
    return (
      <main className="center-screen">
        <ErrorState title="Cannot check your session" error={state.error} onRetry={() => setAttempt((a) => a + 1)} />
      </main>
    )
  }
  if (state.phase === 'signin') {
    return <SignInScreen provider={state.authConfig?.provider} onSignIn={signIn} />
  }

  return (
    <SessionContext.Provider value={{ session: state.session, authEnabled, backendUnreachable, signOut, signOutError, checkIntervalMs }}>
      {children}
    </SessionContext.Provider>
  )
}

export function useSession() {
  return useContext(SessionContext)
}

/**
 * Whether the signed-in operator may read the factory's data (Factory-Admin or Factory-Reader on the platform's
 * client) and change it (Factory-Admin), and, where not, why. Everyone may with sign-in off, or when the backend
 * does not tell.
 */
export function useDataAccess() {
  const context = useContext(SessionContext)
  const session = context?.authEnabled && context.session?.valid ? context.session : null
  const may = session?.mayReadData !== false
  const mayWrite = may && session?.mayWriteData !== false
  return {
    may,
    reason: may ? null : `You may not read the factory's data: that needs ${session.readRole ?? 'Factory-Admin or Factory-Reader'}.`,
    mayWrite,
    writeReason: mayWrite ? null : `You may not change the factory's data: that needs ${session.writeRole ?? 'Factory-Admin'}.`,
  }
}

/**
 * The props of a control that changes the factory's data: as given, or, for an operator who may not change it,
 * greyed out (aria-disabled, so its tooltip still shows) with the reason, doing nothing.
 */
export function changeProps(access, onClick) {
  if (access.mayWrite) return { onClick }
  return { onClick: undefined, 'aria-disabled': 'true', title: access.writeReason }
}
