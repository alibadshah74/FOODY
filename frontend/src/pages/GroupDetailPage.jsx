import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ArrowRight } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { useDispatch, useSelector } from 'react-redux'
import { Avatar } from '../components/Avatar'
import { DashboardLayout } from '../layouts/DashboardLayout'
import { getApiError, groupsApi } from '../services/api'
import { formatApiDate, formatCurrency } from '../services/domainMappers'
import { groupDetailsFailed, groupDetailsLoading, setGroupDetails } from '../store/groupSlice'

function GroupDetailsSkeleton() {
  return (
    <div className="group-dashboard-page group-details-skeleton" role="status" aria-busy="true" aria-label="Loading group details">
      <div className="group-skeleton-heading"><span className="group-skeleton-line group-skeleton-title" /><span className="group-skeleton-line group-skeleton-meta" /></div>
      <div className="group-skeleton-banner"><span className="group-skeleton-circle" /><span className="group-skeleton-line group-skeleton-banner-line" /><span className="group-skeleton-button" /></div>
      <div className="group-dashboard-content-grid">
        <div className="group-dashboard-main-column"><section className="group-dashboard-card"><span className="group-skeleton-line group-skeleton-card-title" /><span className="group-skeleton-block" /></section><section className="group-dashboard-card"><span className="group-skeleton-line group-skeleton-card-title" /><span className="group-skeleton-block group-skeleton-short" /></section></div>
        <div className="group-dashboard-side-column"><section className="group-dashboard-card"><span className="group-skeleton-line group-skeleton-card-title" /><span className="group-skeleton-block group-skeleton-members" /></section><aside className="group-dashboard-info-card"><span className="group-skeleton-line group-skeleton-card-title" /><span className="group-skeleton-block group-skeleton-info" /></aside></div>
      </div>
    </div>
  )
}

function RotationDiagram({ members, currentPayerId, nextPayerId }) {
  if (members.length === 0) return <p className="group-empty-payments">No initialized rotation is available.</p>

  const currentIndex = members.findIndex((member) => String(member.user_id) === String(currentPayerId))
  const visualMembers = currentIndex > 0 ? [...members.slice(currentIndex), ...members.slice(0, currentIndex)] : members
  const radiusX = 39
  const radiusY = 38

  return (
    <div className="group-rotation-layout">
      <div className="group-rotation-diagram" aria-label="Circular payment rotation">
        <svg viewBox="0 0 222 208" role="img" aria-label="Clockwise payment cycle">
          <defs>
            <marker id="rotation-arrow" markerWidth="7" markerHeight="7" refX="5" refY="3.5" orient="auto">
              <path d="M0,0 L7,3.5 L0,7 z" fill="currentColor" />
            </marker>
          </defs>
          <ellipse cx="111" cy="104" rx="75" ry="72" fill="none" stroke="#dfc7aa" strokeWidth="1.5" strokeDasharray="3 5" />
          <path d="M111 32 A75 72 0 0 1 184 110" fill="none" stroke="#c8945a" strokeWidth="1.5" markerEnd="url(#rotation-arrow)" />
          <path d="M111 176 A75 72 0 0 1 38 98" fill="none" stroke="#c8945a" strokeWidth="1.5" markerEnd="url(#rotation-arrow)" />
        </svg>
        <div className="group-rotation-center"><span>Payment</span><span>Cycle</span></div>
        {visualMembers.map((member, index) => {
          const angle = (-Math.PI / 2) + (index * ((Math.PI * 2) / visualMembers.length))
          const left = 50 + (Math.cos(angle) * radiusX)
          const top = 50 + (Math.sin(angle) * radiusY)
          const isCurrent = String(member.user_id) === String(currentPayerId)
          return <div key={member.membership_id} className={`group-rotation-node${isCurrent ? ' is-current' : ''}`} style={{ left: `${left}%`, top: `${top}%` }}><Avatar src={member.profile_image} name={member.display_name} sizeClass="h-10 w-10" textClass="text-[10px]" /></div>
        })}
      </div>
      <ol className="group-rotation-list" aria-label="Ordered payment rotation">
        {members.map((member) => {
          const isCurrent = String(member.user_id) === String(currentPayerId)
          const isNext = String(member.user_id) === String(nextPayerId)
          return <li key={member.membership_id} className={isCurrent ? 'is-current' : undefined}><span className="group-rotation-number">{String(member.position + 1).padStart(2, '0')}</span><Avatar src={member.profile_image} name={member.display_name} sizeClass="h-8 w-8" textClass="text-[10px]" /><span className="group-rotation-name">{member.display_name}</span>{isCurrent && <span className="group-rotation-badge is-current">Current</span>}{!isCurrent && isNext && <span className="group-rotation-badge">Next</span>}</li>
        })}
      </ol>
    </div>
  )
}

