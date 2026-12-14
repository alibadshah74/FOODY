import { createSlice } from '@reduxjs/toolkit'

const initialState = {
  data: null,
  status: 'idle',
  error: null,
  lastLoadedAt: null,
}

const dashboardSlice = createSlice({
  name: 'dashboard',
  initialState,
  reducers: {
    clearDashboard() {
      return initialState
    },
    dashboardLoading(state) {
      state.status = state.data ? 'refreshing' : 'loading'
      state.error = null
    },
    dashboardInvalidated(state) {
      state.status = state.data ? 'stale' : 'idle'
      state.lastLoadedAt = 0
    },
    dashboardFriendsCountUpdated(state, action) {
      if (state.data && Number.isSafeInteger(action.payload) && action.payload >= 0) {
        state.data.stats.friends_count = action.payload
      }
    },
    setDashboard(state, action) {
      state.data = action.payload
      state.status = 'ready'
      state.error = null
      state.lastLoadedAt = Date.now()
    },
    dashboardFailed(state, action) {
      state.status = state.data ? 'ready' : 'error'
      state.error = action.payload ?? 'Dashboard could not be loaded.'
    },
  },
})

export const {
  clearDashboard,
  dashboardFailed,
  dashboardFriendsCountUpdated,
  dashboardInvalidated,
  dashboardLoading,
  setDashboard,
} = dashboardSlice.actions
export default dashboardSlice.reducer
