import { configureStore } from '@reduxjs/toolkit'
import authReducer from './authSlice'
import groupsReducer from './groupSlice'
import groupSelectionReducer from './groupSelectionSlice'
import friendsReducer from './friendsSlice'
import settingsReducer from './settingsSlice'

export const store = configureStore({
  reducer: {
    auth: authReducer,
    groups: groupsReducer,
    groupSelection: groupSelectionReducer,
    friendsDirectory: friendsReducer,
    settings: settingsReducer,
  },
})