export function GroupDetailPage() {
  const { groupId } = useParams()
  const dispatch = useDispatch()
  const authUser = useSelector((state) => state.auth.user)
  const cachedDetails = useSelector((state) => state.groups.details[groupId])
  const cachedDetailsRef = useRef(cachedDetails)
  const initialDetails = cachedDetails?.status === 'ready' ? cachedDetails.data : null
  const [state, setState] = useState({ status: initialDetails ? 'ready' : 'loading', details: initialDetails, error: '' })
  const requestId = useRef(0)
  const requestController = useRef(null)
  const inFlightRequest = useRef(null)

  useEffect(() => {
    cachedDetailsRef.current = cachedDetails
  }, [cachedDetails])

  const loadGroup = useCallback(() => {
    const currentRequest = ++requestId.current
    const cachedEntry = cachedDetailsRef.current
    const cached = cachedEntry?.status === 'ready' ? cachedEntry.data : null
    if (cached && Date.now() - (cachedEntry.loadedAt ?? 0) < 30_000) {
      setState({ status: 'ready', details: cached, error: '' })
      return Promise.resolve(cached)
    }
    let request = inFlightRequest.current
    if (!request || request.groupId !== groupId) {
      requestController.current?.abort()
      requestController.current = new AbortController()
      request = {
        groupId,
        promise: groupsApi.details(groupId, { signal: requestController.current.signal }),
      }
      inFlightRequest.current = request
      request.promise.finally(() => {
        if (inFlightRequest.current === request) inFlightRequest.current = null
      }).catch(() => {})
    }
    setState((current) => ({ status: current.details ? 'ready' : 'loading', details: current.details, error: '' }))
    dispatch(groupDetailsLoading(groupId))
    return request.promise.then((details) => {
      if (currentRequest !== requestId.current) return details
      dispatch(setGroupDetails({ groupId, data: details }))
      setState({ status: 'ready', details, error: '' })
      return details
    }).catch((error) => {
      if (requestController.current?.signal.aborted || currentRequest !== requestId.current) return null
      const message = getApiError(error, 'This group could not be loaded.').message
      dispatch(groupDetailsFailed({ groupId, error: message }))
      setState((current) => current.details ? { ...current, status: 'ready', error: message } : { status: 'error', details: null, error: message })
      return null
    })
  }, [dispatch, groupId])

  useEffect(() => {
    loadGroup()
    return () => {
      requestId.current += 1
    }
  }, [groupId, loadGroup])

  const details = state.details
  const rotationState = details?.rotation
  const rotationData = rotationState?.data
  const members = details?.members ?? []
  const orderedMembers = useMemo(() => [...(rotationData?.members ?? [])].sort((a, b) => a.position - b.position), [rotationData])
  const currentPayer = rotationData?.operational_current_payer ?? rotationData?.historical_current_payer
  const nextPayer = rotationData?.next_payer
  const groupName = details?.name || 'Foody group'
  const canConfirm = Boolean(details?.available_actions?.confirm_payment?.enabled && details?.operational)
  const activeMemberCount = details?.active_participant_count ?? members.filter((member) => member.membership_status === 'active').length
  const isCurrentUser = String(currentPayer?.user_id) === String(authUser?.id)

  if (state.status === 'loading' && !details) return <DashboardLayout pageTitle="Groups" activeNav="Groups"><GroupDetailsSkeleton /></DashboardLayout>
  if (state.status === 'error' || !details) return <DashboardLayout pageTitle="Groups" activeNav="Groups"><section className="group-dashboard-state" role="alert"><h1>Group unavailable</h1><p>{state.error || 'This group could not be loaded.'}</p><button type="button" className="button-primary" onClick={loadGroup}>Try again</button></section></DashboardLayout>

  return (
    <DashboardLayout pageTitle={`Groups / ${groupName}`} activeNav="Groups">
      <div className="group-dashboard-page">
        {!details.operational && <p className="group-payment-success" role="status">This group is {details.lifecycle_status} and remains available for historical viewing.</p>}
        {state.error && <p className="payment-form-error" role="alert">{state.error}</p>}
        <section className="group-dashboard-heading" aria-labelledby="group-dashboard-title">
          <h1 id="group-dashboard-title">{groupName}</h1>
          <p>{activeMemberCount} active members · {details.statistics.confirmed_payment_count} payments recorded</p>
        </section>

        <section className="group-payer-banner" aria-labelledby="current-payer-heading">
          <div className="group-current-payer"><p className="group-dashboard-eyebrow">Current payer</p><div className="group-current-payer-row"><Avatar src={currentPayer?.profile_image} name={currentPayer?.display_name ?? 'Not initialized'} sizeClass="h-12 w-12" /><div><h2 id="current-payer-heading">{currentPayer?.display_name ?? 'Rotation not initialized'}{isCurrentUser && ' (you)'}</h2><p>{isCurrentUser ? 'It’s your turn to treat.' : currentPayer ? 'Current turn in the saved rotation.' : details.lifecycle_status}</p></div></div></div>
          {nextPayer && <div className="group-next-payer"><p className="group-dashboard-eyebrow">Next payer</p><div className="group-next-payer-row"><Avatar src={nextPayer.profile_image} name={nextPayer.display_name} sizeClass="h-9 w-9" /><p>{nextPayer.display_name}{String(nextPayer.user_id) === String(authUser?.id) && ' (you)'}</p></div></div>}
          {canConfirm ? <Link to={`/groups/${groupId}/confirm-payment`} className="group-confirm-button">Confirm Payment</Link> : <p className="group-payer-permission">Payment confirmation is unavailable for this session.</p>}
        </section>

        <div className="group-dashboard-content-grid">
          <div className="group-dashboard-main-column">
            <section className="group-dashboard-card group-rotation-card" aria-labelledby="payment-rotation-heading">
              <h2 id="payment-rotation-heading" className="group-dashboard-card-title">Payment rotation</h2>
              <p className="group-dashboard-card-description">The saved rotation comes from the backend and is never calculated or advanced in the browser.</p>
              <RotationDiagram members={orderedMembers} currentPayerId={currentPayer?.user_id} nextPayerId={nextPayer?.user_id} />
            </section>
            <section className="group-dashboard-card group-recent-payments-card" aria-labelledby="recent-payments-heading">
              <div className="group-dashboard-card-heading-row"><h2 id="recent-payments-heading" className="group-dashboard-card-title">Recent payments</h2><Link to={`/payments?groupId=${groupId}`} className="group-history-link">View history <ArrowRight size={13} strokeWidth={2} aria-hidden="true" /></Link></div>
              {details.recent_transactions.length > 0 ? <ul className="group-payments-list">{details.recent_transactions.slice(0, 3).map((payment) => <li key={payment.id}><div className="group-payment-person"><Avatar src={payment.payer.profile_image} name={payment.payer.display_name} sizeClass="h-9 w-9" /><div><p>{payment.payer.display_name}{String(payment.payer.user_id) === String(authUser?.id) && ' (you)'}</p><span>{formatApiDate(payment.created_at)}</span></div></div><strong>{formatCurrency(payment.amount, payment.currency)}</strong></li>)}</ul> : <p className="group-empty-payments">No payments recorded for this group yet.</p>}
            </section>
          </div>
          <div className="group-dashboard-side-column">
            <section className="group-dashboard-card group-members-card" aria-labelledby="group-members-heading"><h2 id="group-members-heading" className="group-dashboard-card-title">Members ({activeMemberCount})</h2><ul className="group-members-list">{members.map((member) => <li key={member.user_id}><Avatar src={member.profile_image} name={member.display_name} sizeClass="h-10 w-10" /><div><p>{member.display_name}{String(member.user_id) === String(authUser?.id) && ' (you)'}</p><span>{member.email || member.membership_status}</span></div></li>)}</ul></section>
            <aside className="group-dashboard-info-card"><h2>Shared with your circle.</h2><p>All active members can view the group and its payment history. Only the current payer can confirm a payment.</p></aside>
          </div>
        </div>
      </div>
    </DashboardLayout>
  )
}
