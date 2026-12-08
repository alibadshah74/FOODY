import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowLeft } from 'lucide-react'
import { useDispatch, useSelector, useStore } from 'react-redux'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Avatar } from '../components/Avatar'
import { currentUser, friendsList } from '../data/dashboardData'
import { DashboardLayout } from '../layouts/DashboardLayout'
import { confirmPayment } from '../store/groupSlice'

const peopleById = new Map([
  [currentUser.id, currentUser],
  ...friendsList.map((friend) => [friend.id, friend]),
])

function getDisplayName(person) {
  return person?.id === currentUser.id ? `${person.name} (you)` : person?.name ?? 'Unknown member'
}

function getTodayLabel() {
  return new Intl.DateTimeFormat('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  }).format(new Date())
}

function parsePaymentAmount(value) {
  const normalized = value.replace(/,/g, '').trim()
  if (!/^\d+(\.\d{1,2})?$/.test(normalized)) return null

  const amount = Number(normalized)
  return Number.isFinite(amount) && amount > 0 ? amount : null
}

function PaymentStateMessage({ title, description, groupId, role = 'status' }) {
  return (
    <section className="payment-confirmation-state" role={role}>
      <h1>{title}</h1>
      <p>{description}</p>
      <Link to={groupId ? `/groups/${groupId}` : '/groups'} className="button-primary">
        {groupId ? 'Back to Group' : 'Back to Groups'}
      </Link>
    </section>
  )
}

function RotationPreview({ currentPayer, nextPayer }) {
  return (
    <section className="payment-rotation-preview" aria-labelledby="payment-rotation-preview-heading">
      <h2 id="payment-rotation-preview-heading">What happens to the rotation?</h2>
      <p>A successful confirmation moves the rotation forward by one person.</p>

      <div className="payment-rotation-people">
        <div className="payment-rotation-person">
          <Avatar src={currentPayer.avatar} name={currentPayer.name} sizeClass="h-9 w-9" />
          <div>
            <strong>{currentPayer.name}</strong>
            <span>Current payer</span>
          </div>
        </div>
        <div className="payment-rotation-person">
          <Avatar src={nextPayer.avatar} name={nextPayer.name} sizeClass="h-9 w-9" />
          <div>
            <strong>{nextPayer.name}</strong>
            <span>Next payer</span>
          </div>
        </div>
      </div>
    </section>
  )
}

function RecordOnlyCard() {
  return (
    <aside className="payment-record-only-card">
      <h2>Record only</h2>
      <p>Foody does not charge or transfer money. Confirm only after paying outside Foody.</p>
    </aside>
  )
}

export function PaymentConfirmationPage() {
  const { groupId } = useParams()
  const navigate = useNavigate()
  const dispatch = useDispatch()
  const store = useStore()
  const groups = useSelector((state) => state.groups.groups)
  const [loadState, setLoadState] = useState('loading')
  const [amount, setAmount] = useState('')
  const [amountError, setAmountError] = useState('')
  const [submitError, setSubmitError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const submitLockRef = useRef(false)

  useEffect(() => {
    setLoadState('loading')
    setAmountError('')
    setSubmitError('')
    submitLockRef.current = false
    const timeoutId = window.setTimeout(() => setLoadState('ready'), 120)
    return () => window.clearTimeout(timeoutId)
  }, [groupId])

  const group = groups.find((item) => item.id === groupId || item.slug === groupId)
  const members = useMemo(
    () => (group?.memberIds ?? []).map((id) => peopleById.get(id)).filter(Boolean),
    [group],
  )
  const rotationMembers = useMemo(
    () => (group?.rotationIds ?? []).map((id) => peopleById.get(id)).filter(Boolean),
    [group],
  )
  const currentPayerId = group?.firstPayerId ?? rotationMembers[0]?.id
  const currentPayer = rotationMembers.find((person) => person.id === currentPayerId)
  const currentIndex = rotationMembers.findIndex((person) => person.id === currentPayerId)
  const nextPayer = rotationMembers[(currentIndex + 1) % rotationMembers.length]
  const canConfirm = currentPayer?.id === currentUser.id
  const paymentDate = group?.paymentDate ?? getTodayLabel()

  useEffect(() => {
    setAmount(
      group?.paymentAmount == null
        ? ''
        : Number(group.paymentAmount).toLocaleString('en-IN', { maximumFractionDigits: 2 }),
    )
  }, [group])

  function handleAmountChange(event) {
    setAmount(event.target.value.replace(/[^\d.,]/g, ''))
    setAmountError('')
    setSubmitError('')
  }

  function handleCancel() {
    if (!isSubmitting) navigate(group ? `/groups/${group.id}` : '/groups')
  }

  function handleSubmit(event) {
    event.preventDefault()
    if (submitLockRef.current || isSubmitting || !group || !currentPayer || !nextPayer || !canConfirm) return

    const numericAmount = parsePaymentAmount(amount)
    if (numericAmount == null) {
      setAmountError('Enter a valid payment amount greater than ₹0.')
      return
    }

    submitLockRef.current = true
    setIsSubmitting(true)
    setSubmitError('')

    const previousHistoryLength = group.paymentHistory?.length ?? 0
    dispatch(
      confirmPayment({
        groupId: group.id,
        expectedPayerId: currentPayer.id,
        nextPayer,
        paymentAmount: numericAmount,
        paymentDate,
        paymentId: `${group.id}-payment-${previousHistoryLength + 1}`,
      }),
    )

    const updatedGroup = store.getState().groups.groups.find((item) => item.id === group.id)
    const wasRecorded = (updatedGroup?.paymentHistory?.length ?? 0) === previousHistoryLength + 1
    if (!wasRecorded) {
      submitLockRef.current = false
      setIsSubmitting(false)
      setSubmitError('This payment could not be recorded. Refresh and try again.')
      return
    }

    navigate(`/groups/${group.id}?payment=confirmed`, { replace: true })
  }

  const pageTitle = group?.name ? `${group.name} / Confirm payment` : 'Confirm payment'

  if (loadState === 'loading') {
    return (
      <DashboardLayout pageTitle={pageTitle} activeNav="Payments">
        <div className="payment-confirmation-state" role="status" aria-live="polite" aria-busy="true">
          Loading payment details…
        </div>
      </DashboardLayout>
    )
  }

  if (!group) {
    return (
      <DashboardLayout pageTitle="Payments" activeNav="Payments">
        <PaymentStateMessage
          title="Payment details not found"
          description="This group is no longer available or the link may be incorrect."
          role="alert"
        />
      </DashboardLayout>
    )
  }

  if (!group.memberIds?.includes(currentUser.id)) {
    return (
      <DashboardLayout pageTitle={pageTitle} activeNav="Payments">
        <PaymentStateMessage
          title="You can’t confirm this payment"
          description="Only members of a group can view or record its payments."
          groupId={group.id}
          role="alert"
        />
      </DashboardLayout>
    )
  }

  if (members.length < 2 || rotationMembers.length < 2 || !currentPayer || !nextPayer) {
    return (
      <DashboardLayout pageTitle={pageTitle} activeNav="Payments">
        <PaymentStateMessage
          title="This payment cannot be confirmed"
          description="A payment rotation needs at least two active members."
          groupId={group.id}
          role="alert"
        />
      </DashboardLayout>
    )
  }

  if (!canConfirm) {
    return (
      <DashboardLayout pageTitle={pageTitle} activeNav="Payments">
        <div className="payment-confirmation-page">
          <Link to={`/groups/${group.id}`} className="payment-confirmation-back">
            <ArrowLeft size={14} strokeWidth={1.8} aria-hidden="true" />
            Back to {group.name}
          </Link>
          <PaymentStateMessage
            title="You can’t confirm this payment"
            description={`${getDisplayName(currentPayer)} is the current payer. Only the current payer can record this payment.`}
            groupId={group.id}
            role="alert"
          />
        </div>
      </DashboardLayout>
    )
  }

  return (
    <DashboardLayout pageTitle={pageTitle} activeNav="Payments">
      <div className="payment-confirmation-page">
        <Link to={`/groups/${group.id}`} className="payment-confirmation-back">
          <ArrowLeft size={14} strokeWidth={1.8} aria-hidden="true" />
          Back to {group.name}
        </Link>

        <section className="payment-confirmation-heading" aria-labelledby="payment-confirmation-title">
          <h1 id="payment-confirmation-title">Confirm payment</h1>
          <p>Record a payment you&apos;ve already made for {group.name}.</p>
        </section>

        <div className="payment-confirmation-layout">
          <form className="payment-details-card" onSubmit={handleSubmit} noValidate>
            <h2>Payment details</h2>

            <label className="payment-amount-card" htmlFor="payment-amount">
              <span>Amount</span>
              <div className="payment-amount-input">
                <span aria-hidden="true">₹</span>
                <input
                  id="payment-amount"
                  name="amount"
                  type="text"
                  inputMode="decimal"
                  value={amount}
                  onChange={handleAmountChange}
                  aria-describedby={amountError ? 'payment-amount-error' : undefined}
                  aria-invalid={Boolean(amountError)}
                  placeholder="0"
                />
              </div>
            </label>
            {amountError && <p id="payment-amount-error" className="payment-form-error" role="alert">{amountError}</p>}

            <div className="payment-detail-row">
              <span>Payer</span>
              <div className="payment-payer-value">
                <Avatar src={currentPayer.avatar} name={currentPayer.name} sizeClass="h-9 w-9" />
                <strong>{getDisplayName(currentPayer)}</strong>
              </div>
            </div>
            <div className="payment-detail-row">
              <span>Date</span>
              <strong>{paymentDate}</strong>
            </div>

            <div className="payment-details-actions">
              <button type="submit" className="payment-confirm-button" disabled={isSubmitting}>
                {isSubmitting ? 'Recording…' : 'Confirm Payment'}
              </button>
              <button type="button" className="payment-cancel-button" onClick={handleCancel} disabled={isSubmitting}>
                Cancel
              </button>
            </div>
            {submitError && <p className="payment-form-error" role="alert">{submitError}</p>}
          </form>

          <div className="payment-confirmation-side">
            <RotationPreview currentPayer={currentPayer} nextPayer={nextPayer} />
            <RecordOnlyCard />
          </div>
        </div>
      </div>
    </DashboardLayout>
  )
}
