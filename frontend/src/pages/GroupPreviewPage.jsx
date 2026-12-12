import { useEffect, useMemo, useRef, useState } from 'react'
import { useDispatch, useSelector } from 'react-redux'
import { useNavigate } from 'react-router-dom'
import { Avatar } from '../components/Avatar'
import { DashboardLayout } from '../layouts/DashboardLayout'
import { getApiError, groupsApi } from '../services/api'
import { clearGroupSelection } from '../store/groupSelectionSlice'

function PayerRadio({ person, isSelected, onSelect, disabled = false }) {
  return (
    <label className={`preview-payer-row${isSelected ? ' is-selected' : ''}${disabled ? ' is-disabled' : ''}`}>
      <input type="radio" name="first-payer" value={person.id} checked={isSelected} onChange={() => onSelect(person.id)} disabled={disabled} className="preview-payer-radio" aria-label={`Select ${person.name} as first payer`} />
      <Avatar src={person.profile_image} name={person.name} sizeClass="h-10 w-10" />
      <span>{person.name}</span>
    </label>
  )
}

function StatusBanner({ isExisting, participantCount }) {
  return (
    <section className="preview-status-banner" aria-live="polite">
      <h2>{isExisting ? `Exact match found · ${participantCount} of ${participantCount} members` : 'A new circle for this combination'}</h2>
      <p>{isExisting ? 'This member combination already exists. Foody will open it and keep its saved rotation.' : 'No group with these exact members exists. Choose the first payer to create it.'}</p>
    </section>
  )
}

function GroupDetailsCard({ participants }) {
  return (
    <section className="preview-card preview-details-card" aria-labelledby="group-details-heading">
      <h2 id="group-details-heading" className="preview-card-title">Selected participants</h2>
      <p className="preview-participant-label">{participants.length} participants · {participants.map((person) => person.name).join(', ')}</p>
      <p className="preview-card-description">The backend identifies this group by its complete participant UUID set. Selection order does not create a different group.</p>
    </section>
  )
}

function FirstPayerCard({ participants, eligibleFirstPayers, firstPayerId, onSelect }) {
  return (
    <section className="preview-card preview-payer-card" aria-labelledby="first-payer-heading">
      <h2 id="first-payer-heading" className="preview-card-title">Who treats first?</h2>
      <p className="preview-card-description">Choose one member only for this new group. Existing group rotations are never reset.</p>
      <div className="preview-payer-list">
        {eligibleFirstPayers.map((person) => (
          <PayerRadio key={person.id} person={person} isSelected={person.id === firstPayerId} onSelect={onSelect} />
        ))}
      </div>
      <p className="preview-payer-summary">First payer: {participants.find((person) => person.id === firstPayerId)?.name ?? 'Choose a member'}</p>
    </section>
  )
}

function ExistingRotationCard({ participants, firstPayerId }) {
  return (
    <section className="preview-card preview-existing-payer-card" aria-labelledby="saved-rotation-heading">
      <h2 id="saved-rotation-heading" className="preview-card-title">Saved rotation</h2>
      <p className="preview-card-description">This group already exists. Its saved rotation stays exactly where it is.</p>
      <div className="preview-rotation-list">
        {participants.map((person, index) => (
          <div key={person.id} className={`preview-rotation-row${person.id === firstPayerId ? ' is-current' : ''}`}>
            <span className="preview-rotation-number">{String(index + 1).padStart(2, '0')}</span>
            <Avatar src={person.profile_image} name={person.name} sizeClass="h-10 w-10" />
            <span className="min-w-0 truncate">{person.name}</span>
            {person.id === firstPayerId && <span className="preview-up-next">Current</span>}
          </div>
        ))}
      </div>
      <p className="preview-payer-summary">No new first-payer choice. No rotation reset.</p>
    </section>
  )
}

function SelectedMembersCard({ participants }) {
  return (
    <section className="preview-card preview-members-card" aria-labelledby="selected-members-heading">
      <h2 id="selected-members-heading" className="preview-card-title">Matched members ({participants.length})</h2>
      <div className="preview-members-list">
        {participants.map((person) => (
          <div key={person.id} className="preview-member-row">
            <Avatar src={person.profile_image} name={person.name} sizeClass="h-10 w-10" />
            <span><strong>{person.name}</strong><small>Foody member</small></span>
          </div>
        ))}
      </div>
    </section>
  )
}

