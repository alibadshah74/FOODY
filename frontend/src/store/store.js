import { configureStore, createListenerMiddleware } from '@reduxjs/toolkit'
import authReducer, { sessionEnded, userProfileUpdated } from './authSlice'
import dashboardReducer, { clearDashboard, dashboardInvalidated } from './dashboardSlice'
import groupsReducer, { clearGroups, groupsInvalidated } from './groupSlice'
import groupSelectionReducer, { clearGroupSelection } from './groupSelectionSlice'
import friendsReducer, { clearFriends, friendsInvalidated } from './friendsSlice'
import settingsReducer, { clearSettings, clearStoredPreferences } from './settingsSlice'
import transactionsReducer, { clearTransactions, transactionsInvalidated } from './transactionsSlice'

const privateDataResetMiddleware = createListenerMiddleware()
privateDataResetMiddleware.startListening({
  actionCreator: sessionEnded,
  effect: (_, listenerApi) => {
    listenerApi.dispatch(clearGroups())
    listenerApi.dispatch(clearDashboard())
    listenerApi.dispatch(clearGroupSelection())
    listenerApi.dispatch(clearFriends())
    listenerApi.dispatch(clearSettings())
    listenerApi.dispatch(clearTransactions())
    clearStoredPreferences()
  },
})

privateDataResetMiddleware.startListening({
  actionCreator: userProfileUpdated,
  effect: (_, listenerApi) => {
    const previousUser = listenerApi.getOriginalState().auth.user
    const currentUser = listenerApi.getState().auth.user
    if (!previousUser || !currentUser) return
    if (
      previousUser.name === currentUser.name
      && previousUser.profile_image === currentUser.profile_image
    ) return
    listenerApi.dispatch(groupsInvalidated())
    listenerApi.dispatch(dashboardInvalidated())
    listenerApi.dispatch(friendsInvalidated())
    listenerApi.dispatch(transactionsInvalidated())
  },
})

export const store = configureStore({
  reducer: {
    auth: authReducer,
    dashboard: dashboardReducer,
    groups: groupsReducer,
    groupSelection: groupSelectionReducer,
    friendsDirectory: friendsReducer,
    settings: settingsReducer,
    transactions: transactionsReducer,
  },
  middleware: (getDefaultMiddleware) => getDefaultMiddleware().prepend(privateDataResetMiddleware.middleware),
})
