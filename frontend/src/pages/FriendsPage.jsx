import { useMemo, useState } from 'react'
import { Users } from 'lucide-react'
import { useDispatch, useSelector } from 'react-redux'
import { Link } from 'react-router-dom'
import { FriendCard } from '../components/friends/FriendCard'
import { RemoveFriendDialog } from '../components/friends/RemoveFriendDialog'
import { friendsList as initialFriends } from '../data/dashboardData'
import { DashboardLayout } from '../layouts/DashboardLayout'
import { removeAcceptedFriend } from '../store/friendsSlice'

/**
 * Friends directory page. The accepted directory is state-driven so the page
 * can distinguish an empty circle from loading, errors, and search misses.
 */
export function FriendsPage() {
  const dispatch = useDispatch()
  const { acceptedFriendIds, status, error } = useSelector((state) => state.friendsDirectory)
  const friends = useMemo(
    () => initialFriends.filter((friend) => acceptedFriendIds.includes(friend.id)),
    [acceptedFriendIds],
  )
  const [searchQuery, setSearchQuery] = useState('')
  const [sortDirection, setSortDirection] = useState('asc')
  const [friendToRemove, setFriendToRemove] = useState(null)

  const visibleFriends = useMemo(() => {
    const query = searchQuery.trim().toLowerCase()
    const filtered = query
      ? friends.filter(
          (friend) =>
            friend.name.toLowerCase().includes(query) ||
            friend.email.toLowerCase().includes(query),
        )
      : friends

    return [...filtered].sort((a, b) => {
      const comparison = a.name.localeCompare(b.name)
      return sortDirection === 'asc' ? comparison : -comparison
    })
  }, [friends, searchQuery, sortDirection])

  function handleConfirmRemove(friendId) {
    dispatch(removeAcceptedFriend(friendId))
    setFriendToRemove(null)
  }

  const hasAcceptedFriends = friends.length > 0

  return (
    <DashboardLayout pageTitle="Your circle / Friends">
      <div className="friends-page">
        <section
          aria-label="Your friends"
          className="friends-page-header sm:flex sm:items-start sm:justify-between sm:gap-6"
        >
          <div>
            <h1 className="font-display text-[34px] leading-[1.08] tracking-[-0.05em] text-espresso sm:text-[38px] lg:text-[42px]">
              Your friends
            </h1>
            <p className="mt-2 text-[14px] text-muted">
              Good food starts with good company.
            </p>
          </div>

          <Link
            to="/friends/add"
            className="mt-5 inline-flex min-h-[46px] w-full items-center justify-center rounded-[10px] bg-[#603813] px-5 py-2.5 text-[13px] font-semibold text-white transition-colors hover:bg-espresso focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-coffee sm:mt-1 sm:w-auto sm:shrink-0"
          >
            Add Friend
          </Link>
        </section>

        {status === 'loading' ? (
          <div className="friends-directory-message" role="status">
            Loading your friends...
          </div>
        ) : status === 'error' ? (
          <div className="friends-directory-message" role="alert">
            {error || 'We could not load your friends right now.'}
          </div>
        ) : hasAcceptedFriends ? (
          <>
            <div className="mt-6">
              <label htmlFor="friends-search" className="sr-only">
                Search friends by name or email
              </label>
              <input
                id="friends-search"
                type="search"
                value={searchQuery}
                onChange={(event) => setSearchQuery(event.target.value)}
                placeholder="Search friends by name or email"
                className="block w-full rounded-[12px] border border-[#e7d8c6] bg-white px-4 py-3.5 text-[14px] text-espresso outline-none transition-colors placeholder:text-muted focus:border-coffee focus:ring-3 focus:ring-coffee/12"
              />
            </div>

            <div className="mt-5 flex items-center justify-between gap-4 text-[12px]">
              <p className="font-semibold text-espresso">All friends ({friends.length})</p>
              <button
                type="button"
                onClick={() => setSortDirection((current) => (current === 'asc' ? 'desc' : 'asc'))}
                className="cursor-pointer font-medium text-muted transition-colors hover:text-espresso focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-coffee"
                aria-label={`Sort friends alphabetically (${sortDirection === 'asc' ? 'A to Z' : 'Z to A'})`}
              >
                Sort: {sortDirection === 'asc' ? 'A-Z' : 'Z-A'}
              </button>
            </div>

            {visibleFriends.length > 0 ? (
              <div className="mt-4 space-y-4">
                {visibleFriends.map((friend) => (
                  <FriendCard
                    key={friend.id}
                    friend={friend}
                    onRequestRemove={setFriendToRemove}
                  />
                ))}
              </div>
            ) : (
              <div className="mt-4 rounded-[18px] bg-white p-8 text-center shadow-[0_2px_10px_rgba(59,32,15,0.03)] sm:p-10">
                <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-full bg-soft-beige text-coffee">
                  <Users size={20} strokeWidth={1.8} aria-hidden="true" />
                </div>
                <h2 className="mt-4 font-display text-[22px] leading-tight tracking-[-0.03em] text-espresso">
                  No friends match your search
                </h2>
                <p className="mx-auto mt-2 max-w-[360px] text-[13px] leading-[1.5] text-muted">
                  We could not find anyone matching &quot;{searchQuery.trim()}&quot;. Try another name or email.
                </p>
                <button
                  type="button"
                  onClick={() => setSearchQuery('')}
                  className="mt-6 inline-flex min-h-[42px] cursor-pointer items-center justify-center rounded-[10px] border border-[#e7d8c6] bg-white px-5 py-2 text-[13px] font-semibold text-espresso transition-colors hover:bg-cream"
                >
                  Clear search
                </button>
              </div>
            )}

            <p className="mt-7 text-[12px] text-muted">
              Friends stay connected across all of your groups.
            </p>
          </>
        ) : (
          <>
            <p className="friends-empty-count">All friends (0)</p>
            <section className="friends-empty-card" aria-labelledby="friends-empty-heading">
              <h2 id="friends-empty-heading">Your circle starts with one friend.</h2>
              <p>
                Find a friend on Foody, send a request, and make your next chai break a shared one.
              </p>
              <Link to="/friends/add" className="friends-empty-action">
                Find Friends
              </Link>
              <p className="friends-empty-helper">Accepted friends will appear here.</p>
            </section>
          </>
        )}

        <RemoveFriendDialog
          friend={friendToRemove}
          onCancel={() => setFriendToRemove(null)}
          onConfirm={handleConfirmRemove}
        />
      </div>
    </DashboardLayout>
  )
}
