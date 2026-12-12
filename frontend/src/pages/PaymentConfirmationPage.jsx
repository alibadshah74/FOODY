import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowLeft } from 'lucide-react'
import { useDispatch, useSelector } from 'react-redux'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Avatar } from '../components/Avatar'
import { PaymentConfirmationSkeleton } from '../components/skeletons/PageSkeletons'
import { DashboardLayout } from '../layouts/DashboardLayout'
import { dashboardApi, getApiError, groupsApi } from '../services/api'
import { isFresh } from '../services/cache'
import { dashboardFailed, setDashboard } from '../store/dashboardSlice'
import { groupsInvalidated, setGroupDetails, setGroupRotation } from '../store/groupSlice'
import { setTransactions } from '../store/transactionsSlice'

function parsePaymentAmount(value) {
  const normalized = value.replace(/,/g, '').trim()
  if (!/^\d+(\.\d{1,2})?$/.test(normalized)) return null
  const amount = Number(normalized)
  return Number.isFinite(amount) && amount >= 0.01 && amount <= 10000 ? amount : null
}

function getIdempotencyKey(ref) {
  if (!ref.current) ref.current = globalThis.crypto?.randomUUID?.() || `foody-${Date.now()}-${Math.random().toString(36).slice(2)}`
  return ref.current
}

function PaymentStateMessage({ title, description, groupId, role = 'status' }) {
  return <section className="payment-confirmation-state" role={role}><h1>{title}</h1><p>{description}</p><Link to={groupId ? `/groups/${groupId}` : '/groups'} className="button-primary">{groupId ? 'Back to Group' : 'Back to Groups'}</Link></section>
}

function RotationPreview({ currentPayer, nextPayer }) {
  return <section className="payment-rotation-preview" aria-labelledby="payment-rotation-preview-heading"><h2 id="payment-rotation-preview-heading">What happens to the rotation?</h2><p>A successful confirmation advances the saved backend rotation by one person.</p><div className="payment-rotation-people"><div className="payment-rotation-person"><Avatar src={currentPayer.profile_image} name={currentPayer.display_name} sizeClass="h-9 w-9" /><div><strong>{currentPayer.display_name}</strong><span>Current payer</span></div></div><div className="payment-rotation-person"><Avatar src={nextPayer.profile_image} name={nextPayer.display_name} sizeClass="h-9 w-9" /><div><strong>{nextPayer.display_name}</strong><span>Next payer</span></div></div></div></section>
}

function RecordOnlyCard() {
  return <aside className="payment-record-only-card"><h2>Record only</h2><p>Foody does not charge or transfer money. Confirm only after paying outside Foody.</p></aside>
}

