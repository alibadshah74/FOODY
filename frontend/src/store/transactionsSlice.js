import { createSlice } from '@reduxjs/toolkit'

const initialState = { byGroup: {} }

const transactionsSlice = createSlice({
  name: 'transactions',
  initialState,
  reducers: {
    clearTransactions() {
      return initialState
    },
    transactionsLoading(state, action) {
      const current = state.byGroup[action.payload] ?? { results: [], count: 0, next: null, previous: null }
      state.byGroup[action.payload] = { ...current, status: current.results?.length ? 'refreshing' : 'loading', error: null }
    },
    transactionsInvalidated(state) {
      Object.values(state.byGroup).forEach((entry) => {
        entry.lastLoadedAt = 0
        entry.status = entry.results?.length ? 'stale' : 'idle'
      })
    },
    setTransactions(state, action) {
      const { groupId, page } = action.payload
      state.byGroup[groupId] = { ...(page ?? {}), results: page?.results ?? [], status: 'ready', error: null, lastLoadedAt: Date.now() }
    },
    appendTransactions(state, action) {
      const { groupId, page } = action.payload
      const current = state.byGroup[groupId] ?? { results: [] }
      state.byGroup[groupId] = { ...current, ...(page ?? {}), results: [...(current.results ?? []), ...(page?.results ?? [])], status: 'ready', error: null }
    },
    transactionsFailed(state, action) {
      const { groupId, error } = action.payload
      const current = state.byGroup[groupId] ?? { results: [] }
      state.byGroup[groupId] = { ...current, status: current.results?.length ? 'ready' : 'error', error }
    },
  },
})

export const {
  appendTransactions,
  clearTransactions,
  setTransactions,
  transactionsFailed,
  transactionsInvalidated,
  transactionsLoading,
} = transactionsSlice.actions
export default transactionsSlice.reducer
