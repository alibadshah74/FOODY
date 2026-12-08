import { useEffect, useMemo, useState } from 'react'
import { ArrowRight, RotateCcw } from 'lucide-react'
import { useSelector } from 'react-redux'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Avatar } from '../components/Avatar'
import { currentUser, friendsList } from '../data/dashboardData'
import { DashboardLayout } from '../layouts/DashboardLayout'

const peopleById = new Map([
  [currentUser.id, currentUser],
  ...friendsList.map((friend) => [friend.id, friend]),
])

function getDisplayName(person) {
  return person?.id === currentUser.id ? `${person.name} (you)` : person?.name ?? 'Unknown member'
}

function GroupStateMessage({ title, description, actionLabel = 'Back to Groups', actionTo = '/groups', role = 'status' }) {
  return (
    <section className="group-dashboard-state" role={role}>
      <h1>{title}</h1>
      <p>{description}</p>
      <Link to={actionTo} className="button-primary">
        {actionLabel}
      </Link>
    </section>
  )
}

function RotationDiagram({ groupId, members, currentPayerId }) {
  const centerX = 140
  const centerY = 110
  const radiusX = 74
  const radiusY = 67
  const markerId = `rotation-arrow-${groupId.replace(/[^a-z0-9-]/gi, '-')}`
  const positions = members.map((person, index) => {
    const angle = -Math.PI / 2 + (index * 2 * Math.PI) / members.length
    return {
      person,
      x: centerX + radiusX * Math.cos(angle),
      y: centerY + radiusY * Math.sin(angle),
    }
  })

  return (
    <div
      className="group-rotation-diagram"
      role="img"
      aria-label={`Payment rotation for ${members.map((person) => person.name).join(', ')}`}
    >
      <svg viewBox="0 0 280 220" aria-hidden="true">
        <defs>
          <marker id={markerId} markerWidth="7" markerHeight="7" refX="5" refY="3.5" orient="auto">
            <path d="M0,0 L7,3.5 L0,7" fill="none" stroke="#bd7335" strokeWidth="1.2" />
          </marker>
        </defs>
        <ellipse
          cx={centerX}
          cy={centerY}
          rx={radiusX}
          ry={radiusY}
          fill="none"
          stroke="#dfb681"
          strokeWidth="1.5"
        />
        {positions.map((position, index) => {
          const nextPosition = positions[(index + 1) % positions.length]
          return (
            <path
              key={`${position.person.id}-${nextPosition.person.id}`}
              d={`M ${position.x} ${position.y} A ${radiusX} ${radiusY} 0 0 1 ${nextPosition.x} ${nextPosition.y}`}
              fill="none"
              stroke="#bd7335"
              strokeOpacity="0.8"
              strokeWidth="1.5"
              markerEnd={`url(#${markerId})`}
            />
          )
        })}
      </svg>

      <div className="group-rotation-center" aria-hidden="true">
        <span>Payment</span>
        <span>cycle</span>
      </div>

      {positions.map((position) => (
        <div
          key={position.person.id}
          className={`group-rotation-node${position.person.id === currentPayerId ? ' is-current' : ''}`}
          style={{ left: `${(position.x / 280) * 100}%`, top: `${(position.y / 220) * 100}%` }}
        >
          <Avatar src={position.person.avatar} name={position.person.name} sizeClass="h-10 w-10" />
        </div>
      ))}
    </div>
  )
}

function RotationList({ members, currentPayerId }) {
  const currentIndex = members.findIndex((person) => person.id === currentPayerId)
  const nextPerson = members[(currentIndex + 1) % members.length]
  const lastPerson = members[members.length - 1]
  const firstPerson = members[0]

  return (
    <div className="group-rotation-list" aria-label="Payment rotation order">
      <ol>
        {members.map((person, index) => {
          const isCurrent = person.id === currentPayerId
          const isNext = person.id === nextPerson.id && !isCurrent

          return (
            <li key={person.id} className={isCurrent ? 'is-current' : ''}>
              <span className="group-rotation-number">{String(index + 1).padStart(2, '0')}</span>
              <span className="group-rotation-name">{person.name}</span>
              {isCurrent && <span className="group-rotation-badge is-current">Current</span>}
              {isNext && <span className="group-rotation-badge">Next</span>}
            </li>
          )
        })}
      </ol>
      <p className="group-cycle-message">
        <RotateCcw size={14} strokeWidth={1.8} aria-hidden="true" />
        After {lastPerson.name}, the rotation returns to {firstPerson.name.split(' ')[0]}.
      </p>
    </div>
  )
}

function PayerBanner({ currentPayer, nextPayer, canConfirm, onConfirm }) {
  return (
    <section className="group-payer-banner" aria-labelledby="current-payer-heading">
      <div className="group-current-payer">
        <p className="group-dashboard-eyebrow">Current payer</p>
        <div className="group-current-payer-row">
          <Avatar src={currentPayer.avatar} name={currentPayer.name} sizeClass="h-12 w-12" />
          <div>
            <h2 id="current-payer-heading">{getDisplayName(currentPayer)}</h2>
            <p>It&apos;s your turn to treat.</p>
          </div>
        </div>
      </div>

      <div className="group-next-payer">
        <p className="group-dashboard-eyebrow">Next payer</p>
        <div className="group-next-payer-row">
          <Avatar src={nextPayer.avatar} name={nextPayer.name} sizeClass="h-9 w-9" />
          <p>{nextPayer.name}</p>
        </div>
      </div>

      {canConfirm ? (
        <button type="button" onClick={onConfirm} className="group-confirm-button">
          Confirm Payment
        </button>
      ) : (
        <p className="group-payer-permission">Only the current payer can confirm a payment.</p>
      )}
    </section>
  )
}

