import { useEffect, useMemo, useState } from 'react'
import { useDispatch, useSelector } from 'react-redux'
import { useNavigate } from 'react-router-dom'
import { Avatar } from '../components/Avatar'
import { currentUser, friendsList } from '../data/dashboardData'
import { DashboardLayout } from '../layouts/DashboardLayout'
import { createGroup, getGroupIdForParticipantSet } from '../store/groupSlice'
import { getParticipantSetKey } from '../store/groupSelectionSlice'

const acceptedFriends = friendsList.filter((friend) => friend.accepted !== false)

function getFirstName(name) {
  return name.split(' ')[0]
}

function getGroupSlug(name, participantSetKey) {
  const slug = name
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')

  return `${slug || 'foody-group'}-${participantSetKey.replaceAll('|', '-')}`
}

function PayerRadio({ person, isSelected, onSelect, disabled = false }) {
  return (
    <label className={`preview-payer-row${isSelected ? ' is-selected' : ''}${disabled ? ' is-disabled' : ''}`}>
      <input
        type="radio"
        name="first-payer"
        value={person.id}
        checked={isSelected}
        onChange={() => onSelect(person.id)}
        disabled={disabled}
        className="preview-payer-radio"
        aria-label={`Select ${person.name} as first payer`}
      />
      <Avatar src={person.avatar} name={person.name} sizeClass="h-10 w-10" />
      <span>{person.name}{person.id === 'aarav' ? ' (you)' : ''}</span>
    </label>
  )
}

function StatusBanner({ existingGroup, participantCount }) {
  return (
    <section className="preview-status-banner" aria-live="polite">
      <h2>
        {existingGroup
          ? `Exact match found · ${participantCount} of ${participantCount} members`
          : 'A new circle for this combination'}
      </h2>
      <p>
        {existingGroup
          ? `This member combination already exists. Foody will open ${existingGroup.name} and keep its saved rotation.`
          : 'No group with these exact members exists. A new group will be created.'}
      </p>
    </section>
  )
}

function GroupDetailsCard({ groupName, onGroupNameChange, participants, disabled, existingGroup }) {
  const participantLabel = participants
    .map((person) => (person.id === 'aarav' ? 'You' : getFirstName(person.name)))
    .join(', ')

  if (existingGroup) {
    const lastPayer = participants.find((person) => person.id === existingGroup.lastPayerId)

    return (
      <section className="preview-card preview-existing-group-card" aria-labelledby="group-details-heading">
        <p className="preview-existing-label">Existing group</p>
        <h2 id="group-details-heading" className="preview-existing-group-name">{existingGroup.name}</h2>
        <p className="preview-existing-group-meta">
          {participants.length} participants · {existingGroup.paymentCount ?? 0} payments recorded
        </p>
        <p className="preview-existing-group-meta">
          Last paid by {lastPayer?.name ?? 'a group member'} · {existingGroup.lastPaymentDate ?? 'Recently'}
        </p>
      </section>
    )
  }

  return (
    <section className="preview-card preview-details-card" aria-labelledby="group-details-heading">
      <h2 id="group-details-heading" className="preview-card-title">Group details</h2>
      <label htmlFor="preview-group-name" className="preview-field-label">Group name</label>
      <input
        id="preview-group-name"
        value={groupName}
        onChange={(event) => onGroupNameChange(event.target.value)}
        disabled={disabled}
        className="preview-group-name-input"
        aria-label="Group name"
      />
      <p className="preview-participant-label">{participants.length} participants · {participantLabel}</p>
    </section>
  )
}

