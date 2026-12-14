import { createSlice } from '@reduxjs/toolkit'

const emptyPage = {
  results: [],
  count: 0,
  next: null,
  previous: null,
}

const initialState = {
  acceptedFriends: [],
  acceptedPage: emptyPage,
  incomingRequests: [],
  incomingPage: emptyPage,
  outgoingRequests: [],
  outgoingPage: emptyPage,
  acceptedStatus: 'idle',
  requestsStatus: 'idle',
  lastLoadedAt: null,
  mutationStatus: 'idle',
  error: null,
}

function updatePage(target, page) {
  target.results = page?.results ?? []
  target.count = page?.count ?? target.results.length
  target.next = page?.next ?? null
  target.previous = page?.previous ?? null
}

const friendsSlice = createSlice({
  name: 'friendsDirectory',
  initialState,
  reducers: {
    clearFriends() {
      return initialState
    },
    acceptedFriendsLoading(state) {
      state.acceptedStatus = state.acceptedFriends.length ? 'refreshing' : 'loading'
      state.error = null
    },
    setAcceptedFriends(state, action) {
      const page = action.payload ?? emptyPage
      state.acceptedFriends = page.results ?? []
      updatePage(state.acceptedPage, page)
      state.acceptedStatus = 'ready'
      state.error = null
    },
    appendAcceptedFriends(state, action) {
      const page = action.payload ?? emptyPage
      state.acceptedFriends = [...state.acceptedFriends, ...(page.results ?? [])]
      updatePage(state.acceptedPage, { ...page, results: state.acceptedFriends })
    },
    acceptedFriendsFailed(state, action) {
      state.acceptedStatus = 'error'
      state.error = action.payload ?? 'We could not load your friends right now.'
    },
    requestsLoading(state) {
      state.requestsStatus = state.incomingRequests.length || state.outgoingRequests.length ? 'refreshing' : 'loading'
      state.error = null
    },
    requestsFailed(state, action) {
      state.requestsStatus = 'error'
      state.error = action.payload ?? 'Friend requests could not be loaded.'
    },
    setIncomingRequests(state, action) {
      const page = action.payload ?? emptyPage
      state.incomingRequests = page.results ?? []
      updatePage(state.incomingPage, page)
      state.requestsStatus = 'ready'
      state.error = null
    },
    appendIncomingRequests(state, action) {
      const page = action.payload ?? emptyPage
      state.incomingRequests = [...state.incomingRequests, ...(page.results ?? [])]
      updatePage(state.incomingPage, { ...page, results: state.incomingRequests })
    },
    setOutgoingRequests(state, action) {
      const page = action.payload ?? emptyPage
      state.outgoingRequests = page.results ?? []
      updatePage(state.outgoingPage, page)
      state.requestsStatus = 'ready'
      state.error = null
      state.lastLoadedAt = Date.now()
    },
    friendsInvalidated(state) {
      state.acceptedStatus = state.acceptedFriends.length ? 'stale' : 'idle'
      state.requestsStatus = state.incomingRequests.length || state.outgoingRequests.length ? 'stale' : 'idle'
      state.lastLoadedAt = 0
    },
    appendOutgoingRequests(state, action) {
      const page = action.payload ?? emptyPage
      state.outgoingRequests = [...state.outgoingRequests, ...(page.results ?? [])]
      updatePage(state.outgoingPage, { ...page, results: state.outgoingRequests })
    },
    friendMutationStarted(state) {
      state.mutationStatus = 'loading'
      state.error = null
    },
    friendMutationFinished(state) {
      state.mutationStatus = 'idle'
    },
    friendMutationFailed(state, action) {
      state.mutationStatus = 'error'
      state.error = action.payload ?? 'That friend action could not be completed.'
    },
    removeFriendFromState(state, action) {
      const hadFriend = state.acceptedFriends.some((friend) => friend.friendshipId === action.payload)
      state.acceptedFriends = state.acceptedFriends.filter(
        (friend) => friend.friendshipId !== action.payload,
      )
      state.acceptedPage.results = state.acceptedFriends
      if (hadFriend) state.acceptedPage.count = Math.max(0, state.acceptedPage.count - 1)
    },
    removeRequestFromState(state, action) {
      state.incomingRequests = state.incomingRequests.filter((request) => request.id !== action.payload)
      state.outgoingRequests = state.outgoingRequests.filter((request) => request.id !== action.payload)
      state.incomingPage.results = state.incomingRequests
      state.outgoingPage.results = state.outgoingRequests
    },
  },
})

export const {
  acceptedFriendsFailed,
  acceptedFriendsLoading,
  appendAcceptedFriends,
  appendIncomingRequests,
  appendOutgoingRequests,
  clearFriends,
  friendMutationFailed,
  friendMutationFinished,
  friendMutationStarted,
  friendsInvalidated,
  removeFriendFromState,
  removeRequestFromState,
  requestsLoading,
  requestsFailed,
  setAcceptedFriends,
  setIncomingRequests,
  setOutgoingRequests,
} = friendsSlice.actions

export default friendsSlice.reducer
