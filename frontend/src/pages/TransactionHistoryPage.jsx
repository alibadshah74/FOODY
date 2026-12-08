import { useEffect, useMemo, useState } from 'react'
import { ChevronDown } from 'lucide-react'
import { useSelector } from 'react-redux'
import { Link, useSearchParams } from 'react-router-dom'
import { Avatar } from '../components/Avatar'
import { currentUser, friendsList } from '../data/dashboardData'
import { DashboardLayout } from '../layouts/DashboardLayout'

const peopleById = new Map([
  [currentUser.id, currentUser],
  ...friendsList.map((friend) => [friend.id, friend]),
])

const statusLabels = {
  confirmed: 'Confirmed',
  cancelled: 'Cancelled',
  failed: 'Failed',
}

function getStatusLabel(status) {
  return statusLabels[status] ?? 'Confirmed'
}

function getDateValue(date) {
  const value = new Date(date).getTime()
  return Number.isNaN(value) ? 0 : value
}

function FilterSelect({ id, label, value, onChange, children }) {
  return (
    <label className="transaction-filter" htmlFor={id}>
      <span>{label}</span>
      <span className="transaction-select-wrap">
        <select id={id} value={value} onChange={onChange}>
          {children}
        </select>
        <ChevronDown size={15} strokeWidth={1.8} aria-hidden="true" />
      </span>
    </label>
  )
}

function StatusBadge({ status }) {
  const normalizedStatus = statusLabels[status] ? status : 'confirmed'
  const icon = normalizedStatus === 'confirmed' ? '✓' : normalizedStatus === 'cancelled' ? '×' : '!'

  return (
    <span className={`transaction-status transaction-status-${normalizedStatus}`}>
      <span aria-hidden="true">{icon}</span>
      {getStatusLabel(normalizedStatus)}
    </span>
  )
}

function TransactionPayer({ transaction }) {
  return (
    <div className="transaction-payer">
      <Avatar src={transaction.payer?.avatar} name={transaction.payer?.name ?? transaction.payerId} sizeClass="h-9 w-9" />
      <span>{transaction.payer?.id === currentUser.id ? `${transaction.payer.name} (you)` : transaction.payer?.name ?? 'Unknown member'}</span>
    </div>
  )
}

function TransactionRows({ transactions }) {
  return (
    <div className="transaction-table" role="table" aria-label="Transaction history">
      <div className="transaction-table-header" role="row">
        <span role="columnheader">Payer</span>
        <span role="columnheader">Amount</span>
        <span role="columnheader">Date</span>
        <span role="columnheader">Status</span>
      </div>
      {transactions.map((transaction) => (
        <div className="transaction-row" role="row" key={transaction.id}>
          <div role="cell"><TransactionPayer transaction={transaction} /></div>
          <strong role="cell" className="transaction-amount">{transaction.amount}</strong>
          <span role="cell" className="transaction-date">{transaction.date}</span>
          <div role="cell" className="transaction-status-cell"><StatusBadge status={transaction.status} /></div>
        </div>
      ))}
    </div>
  )
}

function TransactionState({ title, description, groupId, role = 'status' }) {
  return (
    <section className="transaction-history-state" role={role}>
      <h1>{title}</h1>
      <p>{description}</p>
      <Link to={groupId ? `/groups/${groupId}` : '/groups'} className="button-primary">
        {groupId ? 'Back to Group' : 'Back to Groups'}
      </Link>
    </section>
  )
}