export function PaymentConfirmationPage() {
  const { groupId } = useParams()
  const navigate = useNavigate()
  const dispatch = useDispatch()
  const authUser = useSelector((state) => state.auth.user)
  const cachedDetails = useSelector((state) => state.groups.details[groupId])
  const [state, setState] = useState(() => cachedDetails && isFresh(cachedDetails.loadedAt) ? { status: 'ready', details: cachedDetails.data, rotation: cachedDetails.data?.rotation ?? null, error: '' } : { status: 'loading', details: null, rotation: null, error: '' })
  const [amount, setAmount] = useState('')
  const [notes, setNotes] = useState('')
  const [amountError, setAmountError] = useState('')
  const [submitError, setSubmitError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const requestId = useRef(0)
  const idempotencyKeyRef = useRef(null)

  const loadGroup = useCallback(async () => {
    const currentRequest = ++requestId.current
    if (cachedDetails && isFresh(cachedDetails.loadedAt)) {
      setState({ status: 'ready', details: cachedDetails.data, rotation: cachedDetails.data?.rotation ?? null, error: '' })
      return
    }
    setState({ status: 'loading', details: null, rotation: null, error: '' })
    try {
      const details = await groupsApi.details(groupId)
      if (currentRequest !== requestId.current) return
      dispatch(setGroupDetails({ groupId, data: details }))
      dispatch(setGroupRotation({ groupId, data: details.rotation }))
      setState({ status: 'ready', details, rotation: details.rotation, error: '' })
    } catch (error) {
      if (currentRequest !== requestId.current) return
      setState({ status: 'error', details: null, rotation: null, error: getApiError(error, 'Payment details could not be loaded.').message })
    }
  }, [cachedDetails, dispatch, groupId])

  useEffect(() => {
    loadGroup()
    return () => { requestId.current += 1 }
  }, [groupId, loadGroup])

  const details = state.details
  const rotationData = state.rotation?.rotation?.data ?? details?.rotation?.data
  const currentPayer = rotationData?.operational_current_payer ?? rotationData?.historical_current_payer
  const nextPayer = rotationData?.next_payer
  const canConfirm = Boolean(details?.operational && details?.available_actions?.confirm_payment?.enabled && currentPayer && String(currentPayer.user_id) === String(authUser?.id))
  const memberCount = details?.members?.length ?? 0
  const groupName = details?.name || 'Foody group'

  function handleSubmit(event) {
    event.preventDefault()
    if (isSubmitting || !details || !rotationData || !canConfirm) return
    const parsedAmount = parsePaymentAmount(amount)
    if (parsedAmount == null) {
      setAmountError('Enter an amount from 0.01 to 10,000.00.')
      return
    }
    setAmountError('')
    setSubmitError('')
    setIsSubmitting(true)
    const submitRequest = requestId.current
    groupsApi.confirmPayment(groupId, { amount: parsedAmount.toFixed(2), notes: notes.trim() || null, idempotency_key: getIdempotencyKey(idempotencyKeyRef), expected_rotation_version: rotationData.version })
      .then(async () => {
        if (submitRequest !== requestId.current) return
        const [dashboardResult, detailsResult, historyResult] = await Promise.allSettled([dashboardApi.get(), groupsApi.details(groupId), groupsApi.history(groupId, { page_size: 20 })])
        if (submitRequest !== requestId.current) return
        if (dashboardResult.status === 'fulfilled') dispatch(setDashboard(dashboardResult.value))
        else dispatch(dashboardFailed(getApiError(dashboardResult.reason).message))
        if (detailsResult.status === 'fulfilled') {
          dispatch(setGroupDetails({ groupId, data: detailsResult.value }))
          dispatch(setGroupRotation({ groupId, data: detailsResult.value.rotation }))
        }
        if (historyResult.status === 'fulfilled') dispatch(setTransactions({ groupId, page: historyResult.value }))
        dispatch(groupsInvalidated())
        navigate(`/groups/${groupId}?payment=confirmed`, { replace: true })
      })
      .catch((error) => {
        const apiError = getApiError(error, 'This payment could not be recorded.')
        const reason = error?.response?.data?.error?.details?.reason
        setSubmitError(reason === 'stale_version' ? 'The rotation changed before this payment was recorded. Refresh the group and try again.' : apiError.message)
        if (reason === 'stale_version') loadGroup()
      })
      .finally(() => setIsSubmitting(false))
  }

  if (state.status === 'loading') return <DashboardLayout pageTitle="Payments" activeNav="Payments"><PaymentConfirmationSkeleton /></DashboardLayout>
  if (state.status === 'error') return <DashboardLayout pageTitle="Payments" activeNav="Payments"><PaymentStateMessage title="Payment details unavailable" description={state.error} groupId={groupId} role="alert" /></DashboardLayout>
  if (!details) return <DashboardLayout pageTitle="Payments" activeNav="Payments"><PaymentStateMessage title="Payment details not found" description="This group is no longer available or the link may be incorrect." role="alert" /></DashboardLayout>
  if (memberCount < 2 || !currentPayer || !nextPayer) return <DashboardLayout pageTitle={groupName} activeNav="Payments"><PaymentStateMessage title="This payment cannot be confirmed" description="A payment rotation needs at least two active members." groupId={groupId} role="alert" /></DashboardLayout>
  if (!canConfirm) return <DashboardLayout pageTitle={groupName} activeNav="Payments"><PaymentStateMessage title="You can't confirm this payment" description="Only the current payer can record a payment for this group, and the backend must make the action available." groupId={groupId} role="alert" /></DashboardLayout>

  return <DashboardLayout pageTitle={`${groupName} / Confirm payment`} activeNav="Payments"><div className="payment-confirmation-page"><Link to={`/groups/${groupId}`} className="payment-confirmation-back"><ArrowLeft size={14} strokeWidth={1.8} aria-hidden="true" />Back to {groupName}</Link><section className="payment-confirmation-heading" aria-labelledby="payment-confirmation-title"><h1 id="payment-confirmation-title">Confirm payment</h1><p>Record a payment you've already made for {groupName}.</p></section><div className="payment-confirmation-layout"><form className="payment-details-card" onSubmit={handleSubmit} noValidate><h2>Payment details</h2><label className="payment-amount-card" htmlFor="payment-amount"><span>Amount</span><div className="payment-amount-input"><span aria-hidden="true">INR</span><input id="payment-amount" name="amount" type="text" inputMode="decimal" value={amount} onChange={(event) => { setAmount(event.target.value.replace(/[^\d.,]/g, '')); setAmountError(''); setSubmitError('') }} aria-describedby={amountError ? 'payment-amount-error' : undefined} aria-invalid={Boolean(amountError)} placeholder="0.00" /></div></label>{amountError && <p id="payment-amount-error" className="payment-form-error" role="alert">{amountError}</p>}<div className="payment-detail-row"><span>Payer</span><div className="payment-payer-value"><Avatar src={currentPayer.profile_image} name={currentPayer.display_name} sizeClass="h-9 w-9" /><strong>{currentPayer.display_name}</strong></div></div><label className="payment-detail-row payment-notes-field" htmlFor="payment-notes"><span>Notes (optional)</span><textarea id="payment-notes" value={notes} onChange={(event) => setNotes(event.target.value)} maxLength={500} rows={3} placeholder="Add a note about this payment" /></label><p className="payment-form-help">The server records the confirmation time and advances the saved rotation only after validation.</p><div className="payment-details-actions"><button type="submit" className="payment-confirm-button" disabled={isSubmitting}>{isSubmitting ? 'Recording...' : 'Confirm Payment'}</button><button type="button" className="payment-cancel-button" onClick={() => navigate(`/groups/${groupId}`)} disabled={isSubmitting}>Cancel</button></div>{submitError && <p className="payment-form-error" role="alert">{submitError}</p>}</form><div className="payment-confirmation-side"><RotationPreview currentPayer={currentPayer} nextPayer={nextPayer} /><RecordOnlyCard /></div></div></div></DashboardLayout>
}
