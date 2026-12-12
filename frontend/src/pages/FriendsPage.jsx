import { useCallback, useEffect, useMemo, useState } from 'react'
import { Users } from 'lucide-react'
import { useDispatch, useSelector } from 'react-redux'
import { Link } from 'react-router-dom'
import { FriendCard } from '../components/friends/FriendCard'
import { PendingFriendRequestCard } from '../components/friends/PendingFriendRequestCard'
import { RemoveFriendDialog } from '../components/friends/RemoveFriendDialog'
import { FriendsSkeleton } from '../components/skeletons/PageSkeletons'
import { DashboardLayout } from '../layouts/DashboardLayout'
import { isFresh } from '../services/cache'
import { friendsApi, getApiError } from '../services/api'
import {
  acceptedFriendsFailed,
  acceptedFriendsLoading,
  appendAcceptedFriends,
  appendIncomingRequests,
  appendOutgoingRequests,
  friendMutationFailed,
  friendMutationFinished,
  friendMutationStarted,
  removeFriendFromState,
  requestsLoading,
  requestsFailed,
  setAcceptedFriends,
  setIncomingRequests,
  setOutgoingRequests,
} from '../store/friendsSlice'

function normalizeFriend(item) {
  return {
    ...item.other_user,
    friendshipId: item.id,
  }
}