function FirstPayerCard({ participants, firstPayerId, onSelect, existingGroup }) {
  const firstPayer = participants.find((person) => person.id === firstPayerId)

  if (existingGroup) {
    return (
      <section className="preview-card preview-existing-payer-card" aria-labelledby="first-payer-heading">
        <h2 id="first-payer-heading" className="preview-card-title">Saved rotation</h2>
        <p className="preview-card-description">Your current turn stays exactly where it was.</p>

        <div className="preview-rotation-list">
          {participants.map((person, index) => {
            const isCurrentPayer = person.id === firstPayerId

            return (
              <div
                key={person.id}
                className={`preview-rotation-row${isCurrentPayer ? ' is-current' : ''}`}
              >
                <span className="preview-rotation-number">{String(index + 1).padStart(2, '0')}</span>
                <Avatar src={person.avatar} name={person.name} sizeClass="h-10 w-10" />
                <span className="min-w-0 truncate">
                  {person.name}{person.id === 'aarav' ? ' (you)' : ''}
                </span>
                {isCurrentPayer && <span className="preview-up-next">Up next</span>}
              </div>
            )
          })}
        </div>

        <p className="preview-payer-summary">No new first-payer choice. No rotation reset.</p>
      </section>
    )
  }

  return (
    <section className="preview-card preview-payer-card" aria-labelledby="first-payer-heading">
      <h2 id="first-payer-heading" className="preview-card-title">
        {existingGroup ? 'Saved rotation' : 'Who treats first?'}
      </h2>
      <p className="preview-card-description">
        {existingGroup
          ? 'This group already has a saved rotation. The first payer cannot be changed here.'
          : 'Choose one member manually. This sets the first turn for this new group only.'}
      </p>

      <div className="preview-payer-list">
        {participants.map((person) => (
          <PayerRadio
            key={person.id}
            person={person}
            isSelected={person.id === firstPayerId}
            onSelect={onSelect}
            disabled={Boolean(existingGroup)}
          />
        ))}
      </div>

      <p className="preview-payer-summary">
        {existingGroup
          ? `First payer: ${firstPayer?.name ?? 'Saved rotation'} · Saved rotation`
          : `First payer: ${firstPayer?.name ?? 'Choose a member'} · Selected by you`}
      </p>
    </section>
  )
}

function SelectedMembersCard({ participants, existingGroup }) {
  return (
    <section className="preview-card preview-members-card" aria-labelledby="selected-members-heading">
      <h2 id="selected-members-heading" className="preview-card-title">
        {existingGroup ? 'Matched members' : 'Selected members'} ({participants.length})
      </h2>
      <div className="preview-members-list">
        {participants.map((person) => (
          <div key={person.id} className="preview-member-row">
            <Avatar src={person.avatar} name={person.name} sizeClass="h-10 w-10" />
            <span>
              <strong>{person.name}{person.id === 'aarav' ? ' (you)' : ''}</strong>
              <small>{person.email}</small>
            </span>
          </div>
        ))}
      </div>
    </section>
  )
}

function PreviewInfoCard({ existingGroup }) {
  return (
    <aside className={`preview-info-card${existingGroup ? ' preview-existing-info-card' : ''}`}>
      <h2>{existingGroup ? 'Same members. Same group.' : 'A group is its people.'}</h2>
      <p>
        {existingGroup
          ? 'Selection order doesn’t change this match. The full member set—including you—identifies the group. Different combinations stay separate.'
          : 'The same complete member set always opens the same group, in any selection order. A different combination is a separate group.'}
      </p>
    </aside>
  )
}