function PaymentRotationCard({ group, rotationMembers, currentPayerId }) {
  return (
    <section className="group-dashboard-card group-rotation-card" aria-labelledby="payment-rotation-heading">
      <h2 id="payment-rotation-heading" className="group-dashboard-card-title">Payment rotation</h2>
      <p className="group-dashboard-card-description">
        The next member takes over when a payment is confirmed.
      </p>

      <div className="group-rotation-layout">
        <RotationDiagram
          groupId={group.id}
          members={rotationMembers}
          currentPayerId={currentPayerId}
        />
        <RotationList members={rotationMembers} currentPayerId={currentPayerId} />
      </div>
    </section>
  )
}

function RecentPaymentsCard({ group, members }) {
  const payments = (group.paymentHistory ?? [])
    .filter((payment) => !payment.status || payment.status === 'confirmed')
    .slice(0, 3)

  return (
    <section className="group-dashboard-card group-recent-payments-card" aria-labelledby="recent-payments-heading">
      <div className="group-dashboard-card-heading-row">
        <h2 id="recent-payments-heading" className="group-dashboard-card-title">Recent payments</h2>
        <Link to={`/payments?groupId=${encodeURIComponent(group.id)}`} className="group-history-link">
          <span className="group-history-desktop-label">View history</span>
          <span className="group-history-mobile-label">View all</span>
          <ArrowRight size={13} strokeWidth={2} aria-hidden="true" />
        </Link>
      </div>

      {payments.length > 0 ? (
        <ul className="group-payments-list">
          {payments.map((payment) => {
            const payer = members.find((person) => person.id === payment.payerId) ?? peopleById.get(payment.payerId)
            return (
              <li key={payment.id}>
                <div className="group-payment-person">
                  <Avatar src={payer?.avatar} name={payer?.name ?? payment.payerId} sizeClass="h-9 w-9" />
                  <div>
                    <p>{payer?.name ?? 'Unknown member'}</p>
                    <span>{payment.date}</span>
                  </div>
                </div>
                <strong>{payment.amount}</strong>
              </li>
            )
          })}
        </ul>
      ) : (
        <p className="group-empty-payments">No payments recorded for this group yet.</p>
      )}
    </section>
  )
}

function MembersCard({ members }) {
  return (
    <section className="group-dashboard-card group-members-card" aria-labelledby="group-members-heading">
      <h2 id="group-members-heading" className="group-dashboard-card-title">Members ({members.length})</h2>
      <ul className="group-members-list">
        {members.map((person) => (
          <li key={person.id}>
            <Avatar src={person.avatar} name={person.name} sizeClass="h-10 w-10" />
            <div>
              <p>{getDisplayName(person)}</p>
              <span>{person.email}</span>
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

function GroupInformationCard() {
  return (
    <aside className="group-dashboard-info-card">
      <h2>Shared with your circle.</h2>
      <p>
        All active members can view the group and its payment history. Only the current payer can confirm a payment.
      </p>
    </aside>
  )
}

export function GroupDetailPage() {
  const { groupId } = useParams()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const groups = useSelector((state) => state.groups.groups)
  const [loadState, setLoadState] = useState('loading')

  useEffect(() => {
    setLoadState('loading')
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
  const paymentConfirmed = searchParams.get('payment') === 'confirmed'

  const pageTitle = group?.name ? `Groups / ${group.name}` : 'Groups'

  if (loadState === 'loading') {
    return (
      <DashboardLayout pageTitle={pageTitle}>
        <div className="group-dashboard-state" role="status" aria-live="polite" aria-busy="true">
          Loading group…
        </div>
      </DashboardLayout>
    )
  }

  if (!group) {
    return (
      <DashboardLayout pageTitle="Groups">
        <GroupStateMessage
          title="Group not found"
          description="This group is no longer available or the link may be incorrect."
          role="alert"
        />
      </DashboardLayout>
    )
  }

  if (!group.memberIds?.includes(currentUser.id)) {
    return (
      <DashboardLayout pageTitle={pageTitle}>
        <GroupStateMessage
          title="You can’t access this group"
          description="Only members of a group can view its rotation and payment history."
          role="alert"
        />
      </DashboardLayout>
    )
  }

  if (members.length < 2 || rotationMembers.length < 2 || !currentPayer || !nextPayer) {
    return (
      <DashboardLayout pageTitle={pageTitle}>
        <GroupStateMessage
          title="This group needs more members"
          description="A payment rotation needs at least two active members."
          role="alert"
        />
      </DashboardLayout>
    )
  }

  return (
    <DashboardLayout pageTitle={pageTitle}>
      <div className="group-dashboard-page">
        {paymentConfirmed && (
          <p className="group-payment-success" role="status" aria-live="polite">
            Payment recorded. The rotation has moved to {nextPayer.name}.
          </p>
        )}
        <section className="group-dashboard-heading" aria-labelledby="group-dashboard-title">
          <h1 id="group-dashboard-title">{group.name}</h1>
          <p>{members.length} active members · {group.paymentCount ?? group.paymentHistory?.length ?? 0} payments recorded</p>
        </section>

        <PayerBanner
          currentPayer={currentPayer}
          nextPayer={nextPayer}
          canConfirm={canConfirm}
          onConfirm={() => navigate(`/groups/${group.id}/confirm-payment`)}
        />

        <div className="group-dashboard-content-grid">
          <div className="group-dashboard-main-column">
            <PaymentRotationCard
              group={group}
              rotationMembers={rotationMembers}
              currentPayerId={currentPayer.id}
            />
            <RecentPaymentsCard group={group} members={members} />
          </div>

          <div className="group-dashboard-side-column">
            <MembersCard members={members} />
            <GroupInformationCard />
          </div>
        </div>
      </div>

    </DashboardLayout>
  )
}