export function GroupPreviewPage() {
  const dispatch = useDispatch()
  const navigate = useNavigate()
  const selectedFriendIds = useSelector((state) => state.groupSelection.selectedFriendIds)
  const selectedGroupName = useSelector((state) => state.groupSelection.selectedGroupName)
  const acceptedFriends = useSelector((state) => state.friendsDirectory.acceptedFriends)
  const authUser = useSelector((state) => state.auth.user)
  const [resolution, setResolution] = useState({ status: 'loading', data: null, error: '' })
  const [firstPayerId, setFirstPayerId] = useState(null)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [resolveAttempt, setResolveAttempt] = useState(0)
  const requestKey = useRef(null)
  const requestController = useRef(null)
  const isOpeningGroup = useRef(false)

  const selectedFriends = useMemo(() => acceptedFriends.filter((friend) => selectedFriendIds.includes(friend.id)), [acceptedFriends, selectedFriendIds])
  const participantIds = useMemo(() => [...new Set([authUser.id, ...selectedFriends.map((friend) => friend.id)])], [authUser.id, selectedFriends])
  const participantKey = participantIds.join('|')

  useEffect(() => {
    if (selectedFriends.length === 0) {
      if (isOpeningGroup.current) return undefined
      requestController.current?.abort()
      requestController.current = null
      requestKey.current = null
      navigate('/groups/create', { replace: true })
      return undefined
    }
    if (requestKey.current === participantKey) return undefined
    requestController.current?.abort()
    const controller = new AbortController()
    requestController.current = controller
    requestKey.current = participantKey
    setResolution({ status: 'loading', data: null, error: '' })
    setFirstPayerId(null)
    groupsApi.resolve(participantIds, undefined, { signal: controller.signal, groupName: selectedGroupName })
      .then((data) => {
        if (requestKey.current !== participantKey) return
        setResolution({ status: 'ready', data, error: '' })
        setFirstPayerId(data.resolution_status === 'FIRST_PAYER_REQUIRED' ? data.eligible_first_payers?.[0]?.id ?? null : data.first_payer?.id ?? null)
      })
      .catch((error) => {
        if (controller.signal.aborted || requestKey.current !== participantKey) return
        setResolution({ status: 'error', data: null, error: getApiError(error, 'This participant combination could not be resolved.').message })
      })
    return undefined
  }, [navigate, participantIds, participantKey, resolveAttempt, selectedFriends.length, selectedGroupName])

  const data = resolution.data
  const participants = data?.participants ?? [authUser, ...selectedFriends]
  const isExisting = data?.resolution_status === 'EXISTING'
  const groupName = data?.name || selectedGroupName || 'Foody group'
  const eligibleFirstPayers = data?.eligible_first_payers ?? participants
  const canSubmit = Boolean(data?.group_id || firstPayerId) && !isSubmitting

  function openResolvedGroup(groupId) {
    isOpeningGroup.current = true
    dispatch(clearGroupSelection())
    navigate(`/groups/${groupId}`)
  }

  async function handleResolve() {
    if (!canSubmit) return
    if (data.group_id && isExisting) {
      openResolvedGroup(data.group_id)
      return
    }
    setIsSubmitting(true)
    setResolution((current) => ({ ...current, error: '' }))
    try {
      const resolved = await groupsApi.resolve(participantIds, firstPayerId, { groupName })
      if (resolved.group_id) openResolvedGroup(resolved.group_id)
      else setResolution({ status: 'ready', data: resolved, error: 'Choose a first payer to continue.' })
    } catch (error) {
      setResolution((current) => ({ ...current, error: getApiError(error, 'Group creation could not be completed.').message }))
    } finally {
      setIsSubmitting(false)
    }
  }

  if (resolution.status === 'loading') {
    return <DashboardLayout pageTitle="Your circle / Group preview"><div className="group-dashboard-state" role="status">Checking this participant combination…</div></DashboardLayout>
  }

  if (resolution.status === 'error') {
    return <DashboardLayout pageTitle="Your circle / Group preview"><div className="group-dashboard-state" role="alert"><h1>Could not resolve this group</h1><p>{resolution.error}</p><button type="button" className="button-primary" onClick={() => { requestController.current?.abort(); requestKey.current = null; setResolution({ status: 'loading', data: null, error: '' }); setResolveAttempt((current) => current + 1) }}>Try again</button></div></DashboardLayout>
  }

  return (
    <DashboardLayout pageTitle="Your circle / Group preview">
      <div className="group-preview-page">
        <div className="group-step-indicator" aria-label="Group creation progress"><span>1&nbsp; Participants</span><span className="is-active">2&nbsp; Preview</span></div>
        <button type="button" onClick={() => navigate('/groups/create')} className="preview-change-participants">← Change participants</button>
        <section className="preview-page-heading" aria-labelledby="preview-page-title">
          <h1 id="preview-page-title">{isExisting ? 'Your circle is already here.' : 'Your circle, ready to go.'}</h1>
          <p>{isExisting ? 'The same people, with your place in the rotation saved.' : 'Review the selected members and choose who treats first.'}</p>
          <p className="preview-group-name" aria-label="Group name">{groupName}</p>
        </section>
        <StatusBanner isExisting={isExisting} participantCount={participants.length} />
        {resolution.error && <p className="mt-5 rounded-[12px] bg-[#fff1ef] px-4 py-3 text-xs text-red-800" role="alert">{resolution.error}</p>}
        <div className="preview-content-grid">
          <div className="preview-main-column">
            <GroupDetailsCard participants={participants} />
            {isExisting ? <ExistingRotationCard participants={participants} firstPayerId={data.first_payer?.id} /> : <FirstPayerCard participants={participants} eligibleFirstPayers={eligibleFirstPayers} firstPayerId={firstPayerId} onSelect={setFirstPayerId} />}
          </div>
          <div className="preview-side-column">
            <SelectedMembersCard participants={participants} />
            <aside className="preview-info-card"><h2>{isExisting ? 'Same members. Same group.' : 'A group is its people.'}</h2><p>The backend checks the complete UUID set. Different selection orders resolve to the same group, while different combinations stay separate.</p></aside>
            <button type="button" onClick={handleResolve} disabled={!canSubmit} className="preview-primary-button">{isExisting ? 'Open Group' : isSubmitting ? 'Creating…' : 'Create Group'}</button>
          </div>
        </div>
      </div>
    </DashboardLayout>
  )
}
