import { describe, expect, it } from 'vitest'
import reducer, {
  authenticationFailed,
  authenticationInitialized,
  authenticationStarted,
  authenticationSucceeded,
  authenticationErrorCleared,
  sessionEnded,
  userProfileUpdated,
} from './authSlice'

describe('authSlice', () => {
  it('tracks initialization, loading, success, and failure states', () => {
    let state = reducer(undefined, authenticationStarted())
    expect(state).toMatchObject({ status: 'loading', error: null })

    state = reducer(state, authenticationSucceeded({ id: '1', name: 'A' }))
    expect(state).toMatchObject({ isAuthenticated: true, isInitialized: true, status: 'authenticated' })

    state = reducer(state, authenticationFailed('expired'))
    expect(state).toMatchObject({ user: null, isAuthenticated: false, isInitialized: true, error: 'expired' })
  })

  it('initializes with or without a user and clears session state', () => {
    const user = { id: '1' }
    expect(reducer(undefined, authenticationInitialized({ user }))).toMatchObject({
      user,
      isAuthenticated: true,
      status: 'authenticated',
    })
    expect(reducer(undefined, authenticationInitialized({ error: 'offline' }))).toMatchObject({
      isAuthenticated: false,
      isInitialized: true,
      status: 'unauthenticated',
      error: 'offline',
    })
    expect(reducer({ user, isAuthenticated: true, isInitialized: true, status: 'authenticated', error: 'x' }, sessionEnded())).toMatchObject({
      user: null,
      isAuthenticated: false,
      status: 'unauthenticated',
      error: null,
    })
  })

  it('updates the profile and clears authentication errors', () => {
    const initial = { user: { id: '1' }, isAuthenticated: true, isInitialized: true, status: 'authenticated', error: 'x' }
    const updated = reducer(initial, userProfileUpdated({ id: '1', name: 'Updated' }))
    expect(updated.user).toEqual({ id: '1', name: 'Updated' })
    expect(reducer(updated, authenticationErrorCleared()).error).toBeNull()
  })
})
