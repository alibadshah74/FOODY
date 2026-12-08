import { createSlice } from '@reduxjs/toolkit'

// The directory starts empty for the empty-state demo. The friend records remain
// in dashboardData so populated states and group selection can reuse them.
const initialState = {
  acceptedFriendIds: [],
  pendingFriendIds: [],
  status: 'ready',
  error: null,
}

const friendsSlice = createSlice({
  name: 'friendsDirectory',
  initialState,
  reducers: {
    setAcceptedFriendIds(state, action) {
      state.acceptedFriendIds = [...new Set(action.payload)]
      state.status = 'ready'
      state.error = null
    },
    removeAcceptedFriend(state, action) {
      state.acceptedFriendIds = state.acceptedFriendIds.filter((id) => id !== action.payload)
    },
    markFriendPending(state, action) {
      if (!state.pendingFriendIds.includes(action.payload)) {
        state.pendingFriendIds.push(action.payload)
      }
    },
    setFriendsStatus(state, action) {
      state.status = action.payload.status
      state.error = action.payload.error ?? null
    },
  },
})

export const {
  markFriendPending,
  removeAcceptedFriend,
  setAcceptedFriendIds,
  setFriendsStatus,
} = friendsSlice.actions

export default friendsSlice.reducer
