import { useEffect, useMemo, useState } from 'react'
import { useDispatch, useSelector } from 'react-redux'
import { useNavigate } from 'react-router-dom'
import { Avatar } from '../components/Avatar'
import { DashboardLayout } from '../layouts/DashboardLayout'
import { friendsApi, getApiError } from '../services/api'
import { acceptedFriendsFailed, acceptedFriendsLoading, setAcceptedFriends } from '../store/friendsSlice'
import {
  setSelectedFriends,
  setSelectedGroupName,
  toggleFriend,
} from '../store/groupSelectionSlice'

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

function FriendsCard({ friends, searchQuery, onSearchChange, selectedFriendIds, onToggle, onSelectAll }) {
  const normalizedQuery = searchQuery.trim().toLowerCase()
  const visibleFriends = useMemo(() => {
    if (!normalizedQuery) return friends

    return friends.filter((friend) => friend.name.toLowerCase().includes(normalizedQuery))
  }, [friends, normalizedQuery])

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
        <p>{selectedFriendIds.length} of {friends.length} friends selected</p>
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
                <Avatar src={friend.profile_image} name={friend.name} sizeClass="h-10 w-10" />
                <span className="min-w-0">
                  <span className="group-friend-name">{friend.name}</span>
                  <span className="group-friend-email">Accepted friend</span>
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

function ParticipantsCard({ selectedFriends, authUser, onRemove, onContinue, canContinue }) {
  const participantCount = selectedFriends.length + 1

  return (
    <section className="group-card participants-card" aria-labelledby="participants-heading">
      <h2 id="participants-heading" className="group-card-title">
        Your table of {participantCount}
      </h2>
      <p className="group-card-subtitle">You + {selectedFriends.length} selected {selectedFriends.length === 1 ? 'friend' : 'friends'}</p>

      <div className="participants-list">
        <div className="participant-row">
          <Avatar src={authUser.profile_image} name={authUser.name} sizeClass="h-10 w-10" />
          <span>{authUser.name} (you)</span>
        </div>

        {selectedFriends.map((friend) => (
          <div key={friend.id} className="participant-row">
            <Avatar src={friend.profile_image} name={friend.name} sizeClass="h-10 w-10" />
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
  const savedGroupName = useSelector((state) => state.groupSelection.selectedGroupName)
  const authUser = useSelector((state) => state.auth.user)
  const { acceptedFriends, acceptedStatus } = useSelector((state) => state.friendsDirectory)
  const [searchQuery, setSearchQuery] = useState('')
  const [groupName, setGroupName] = useState(savedGroupName)
  const [groupNameError, setGroupNameError] = useState('')
  const [friendsAttempt, setFriendsAttempt] = useState(0)

  useEffect(() => {
    if (acceptedStatus === 'ready' || acceptedStatus === 'loading') return undefined
    dispatch(acceptedFriendsLoading())
    friendsApi.listFriends({ page_size: 50 })
      .then((page) => dispatch(setAcceptedFriends({ ...page, results: (page?.results ?? []).map((item) => ({ ...item.other_user, friendshipId: item.id })) })))
      .catch((error) => dispatch(acceptedFriendsFailed(getApiError(error, 'Accepted friends could not be loaded.').message)))
    return undefined
  }, [acceptedStatus, dispatch, friendsAttempt])

  const selectedFriends = useMemo(
    () => acceptedFriends.filter((friend) => selectedFriendIds.includes(friend.id)),
    [acceptedFriends, selectedFriendIds],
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
          friend.name.toLowerCase().includes(query),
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
    const normalizedGroupName = groupName.trim()
    if (normalizedGroupName.length > 100) {
      setGroupNameError('Group names must be 100 characters or fewer.')
      return
    }
    setGroupNameError('')
    dispatch(setSelectedFriends(selectedAcceptedIds))
    dispatch(setSelectedGroupName(normalizedGroupName))
    navigate('/groups/preview')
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

        <section className="group-name-field" aria-labelledby="group-name-label">
          <label id="group-name-label" htmlFor="group-name">Group name <span>(optional)</span></label>
          <input
            id="group-name"
            type="text"
            value={groupName}
            onChange={(event) => {
              setGroupName(event.target.value)
              if (groupNameError) setGroupNameError('')
            }}
            maxLength={100}
            placeholder="Friday chai circle"
            aria-invalid={Boolean(groupNameError)}
            aria-describedby={groupNameError ? 'group-name-error' : undefined}
          />
          {groupNameError && <p id="group-name-error" className="group-name-error" role="alert">{groupNameError}</p>}
        </section>

        <div className="group-create-grid">
          {acceptedStatus === 'loading' ? <p className="group-empty-state" role="status">Loading your accepted friends…</p> : acceptedStatus === 'error' ? <div className="group-empty-state" role="alert"><p>Could not load accepted friends.</p><button type="button" className="button-secondary" onClick={() => setFriendsAttempt((current) => current + 1)}>Try again</button></div> : <FriendsCard
            friends={acceptedFriends}
            searchQuery={searchQuery}
            onSearchChange={setSearchQuery}
            selectedFriendIds={selectedAcceptedIds}
            onToggle={handleToggle}
            onSelectAll={handleSelectAll}
          />}

          <div className="group-side-column">
            <ParticipantsCard
              selectedFriends={selectedFriends}
              authUser={authUser}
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