export function TransactionHistoryPage() {
  const [searchParams] = useSearchParams()
  const groups = useSelector((state) => state.groups.groups)
  const requestedGroupId = searchParams.get('groupId')
  const group = requestedGroupId
    ? groups.find((item) => item.id === requestedGroupId || item.slug === requestedGroupId)
    : groups[0]
  const [loadState, setLoadState] = useState('loading')
  const [memberFilter, setMemberFilter] = useState('all')
  const [dateFilter, setDateFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState('all')

  useEffect(() => {
    setLoadState('loading')
    setMemberFilter('all')
    setDateFilter('all')
    setStatusFilter('all')
    const timeoutId = window.setTimeout(() => setLoadState('ready'), 120)
    return () => window.clearTimeout(timeoutId)
  }, [requestedGroupId])

  const members = useMemo(
    () => (group?.memberIds ?? []).map((id) => peopleById.get(id)).filter(Boolean),
    [group],
  )
  const transactions = useMemo(
    () => (group?.paymentHistory ?? []).map((transaction, index) => ({
      ...transaction,
      payer: members.find((person) => person.id === transaction.payerId) ?? peopleById.get(transaction.payerId),
      originalIndex: index,
      status: transaction.status ?? 'confirmed',
    })),
    [group, members],
  )
  const newestTransactionDate = transactions.reduce(
    (latest, transaction) => Math.max(latest, getDateValue(transaction.date)),
    0,
  )
  const visibleTransactions = useMemo(() => {
    const dateThreshold = dateFilter === '7'
      ? newestTransactionDate - 7 * 24 * 60 * 60 * 1000
      : dateFilter === '30'
        ? newestTransactionDate - 30 * 24 * 60 * 60 * 1000
        : null

    return transactions
      .filter((transaction) => memberFilter === 'all' || transaction.payerId === memberFilter)
      .filter((transaction) => statusFilter === 'all' || transaction.status === statusFilter)
      .filter((transaction) => {
        const transactionDate = getDateValue(transaction.date)
        if (dateFilter === 'older') return transactionDate < newestTransactionDate - 30 * 24 * 60 * 60 * 1000
        return dateThreshold == null || transactionDate >= dateThreshold
      })
      .sort((first, second) => getDateValue(second.date) - getDateValue(first.date) || first.originalIndex - second.originalIndex)
  }, [dateFilter, memberFilter, newestTransactionDate, statusFilter, transactions])

  function resetFilters() {
    setMemberFilter('all')
    setDateFilter('all')
    setStatusFilter('all')
  }

  const pageTitle = group?.name ? `Payments / ${group.name}` : 'Payments'

  if (loadState === 'loading') {
    return (
      <DashboardLayout pageTitle={pageTitle} activeNav="Payments">
        <div className="transaction-history-state" role="status" aria-live="polite" aria-busy="true">
          Loading transaction history…
        </div>
      </DashboardLayout>
    )
  }

  if (!group) {
    return (
      <DashboardLayout pageTitle="Payments" activeNav="Payments">
        <TransactionState
          title="Transaction history not found"
          description="This group is no longer available or the link may be incorrect."
          role="alert"
        />
      </DashboardLayout>
    )
  }

  if (!group.memberIds?.includes(currentUser.id)) {
    return (
      <DashboardLayout pageTitle={pageTitle} activeNav="Payments">
        <TransactionState
          title="You can’t view this history"
          description="Only active members of this group can view its transactions."
          groupId={group.id}
          role="alert"
        />
      </DashboardLayout>
    )
  }

  return (
    <DashboardLayout pageTitle={pageTitle} activeNav="Payments">
      <div className="transaction-history-page">
        <section className="transaction-history-heading" aria-labelledby="transaction-history-title">
          <h1 id="transaction-history-title">Transaction history</h1>
          <p>Payment records for {group.name}. All active members can view this history.</p>
        </section>

        <section className="transaction-filters-card" aria-labelledby="transaction-filters-title">
          <div className="transaction-filters-heading">
            <h2 id="transaction-filters-title">Filters</h2>
            <button type="button" onClick={resetFilters}>Reset filters</button>
          </div>
          <div className="transaction-filters-grid">
            <FilterSelect id="transaction-member" label="Member" value={memberFilter} onChange={(event) => setMemberFilter(event.target.value)}>
              <option value="all">All members</option>
              {members.map((member) => <option value={member.id} key={member.id}>{member.id === currentUser.id ? `${member.name} (you)` : member.name}</option>)}
            </FilterSelect>
            <FilterSelect id="transaction-date" label="Date" value={dateFilter} onChange={(event) => setDateFilter(event.target.value)}>
              <option value="all">All dates</option>
              <option value="7">Last 7 days</option>
              <option value="30">Last 30 days</option>
              <option value="older">Older than 30 days</option>
            </FilterSelect>
            <FilterSelect id="transaction-status" label="Status" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
              <option value="all">All statuses</option>
              <option value="confirmed">Confirmed</option>
              <option value="cancelled">Cancelled</option>
              <option value="failed">Failed</option>
            </FilterSelect>
          </div>
        </section>

        <section className="transaction-history-results" aria-labelledby="recent-transactions-title">
          <div className="transaction-results-heading">
            <h2 id="recent-transactions-title">Recent transactions</h2>
            <span>Newest first</span>
          </div>
          {transactions.length === 0 ? (
            <div className="transaction-empty-state">No transactions recorded yet.</div>
          ) : visibleTransactions.length === 0 ? (
            <div className="transaction-empty-state">No transactions match these filters.</div>
          ) : (
            <TransactionRows transactions={visibleTransactions} />
          )}
        </section>

        <p className="transaction-history-footer">Only confirmed payments advance the rotation.</p>
      </div>
    </DashboardLayout>
  )
}

