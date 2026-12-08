import { createSlice } from '@reduxjs/toolkit'

export const CURRENT_USER_ID = 'aarav'

export function getCanonicalParticipantIds(friendIds = []) {
  return [...new Set([CURRENT_USER_ID, ...friendIds])].sort((a, b) => a.localeCompare(b))
}

export function getParticipantSetKey(friendIds = []) {
  return getCanonicalParticipantIds(friendIds).join('|')
}

const initialState = {
  // Demo state mirrors the reference selection and survives route changes.
  selectedFriendIds: ['isha', 'kabir', 'meera'],
}

const groupSelectionSlice = createSlice({
  name: 'groupSelection',
  initialState,
  reducers: {
    toggleFriend(state, action) {
      const friendId = action.payload
      state.selectedFriendIds = state.selectedFriendIds.includes(friendId)
        ? state.selectedFriendIds.filter((id) => id !== friendId)
        : [...state.selectedFriendIds, friendId]
    },
    setSelectedFriends(state, action) {
      state.selectedFriendIds = [...new Set(action.payload)]
    },
  },
})

export const { toggleFriend, setSelectedFriends } = groupSelectionSlice.actions
export default groupSelectionSlice.reducer
