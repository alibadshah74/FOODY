import { createSlice } from '@reduxjs/toolkit'

const initialState = {
  groups: [],
  count: 0,
  next: null,
  previous: null,
  status: 'idle',
  error: null,
  lastLoadedAt: null,
  details: {},
  rotations: {},
}

const groupSlice = createSlice({
  name: 'groups',
  initialState,
  reducers: {
    clearGroups() {
      return initialState
    },
    groupsLoading(state) {
      state.status = state.groups.length ? 'refreshing' : 'loading'
      state.error = null
    },
    groupsInvalidated(state) {
      state.status = state.groups.length ? 'stale' : 'idle'
      state.lastLoadedAt = 0
      Object.values(state.details).forEach((entry) => { entry.loadedAt = 0 })
    },
    setGroupsPage(state, action) {
      const page = action.payload ?? {}
      state.groups = page.results ?? []
      state.count = page.count ?? state.groups.length
      state.next = page.next ?? null
      state.previous = page.previous ?? null
      state.status = 'ready'
      state.error = null
      state.lastLoadedAt = Date.now()
    },
    appendGroupsPage(state, action) {
      const page = action.payload ?? {}
      state.groups = [...state.groups, ...(page.results ?? [])]
      state.count = page.count ?? state.groups.length
      state.next = page.next ?? null
      state.previous = page.previous ?? null
      state.lastLoadedAt = Date.now()
    },
    groupsFailed(state, action) {
      state.status = state.groups.length ? 'ready' : 'error'
      state.error = action.payload ?? 'Groups could not be loaded.'
    },
    setGroupDetails(state, action) {
      const { groupId, data } = action.payload
      state.details[groupId] = { data, status: 'ready', error: null, loadedAt: Date.now() }
    },
    groupDetailsLoading(state, action) {
      state.details[action.payload] = { ...(state.details[action.payload] ?? {}), status: 'loading', error: null }
    },
    groupDetailsFailed(state, action) {
      const { groupId, error } = action.payload
      state.details[groupId] = { ...(state.details[groupId] ?? {}), status: 'error', error }
    },
    setGroupRotation(state, action) {
      const { groupId, data } = action.payload
      state.rotations[groupId] = { data, status: 'ready', error: null, loadedAt: Date.now() }
    },
    groupRotationLoading(state, action) {
      state.rotations[action.payload] = { ...(state.rotations[action.payload] ?? {}), status: 'loading', error: null }
    },
    groupRotationFailed(state, action) {
      const { groupId, error } = action.payload
      state.rotations[groupId] = { ...(state.rotations[groupId] ?? {}), status: 'error', error }
    },
  },
})

export const {
  appendGroupsPage,
  clearGroups,
  groupDetailsFailed,
  groupDetailsLoading,
  groupRotationFailed,
  groupRotationLoading,
  groupsInvalidated,
  groupsFailed,
  groupsLoading,
  setGroupDetails,
  setGroupRotation,
  setGroupsPage,
} = groupSlice.actions

export default groupSlice.reducer