export function GroupPreviewPage() {
  const dispatch = useDispatch()
  const navigate = useNavigate()
  const selectedFriendIds = useSelector((state) => state.groupSelection.selectedFriendIds)
  const groups = useSelector((state) => state.groups.groups)
  const [groupName, setGroupName] = useState('Evening Bites')
  const [firstPayerId, setFirstPayerId] = useState('isha')
  const [isCreating, setIsCreating] = useState(false)

  const selectedFriends = useMemo(
    () => acceptedFriends.filter((friend) => selectedFriendIds.includes(friend.id)),
    [selectedFriendIds],
  )
  const participants = useMemo(() => [currentUser, ...selectedFriends], [selectedFriends])
  const participantSetKey = getParticipantSetKey(selectedFriends.map((friend) => friend.id))
  const existingGroup = groups.find((group) => group.participantSetKey === participantSetKey)
  const savedRotationParticipants = existingGroup
    ? existingGroup.rotationIds
        .map((id) => participants.find((person) => person.id === id))
        .filter(Boolean)
    : participants
  const firstPayer = participants.find((person) => person.id === (existingGroup?.firstPayerId ?? firstPayerId))
  const hasValidSelection = selectedFriends.length > 0
  const hasValidNewGroup = groupName.trim().length > 0 && Boolean(firstPayerId)

  useEffect(() => {
    if (!hasValidSelection) {
      navigate('/groups/create', { replace: true })
    }
  }, [hasValidSelection, navigate])

  useEffect(() => {
    if (!existingGroup && !participants.some((person) => person.id === firstPayerId)) {
      setFirstPayerId(selectedFriends[0]?.id ?? null)
    }
  }, [existingGroup, firstPayerId, participants, selectedFriends])

  if (!hasValidSelection) return null

  function handleCreateOrOpen() {
    if (existingGroup) {
      navigate(`/groups/${existingGroup.id}`)
      return
    }

    if (!hasValidNewGroup || isCreating) return

    setIsCreating(true)
    const memberIds = participants.map((person) => person.id)
    const rotationIds = [firstPayerId, ...memberIds.filter((id) => id !== firstPayerId)]
    const groupId = getGroupIdForParticipantSet(participantSetKey)
    const payer = participants.find((person) => person.id === firstPayerId)

    dispatch(
      createGroup({
        id: groupId,
        slug: getGroupSlug(groupName, participantSetKey),
        name: groupName.trim(),
        membersLabel: participants.map((person) => (person.id === 'aarav' ? 'You' : person.name.split(' ')[0])).join(', '),
        memberIds,
        rotationIds,
        firstPayerId,
        participantSetKey,
        nextName: payer.name,
        nextDisplay: payer.id === 'aarav' ? 'Aarav (you)' : getFirstName(payer.name),
        nextAvatar: payer.avatar,
      }),
    )
    navigate(`/groups/${groupId}`)
  }

  return (
    <DashboardLayout pageTitle="Your circle / Group preview">
      <div className="group-preview-page">
        <div className="group-step-indicator" aria-label="Group creation progress">
          <span>1&nbsp; Participants</span>
          <span className="is-active">2&nbsp; Preview</span>
        </div>

        <button type="button" onClick={() => navigate('/groups/create')} className="preview-change-participants">
          ← Change participants
        </button>

        <section className="preview-page-heading" aria-labelledby="preview-page-title">
          <h1 id="preview-page-title">
            {existingGroup ? 'Your circle is already here.' : 'Your circle, ready to go.'}
          </h1>
          <p>
            {existingGroup
              ? 'The same people, with your place in the rotation saved.'
              : 'Review your group and choose who treats first.'}
          </p>
        </section>

        <StatusBanner existingGroup={existingGroup} participantCount={participants.length} />

        <div className="preview-content-grid">
          <div className="preview-main-column">
            <GroupDetailsCard
              groupName={existingGroup?.name ?? groupName}
              onGroupNameChange={setGroupName}
              participants={participants}
              disabled={Boolean(existingGroup)}
              existingGroup={existingGroup}
            />
            <FirstPayerCard
              participants={savedRotationParticipants}
              firstPayerId={existingGroup?.firstPayerId ?? firstPayerId}
              onSelect={setFirstPayerId}
              existingGroup={existingGroup}
            />
          </div>

          <div className="preview-side-column">
            <SelectedMembersCard participants={participants} existingGroup={existingGroup} />
            <PreviewInfoCard existingGroup={existingGroup} />
            <button
              type="button"
              onClick={handleCreateOrOpen}
              disabled={!existingGroup && (!hasValidNewGroup || isCreating)}
              className="preview-primary-button"
            >
              {existingGroup ? 'Open Group' : isCreating ? 'Creating…' : 'Create Group'}
            </button>
            <p className="preview-confirmation-text">
              {existingGroup
                ? `Opens ${existingGroup.name} with its saved rotation.`
                : `Creates ${groupName.trim() || 'your group'} with ${firstPayer?.name ?? 'your selected member'} as the first payer.`}
            </p>
          </div>
        </div>
      </div>
    </DashboardLayout>
  )
}