export function FriendsPage() {
  const dispatch = useDispatch()
  const {
    acceptedFriends,
    acceptedPage,
    incomingRequests,
    incomingPage,
    outgoingRequests,
    outgoingPage,
    acceptedStatus,
    requestsStatus,
    lastLoadedAt,
    error,
  } = useSelector((state) => state.friendsDirectory)
  const [searchQuery, setSearchQuery] = useState('')
  const [sortDirection, setSortDirection] = useState('asc')
  const [friendToRemove, setFriendToRemove] = useState(null)
  const [busyRequest, setBusyRequest] = useState(null)
  const [isRemoving, setIsRemoving] = useState(false)

  const loadDirectory = useCallback(async (showLoading = false) => {
    if (showLoading) {
      dispatch(acceptedFriendsLoading())
      dispatch(requestsLoading())
    }
    try {
      const [friendsPage, receivedPage, sentPage] = await Promise.all([
        friendsApi.listFriends({ page_size: 20 }),
        friendsApi.listRequests('received', { page_size: 20 }),
        friendsApi.listRequests('sent', { page_size: 20 }),
      ])
      dispatch(setAcceptedFriends({ ...friendsPage, results: (friendsPage?.results ?? []).map(normalizeFriend) }))
      dispatch(setIncomingRequests(receivedPage))
      dispatch(setOutgoingRequests(sentPage))
    } catch (requestError) {
      const message = getApiError(requestError, 'We could not load your friends right now.').message
      dispatch(acceptedFriendsFailed(message))
      dispatch(requestsFailed(message))
    }
  }, [dispatch])

  useEffect(() => {
    if (isFresh(lastLoadedAt)) return undefined
    loadDirectory(!lastLoadedAt)
    return undefined
  }, [lastLoadedAt, loadDirectory])

  const visibleFriends = useMemo(() => {
    const query = searchQuery.trim().toLowerCase()
    const filtered = query
      ? acceptedFriends.filter((friend) => friend.name.toLowerCase().includes(query))
      : acceptedFriends
    return [...filtered].sort((a, b) => {
      const comparison = a.name.localeCompare(b.name)
      return sortDirection === 'asc' ? comparison : -comparison
    })
  }, [acceptedFriends, searchQuery, sortDirection])

  async function handleConfirmRemove(friend) {
    setIsRemoving(true)
    dispatch(friendMutationStarted())
    try {
      await friendsApi.removeFriend(friend.friendshipId)
      dispatch(removeFriendFromState(friend.friendshipId))
      dispatch(friendMutationFinished())
      setFriendToRemove(null)
    } catch (requestError) {
      dispatch(friendMutationFailed(getApiError(requestError, 'This friendship could not be removed.').message))
    } finally {
      setIsRemoving(false)
    }
  }

  async function handleRequestAction(action, requestId) {
    setBusyRequest({ id: requestId, action })
    dispatch(friendMutationStarted())
    try {
      if (action === 'accept') await friendsApi.acceptRequest(requestId)
      else await friendsApi.rejectRequest(requestId)
      await loadDirectory()
      dispatch(friendMutationFinished())
    } catch (requestError) {
      dispatch(friendMutationFailed(getApiError(requestError, 'That friend request could not be updated.').message))
    } finally {
      setBusyRequest(null)
    }
  }

  async function loadNextPage(kind, url) {
    if (!url) return
    try {
      const page = await friendsApi.page(url)
      if (kind === 'friends') {
        dispatch(appendAcceptedFriends({ ...page, results: (page?.results ?? []).map(normalizeFriend) }))
      } else if (kind === 'received') {
        dispatch(appendIncomingRequests(page))
      } else {
        dispatch(appendOutgoingRequests(page))
      }
    } catch (requestError) {
      dispatch(friendMutationFailed(getApiError(requestError, 'More friend data could not be loaded.').message))
    }
  }

  const isLoading = acceptedStatus === 'loading'
  const hasAcceptedFriends = acceptedFriends.length > 0
  const isInitialLoading = (acceptedStatus === 'loading' || requestsStatus === 'loading') && !lastLoadedAt

  if (isInitialLoading) {
    return <DashboardLayout pageTitle="Your circle / Friends"><FriendsSkeleton /></DashboardLayout>
  }

  return (
    <DashboardLayout pageTitle="Your circle / Friends">
      <div className="friends-page">
        <section aria-label="Your friends" className="friends-page-header sm:flex sm:items-start sm:justify-between sm:gap-6">
          <div>
            <h1 className="font-display text-[34px] leading-[1.08] tracking-[-0.05em] text-espresso sm:text-[38px] lg:text-[42px]">Your friends</h1>
            <p className="mt-2 text-[14px] text-muted">Good food starts with good company.</p>
          </div>
          <Link to="/friends/add" className="mt-5 inline-flex min-h-[46px] w-full items-center justify-center rounded-[10px] bg-[#603813] px-5 py-2.5 text-[13px] font-semibold text-white transition-colors hover:bg-espresso sm:mt-1 sm:w-auto sm:shrink-0">Add Friend</Link>
        </section>

        {error && <div className="friends-directory-message" role="alert">{error}</div>}
        {isLoading ? <div className="friends-directory-message" role="status">Loading your friends…</div> : hasAcceptedFriends ? (
          <>
            <div className="mt-6">
              <label htmlFor="friends-search" className="sr-only">Search friends by name</label>
              <input id="friends-search" type="search" value={searchQuery} onChange={(event) => setSearchQuery(event.target.value)} placeholder="Search friends by name" className="block w-full rounded-[12px] border border-[#e7d8c6] bg-white px-4 py-3.5 text-[14px] text-espresso outline-none placeholder:text-muted focus:border-coffee" />
            </div>
            <div className="mt-5 flex items-center justify-between gap-4 text-[12px]">
              <p className="font-semibold text-espresso">All friends ({acceptedPage.count})</p>
              <button type="button" onClick={() => setSortDirection((current) => current === 'asc' ? 'desc' : 'asc')} className="cursor-pointer font-medium text-muted hover:text-espresso">Sort: {sortDirection === 'asc' ? 'A-Z' : 'Z-A'}</button>
            </div>
            {visibleFriends.length > 0 ? <div className="mt-4 space-y-4">{visibleFriends.map((friend) => <FriendCard key={friend.friendshipId} friend={friend} onRequestRemove={setFriendToRemove} />)}</div> : <div className="mt-4 rounded-[18px] bg-white p-8 text-center text-[13px] text-muted">No friends match your search.</div>}
            {acceptedPage.next && <button type="button" onClick={() => loadNextPage('friends', acceptedPage.next)} className="button-secondary mt-5">Load more friends</button>}
          </>
        ) : (
          <>
            <p className="friends-empty-count">All friends (0)</p>
            <section className="friends-empty-card" aria-labelledby="friends-empty-heading">
              <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-full bg-soft-beige text-coffee"><Users size={20} strokeWidth={1.8} aria-hidden="true" /></div>
              <h2 id="friends-empty-heading">Your circle starts with one friend.</h2>
              <p>Find a friend on Foody, send a request, and make your next chai break a shared one.</p>
              <Link to="/friends/add" className="friends-empty-action">Find Friends</Link>
            </section>
          </>
        )}

        {requestsStatus === 'loading' ? <p className="mt-8 text-[13px] text-muted">Loading friend requests…</p> : (incomingRequests.length > 0 || outgoingRequests.length > 0) && (
          <section className="mt-10 space-y-7" aria-labelledby="pending-requests-heading">
            <h2 id="pending-requests-heading" className="font-display text-[26px] tracking-[-0.04em] text-espresso">Pending requests</h2>
            {incomingRequests.length > 0 && <div className="space-y-3"><h3 className="text-[12px] font-semibold uppercase tracking-[0.12em] text-coffee">Received</h3>{incomingRequests.map((request) => <PendingFriendRequestCard key={request.id} request={request} direction="received" busy={busyRequest?.id === request.id ? busyRequest.action : null} onAccept={(id) => handleRequestAction('accept', id)} onReject={(id) => handleRequestAction('reject', id)} />)}{incomingPage.next && <button type="button" onClick={() => loadNextPage('received', incomingPage.next)} className="button-secondary">Load more received</button>}</div>}
            {outgoingRequests.length > 0 && <div className="space-y-3"><h3 className="text-[12px] font-semibold uppercase tracking-[0.12em] text-coffee">Sent</h3>{outgoingRequests.map((request) => <PendingFriendRequestCard key={request.id} request={request} direction="sent" busy={null} onAccept={() => {}} onReject={() => {}} />)}{outgoingPage.next && <button type="button" onClick={() => loadNextPage('sent', outgoingPage.next)} className="button-secondary">Load more sent</button>}</div>}
          </section>
        )}

        <RemoveFriendDialog friend={friendToRemove} onCancel={() => setFriendToRemove(null)} onConfirm={handleConfirmRemove} />
        {isRemoving && <span className="sr-only" role="status">Removing friendship…</span>}
      </div>
    </DashboardLayout>
  )
}
