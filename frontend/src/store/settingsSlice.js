import { createSlice } from '@reduxjs/toolkit'

const DEFAULT_PREFERENCES = {
  turnReminders: true,
  groupActivity: true,
  emailUpdates: false,
}

function getStoredPreferences() {
  try {
    const storedPreferences = window.localStorage.getItem('foody_preferences')
    return storedPreferences
      ? { ...DEFAULT_PREFERENCES, ...JSON.parse(storedPreferences) }
      : DEFAULT_PREFERENCES
  } catch {
    return DEFAULT_PREFERENCES
  }
}

const settingsSlice = createSlice({
  name: 'settings',
  initialState: {
    preferences: getStoredPreferences(),
  },
  reducers: {
    clearSettings(state) {
      state.preferences = { ...DEFAULT_PREFERENCES }
    },
    setPreference(state, action) {
      const { key, value } = action.payload
      if (Object.prototype.hasOwnProperty.call(state.preferences, key)) {
        state.preferences[key] = Boolean(value)
      }
    },
  },
})

export function persistPreferences(preferences) {
  try {
    window.localStorage.setItem('foody_preferences', JSON.stringify(preferences))
  } catch {
    // Ignore storage access errors in restricted environments
  }
}

export function clearStoredPreferences() {
  try {
    window.localStorage.removeItem('foody_preferences')
  } catch {
    // Ignore storage access errors in restricted environments
  }
}

export const { clearSettings, setPreference } = settingsSlice.actions
export default settingsSlice.reducer

