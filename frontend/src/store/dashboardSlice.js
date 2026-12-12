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
      state.status = 'loading'
      state.error = null
    },
    setDashboard(state, action) {
      state.data = action.payload
      state.status = 'ready'
      state.error = null
      state.lastLoadedAt = Date.now()
    },
    dashboardFailed(state, action) {
      state.status = 'error'
      state.error = action.payload ?? 'Dashboard could not be loaded.'
    },
  },
})

export const { clearDashboard, dashboardFailed, dashboardLoading, setDashboard } = dashboardSlice.actions
export default dashboardSlice.reducer
