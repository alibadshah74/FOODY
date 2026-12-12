import { useEffect, useRef, useState } from 'react'
import { ArrowLeft } from 'lucide-react'
import { useDispatch } from 'react-redux'
import { Link } from 'react-router-dom'
import { FriendSearchEmptyState } from '../components/friends/FriendSearchEmptyState'
import { FriendSearchInput } from '../components/friends/FriendSearchInput'
import { FriendSearchLoadingState } from '../components/friends/FriendSearchLoadingState'
import { FriendSearchResultCard } from '../components/friends/FriendSearchResultCard'
import { friendsApi, getApiError } from '../services/api'
import {
  friendMutationFailed,
  friendMutationFinished,
  friendMutationStarted,
} from '../store/friendsSlice'
import { DashboardLayout } from '../layouts/DashboardLayout'

function getSearchStatus(user, localStatuses) {
  if (localStatuses[user.id]) return localStatuses[user.id]
  if (user.friendship_status === 'accepted') return 'existing'
  if (user.friendship_status === 'pending') return 'pending'
  return 'available'
}

export function AddFriendsPage() {
  const dispatch = useDispatch()
  const searchInputRef = useRef(null)
  const requestSequence = useRef(0)
  const [searchQuery, setSearchQuery] = useState('')
  const [searchResults, setSearchResults] = useState([])
  const [searchStatus, setSearchStatus] = useState('ready')
  const [searchNext, setSearchNext] = useState(null)
  const [isLoadingMore, setIsLoadingMore] = useState(false)
  const [searchError, setSearchError] = useState('')
  const [requestStatuses, setRequestStatuses] = useState({})
  const [requestError, setRequestError] = useState('')
  const [submittingUserId, setSubmittingUserId] = useState(null)

  useEffect(() => {
    const query = searchQuery.trim()
    const sequence = ++requestSequence.current
    const controller = new AbortController()

    if (query.length < 2) {
      setSearchResults([])
      setSearchNext(null)
      setSearchStatus('ready')
      setSearchError('')
      return () => controller.abort()
    }

    setSearchStatus('loading')
    setSearchError('')
    const debounceId = window.setTimeout(async () => {
      try {
        const page = await friendsApi.searchUsers(query, { signal: controller.signal })
        if (controller.signal.aborted || sequence !== requestSequence.current) return
        setSearchResults(page?.results ?? [])
        setSearchNext(page?.next ?? null)
        setSearchStatus('ready')
      } catch (error) {
        if (controller.signal.aborted || sequence !== requestSequence.current) return
        setSearchError(getApiError(error, 'We could not search for people right now.').message)
        setSearchStatus('error')
      }
    }, 300)

    return () => {
      window.clearTimeout(debounceId)
      controller.abort()
    }
  }, [searchQuery])

  async function handleSendRequest(userId) {
    if (submittingUserId || getSearchStatus({ id: userId }, requestStatuses) !== 'available') return
    setSubmittingUserId(userId)
    setRequestError('')
    dispatch(friendMutationStarted())
    try {
      await friendsApi.sendRequest(userId)
      setRequestStatuses((current) => ({ ...current, [userId]: 'pending' }))
      dispatch(friendMutationFinished())
    } catch (error) {
      const apiError = getApiError(error, 'That friend request could not be sent.')
      setRequestError(apiError.message)
      dispatch(friendMutationFailed(apiError.message))
    } finally {
      setSubmittingUserId(null)
    }
  }

  function handleSearchChange(value) {
    setSearchQuery(value)
    setSearchNext(null)
    setRequestError('')
  }

  function handleClearSearch() {
    setSearchQuery('')
    setSearchResults([])
    setSearchNext(null)
    setSearchStatus('ready')
    setSearchError('')
    setRequestError('')
    window.requestAnimationFrame(() => searchInputRef.current?.focus())
  }

  async function handleLoadMore() {
    if (!searchNext || isLoadingMore) return
    const sequence = requestSequence.current
    setIsLoadingMore(true)
    try {
      const page = await friendsApi.page(searchNext)
      if (sequence !== requestSequence.current) return
      setSearchResults((current) => [...current, ...(page?.results ?? [])])
      setSearchNext(page?.next ?? null)
    } catch (error) {
      setSearchError(getApiError(error, 'More search results could not be loaded.').message)
    } finally {
      setIsLoadingMore(false)
    }
  }

  const query = searchQuery.trim()

  return (
    <DashboardLayout pageTitle="Your circle / Add friends">
      <div>
        <Link
          to="/friends"
          className="inline-flex items-center gap-1.5 text-[13px] font-medium text-coffee transition-colors hover:text-espresso focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-coffee"
        >
          <ArrowLeft size={14} strokeWidth={1.8} aria-hidden="true" />
          Back to Friends
        </Link>

        <section aria-labelledby="add-friends-heading" className="mt-9">
          <h1 id="add-friends-heading" className="font-display text-[34px] leading-[1.08] tracking-[-0.05em] text-espresso sm:text-[40px] lg:text-[42px]">
            Find your people
          </h1>
          <p className="mt-2 max-w-[620px] text-[14px] leading-[1.5] text-muted sm:text-[15px]">
            Search Foody by name or email, then send a friend request.
          </p>
        </section>

        <div className="mt-7">
          <FriendSearchInput value={searchQuery} onChange={handleSearchChange} onClear={handleClearSearch} inputRef={searchInputRef} />
        </div>

        <div aria-live="polite" aria-atomic="true" className="sr-only">
          {searchStatus === 'loading' ? `Searching for ${query}` : searchStatus === 'error' ? searchError : `${searchResults.length} people found`}
        </div>

        {requestError && <p className="mt-5 rounded-[12px] bg-[#fff1ef] px-4 py-3 text-xs text-red-800" role="alert">{requestError}</p>}

        {searchStatus === 'loading' ? (
          <FriendSearchLoadingState query={query} />
        ) : searchStatus === 'error' ? (
          <section className="mt-7 rounded-[18px] bg-white px-6 py-10 text-center" role="alert">
            <h2 className="font-display text-[24px] leading-tight tracking-[-0.04em] text-espresso">Search unavailable</h2>
            <p className="mx-auto mt-2 max-w-[360px] text-[13px] leading-[1.5] text-muted">{searchError}</p>
          </section>
        ) : !query ? (
          <section className="mt-7 rounded-[18px] bg-white px-6 py-10 text-center">
            <h2 className="font-display text-[24px] leading-tight tracking-[-0.04em] text-espresso">Search for a friend</h2>
            <p className="mx-auto mt-2 max-w-[360px] text-[13px] leading-[1.5] text-muted">Enter at least two characters to find registered Foody members.</p>
          </section>
        ) : (
          <>
            <div className="mt-7 flex items-center justify-between gap-4">
              <h2 className="font-display text-[25px] leading-tight tracking-[-0.04em] text-espresso sm:text-[26px]">Search results</h2>
              {searchResults.length > 0 && <p className="text-[12px] text-muted">{searchResults.length} {searchResults.length === 1 ? 'person' : 'people'} found</p>}
            </div>

            <div className="mt-6 space-y-4" aria-busy="false">
              {searchResults.length > 0 ? searchResults.map((user) => (
                <FriendSearchResultCard
                  key={user.id}
                  user={user}
                  status={getSearchStatus(user, requestStatuses)}
                  onSendRequest={handleSendRequest}
                />
              )) : <FriendSearchEmptyState query={query} onClear={handleClearSearch} />}
            </div>

            {searchNext && <button type="button" disabled={isLoadingMore} onClick={handleLoadMore} className="button-secondary mt-5">{isLoadingMore ? 'Loading…' : 'Load more results'}</button>}

            {searchResults.length > 0 && (
              <aside className="mt-7 rounded-[16px] bg-soft-beige px-5 py-5 sm:px-6">
                <h2 className="font-display text-[22px] leading-tight tracking-[-0.035em] text-coffee">A friendly first step</h2>
                <p className="mt-2 max-w-[660px] text-[13px] leading-[1.5] text-muted">Once your request is accepted, you can add this friend to a group.</p>
              </aside>
            )}
          </>
        )}
      </div>
    </DashboardLayout>
  )
}
