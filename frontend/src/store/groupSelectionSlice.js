import { createSlice } from '@reduxjs/toolkit'

const initialState = {
  selectedFriendIds: [],
  selectedGroupName: '',
}

const groupSelectionSlice = createSlice({
  name: 'groupSelection',
  initialState,
  reducers: {
    clearGroupSelection(state) {
      state.selectedFriendIds = []
      state.selectedGroupName = ''
    },
    toggleFriend(state, action) {
      const friendId = action.payload
      state.selectedFriendIds = state.selectedFriendIds.includes(friendId)
        ? state.selectedFriendIds.filter((id) => id !== friendId)
        : [...state.selectedFriendIds, friendId]
    },
    setSelectedFriends(state, action) {
      state.selectedFriendIds = [...new Set(action.payload)]
    },
    setSelectedGroupName(state, action) {
      state.selectedGroupName = typeof action.payload === 'string' ? action.payload : ''
    },
  },
})

export const {
  clearGroupSelection,
  toggleFriend,
  setSelectedFriends,
  setSelectedGroupName,
} = groupSelectionSlice.actions
export default groupSelectionSlice.reducer
