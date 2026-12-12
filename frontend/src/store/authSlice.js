import { createSlice } from '@reduxjs/toolkit'

const initialState = {
  user: null,
  isAuthenticated: false,
  isInitialized: false,
  status: 'idle',
  error: null,
}

const authSlice = createSlice({
  name: 'auth',
  initialState,
  reducers: {
    authenticationStarted(state) {
      state.status = 'loading'
      state.error = null
    },
    authenticationInitialized(state, action) {
      state.user = action.payload?.user ?? null
      state.isAuthenticated = Boolean(action.payload?.user)
      state.isInitialized = true
      state.status = action.payload?.user ? 'authenticated' : 'unauthenticated'
      state.error = action.payload?.error ?? null
    },
    authenticationSucceeded(state, action) {
      state.user = action.payload
      state.isAuthenticated = true
      state.isInitialized = true
      state.status = 'authenticated'
      state.error = null
    },
    authenticationFailed(state, action) {
      state.user = null
      state.isAuthenticated = false
      state.isInitialized = true
      state.status = 'unauthenticated'
      state.error = action.payload ?? null
    },
    userProfileUpdated(state, action) {
      state.user = action.payload
    },
    sessionEnded(state) {
      state.user = null
      state.isAuthenticated = false
      state.isInitialized = true
      state.status = 'unauthenticated'
      state.error = null
    },
    authenticationErrorCleared(state) {
      state.error = null
    },
  },
})

export const {
  authenticationStarted,
  authenticationInitialized,
  authenticationSucceeded,
  authenticationFailed,
  userProfileUpdated,
  sessionEnded,
  authenticationErrorCleared,
} = authSlice.actions

export default authSlice.reducer
