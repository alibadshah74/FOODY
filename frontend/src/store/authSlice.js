import { createSlice } from '@reduxjs/toolkit'

const DEMO_SESSION_KEYS = ['foody_demo_session', 'foody_user', 'foody_auth_token']

const DEFAULT_USER = {
  name: 'Aarav Shah',
  firstName: 'Aarav',
  email: 'aarav.shah@example.com',
  handle: '@aarav',
}

function getStoredDemoUser() {
  try {
    const storedUser = window.localStorage.getItem('foody_user')
    return storedUser ? { ...DEFAULT_USER, ...JSON.parse(storedUser) } : DEFAULT_USER
  } catch {
    return DEFAULT_USER
  }
}

const initialState = {
  isAuthenticated: true,
  user: getStoredDemoUser(),
}

const authSlice = createSlice({
  name: 'auth',
  initialState,
  reducers: {
    loginDemoSession(state) {
      state.isAuthenticated = true
    },
    logoutDemoSession(state) {
      state.isAuthenticated = false
    },
    updateUserProfile(state, action) {
      state.user = {
        ...state.user,
        ...action.payload,
      }
    },
  },
})

/**
 * Clears any locally stored demo session keys from web storage.
 */
export function clearLocalDemoSession() {
  try {
    DEMO_SESSION_KEYS.forEach((key) => {
      window.localStorage.removeItem(key)
      window.sessionStorage.removeItem(key)
    })
  } catch {
    // Ignore storage access errors in restricted environments
  }
}

export function persistDemoUser(user) {
  try {
    window.localStorage.setItem('foody_user', JSON.stringify(user))
  } catch {
    // Ignore storage access errors in restricted environments
  }
}

export const { loginDemoSession, logoutDemoSession, updateUserProfile } = authSlice.actions
export default authSlice.reducer
