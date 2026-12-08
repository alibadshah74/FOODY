import { useMemo, useState } from 'react'
import { useDispatch, useSelector } from 'react-redux'
import { useNavigate } from 'react-router-dom'
import { Avatar } from '../components/Avatar'
import { currentUser, friendsList } from '../data/dashboardData'
import { DashboardLayout } from '../layouts/DashboardLayout'
import {
  getParticipantSetKey,
  setSelectedFriends,
  toggleFriend,
} from '../store/groupSelectionSlice'

const acceptedFriends = friendsList.filter((friend) => friend.accepted !== false)

function CheckBox({ checked, label, onChange }) {
  return (
    <input
      type="checkbox"
      checked={checked}
      onChange={onChange}
      aria-label={label}
      className="group-checkbox"
    />
  )
}

function FriendsCard({ searchQuery, onSearchChange, selectedFriendIds, onToggle, onSelectAll }) {
  const normalizedQuery = searchQuery.trim().toLowerCase()
  const visibleFriends = useMemo(() => {
    if (!normalizedQuery) return acceptedFriends

    return acceptedFriends.filter(
      (friend) =>
        friend.name.toLowerCase().includes(normalizedQuery) ||
        friend.email.toLowerCase().includes(normalizedQuery),
    )
  }, [normalizedQuery])

  const allVisibleSelected =
    visibleFriends.length > 0 && visibleFriends.every((friend) => selectedFriendIds.includes(friend.id))

  return (
    <section className="group-card friends-card" aria-labelledby="friends-heading">
      <h2 id="friends-heading" className="group-card-title">
        Your friends
      </h2>

      <label htmlFor="group-friend-search" className="sr-only">
        Search your friends by name or email
      </label>
      <input
        id="group-friend-search"
        type="search"
        value={searchQuery}
        onChange={(event) => onSearchChange(event.target.value)}
        placeholder="Search your friends"
        className="group-search"
      />

      <div className="group-selection-meta">
        <p>{selectedFriendIds.length} of {acceptedFriends.length} friends selected</p>
        <button
          type="button"
          onClick={onSelectAll}
          disabled={visibleFriends.length === 0}
          className="group-select-all"
          aria-label={allVisibleSelected ? 'Deselect all visible friends' : 'Select all visible friends'}
        >
          {allVisibleSelected ? 'Deselect all' : 'Select all'}
        </button>
      </div>

      <div className="group-friends-list">
        {visibleFriends.length > 0 ? (
          visibleFriends.map((friend) => {
            const isSelected = selectedFriendIds.includes(friend.id)

            return (
              <label key={friend.id} className={`group-friend-row${isSelected ? ' is-selected' : ''}`}>
                <CheckBox
                  checked={isSelected}
                  label={`${isSelected ? 'Remove' : 'Add'} ${friend.name}`}
                  onChange={() => onToggle(friend.id)}
                />
                <Avatar src={friend.avatar} name={friend.name} sizeClass="h-10 w-10" />
                <span className="min-w-0">
                  <span className="group-friend-name">{friend.name}</span>
                  <span className="group-friend-email">{friend.email}</span>
                </span>
              </label>
            )
          })
        ) : (
          <p className="group-empty-state">No accepted friends match your search.</p>
        )}
      </div>
    </section>
  )
}

function ParticipantsCard({ selectedFriends, onRemove, onContinue, canContinue }) {
  const participantCount = selectedFriends.length + 1

  return (
    <section className="group-card participants-card" aria-labelledby="participants-heading">
      <h2 id="participants-heading" className="group-card-title">
        Your table of {participantCount}
      </h2>
      <p className="group-card-subtitle">You + {selectedFriends.length} selected {selectedFriends.length === 1 ? 'friend' : 'friends'}</p>

      <div className="participants-list">
        <div className="participant-row">
          <Avatar src={currentUser.avatar} name={currentUser.name} sizeClass="h-10 w-10" />
          <span>{currentUser.name} (you)</span>
        </div>

        {selectedFriends.map((friend) => (
          <div key={friend.id} className="participant-row">
            <Avatar src={friend.avatar} name={friend.name} sizeClass="h-10 w-10" />
            <span>{friend.name}</span>
            <button
              type="button"
              onClick={() => onRemove(friend.id)}
              className="participant-remove"
              aria-label={`Remove ${friend.name}`}
            >
              ×
            </button>
          </div>
        ))}
      </div>

      <button
        type="button"
        onClick={onContinue}
        disabled={!canContinue}
        className="group-continue"
      >
        Continue
      </button>
    </section>
  )
}

function GroupInfoCard() {
  return (
    <aside className="group-info-card">
      <h2>Same people. Same group.</h2>
      <p>
        Selection order doesn’t matter. We’ll check the complete member set, including you, before creating a group.
      </p>
    </aside>
  )
}

export function GroupCreatePage() {
  const dispatch = useDispatch()
  const navigate = useNavigate()
  const selectedFriendIds = useSelector((state) => state.groupSelection.selectedFriendIds)
  const [searchQuery, setSearchQuery] = useState('')

  const selectedFriends = useMemo(
    () => acceptedFriends.filter((friend) => selectedFriendIds.includes(friend.id)),
    [selectedFriendIds],
  )
  const selectedAcceptedIds = selectedFriends.map((friend) => friend.id)
  const canContinue = selectedAcceptedIds.length > 0

  function handleToggle(friendId) {
    dispatch(toggleFriend(friendId))
  }

  function handleSelectAll() {
    const query = searchQuery.trim().toLowerCase()
    const visibleIds = acceptedFriends
      .filter(
        (friend) =>
          !query ||
          friend.name.toLowerCase().includes(query) ||
          friend.email.toLowerCase().includes(query),
      )
      .map((friend) => friend.id)
    const allSelected = visibleIds.length > 0 && visibleIds.every((id) => selectedFriendIds.includes(id))

    dispatch(
      setSelectedFriends(
        allSelected
          ? selectedFriendIds.filter((id) => !visibleIds.includes(id))
          : [...selectedFriendIds, ...visibleIds],
      ),
    )
  }

  function handleContinue() {
    if (!canContinue) return
    // The canonical key is intentionally derived without creating or rotating a group.
    const participantSetKey = getParticipantSetKey(selectedAcceptedIds)
    navigate('/groups/preview', { state: { participantSetKey } })
  }

  return (
    <DashboardLayout pageTitle="Your circle / Select participants">
      <div className="group-create-page">
        <div className="group-step-indicator" aria-label="Group creation progress">
          <span className="is-active">1&nbsp; Participants</span>
          <span>2&nbsp; Preview</span>
        </div>

        <section className="group-page-heading" aria-labelledby="group-page-title">
          <h1 id="group-page-title">Who’s coming along?</h1>
          <p>Choose friends for this group. You’re included automatically.</p>
        </section>

        <div className="group-create-grid">
          <FriendsCard
            searchQuery={searchQuery}
            onSearchChange={setSearchQuery}
            selectedFriendIds={selectedAcceptedIds}
            onToggle={handleToggle}
            onSelectAll={handleSelectAll}
          />

          <div className="group-side-column">
            <ParticipantsCard
              selectedFriends={selectedFriends}
              onRemove={handleToggle}
              onContinue={handleContinue}
              canContinue={canContinue}
            />
            <GroupInfoCard />
          </div>
        </div>
      </div>
    </DashboardLayout>
  )
}
