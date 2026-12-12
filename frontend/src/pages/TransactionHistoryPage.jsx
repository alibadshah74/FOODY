import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ChevronDown } from 'lucide-react'
import { useDispatch, useSelector } from 'react-redux'
import { Link, useSearchParams } from 'react-router-dom'
import { Avatar } from '../components/Avatar'
import { PaymentHistorySkeleton } from '../components/skeletons/PageSkeletons'
import { DashboardLayout } from '../layouts/DashboardLayout'
import { isFresh } from '../services/cache'
import { getApiError, groupsApi } from '../services/api'
import { mapGroupSummary, mapTransaction } from '../services/domainMappers'
import { groupsFailed, groupsLoading, setGroupsPage } from '../store/groupSlice'
import { appendTransactions, setTransactions, transactionsFailed, transactionsLoading } from '../store/transactionsSlice'

const statusLabels = { confirmed: 'Confirmed', cancelled: 'Cancelled', failed: 'Failed' }

function FilterSelect({ id, label, value, onChange, children }) {
  return <label className="transaction-filter" htmlFor={id}><span>{label}</span><span className="transaction-select-wrap"><select id={id} value={value} onChange={onChange}>{children}</select><ChevronDown size={15} strokeWidth={1.8} aria-hidden="true" /></span></label>
}

function StatusBadge({ status }) {
  const normalized = statusLabels[status] ? status : 'confirmed'
  const icon = normalized === 'confirmed' ? 'OK' : normalized === 'cancelled' ? 'X' : '!'
  return <span className={`transaction-status transaction-status-${normalized}`}><span aria-hidden="true">{icon}</span>{statusLabels[normalized]}</span>
}

function TransactionRows({ transactions, currentUserId }) {
  return <div className="transaction-table" role="table" aria-label="Transaction history"><div className="transaction-table-header" role="row"><span role="columnheader">Payer</span><span role="columnheader">Amount</span><span role="columnheader">Date</span><span role="columnheader">Status</span></div>{transactions.map((transaction) => <div className="transaction-row" role="row" key={transaction.id}><div role="cell"><div className="transaction-payer"><Avatar src={transaction.payer?.avatar} name={transaction.payer?.name} sizeClass="h-9 w-9" /><span>{transaction.payer?.name}{String(transaction.payerId) === String(currentUserId) ? ' (you)' : ''}</span></div>{transaction.notes && <small className="transaction-note">{transaction.notes}</small>}</div><strong role="cell" className="transaction-amount">{transaction.amount}</strong><span role="cell" className="transaction-date">{transaction.date}</span><div role="cell" className="transaction-status-cell"><StatusBadge status={transaction.status} /></div></div>)}</div>
}

function TransactionState({ title, description, groupId, role = 'status', onRetry }) {
  return <section className="transaction-history-state" role={role}><h1>{title}</h1><p>{description}</p>{onRetry ? <button type="button" className="button-primary" onClick={onRetry}>Try again</button> : <Link to={groupId ? `/groups/${groupId}` : '/groups'} className="button-primary">{groupId ? 'Back to Group' : 'Back to Groups'}</Link>}</section>
}

function getDateValue(value) {
  const parsed = new Date(value).getTime()
  return Number.isNaN(parsed) ? 0 : parsed
}

export function TransactionHistoryPage() {
  const [searchParams] = useSearchParams()
  const dispatch = useDispatch()
  const authUser = useSelector((state) => state.auth.user)
  const groupsState = useSelector((state) => state.groups)
  const groups = groupsState.groups
  const requestedGroupId = searchParams.get('groupId')
  const group = requestedGroupId ? groups.find((item) => String(item.id) === String(requestedGroupId)) : groups[0]
  const groupId = group?.id
  const pageState = useSelector((state) => (groupId ? state.transactions.byGroup[groupId] : null))
  const [memberFilter, setMemberFilter] = useState('all')
  const [dateFilter, setDateFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState('all')
  const requestId = useRef(0)

  const loadHistory = useCallback(() => {
    if (!groupId) return
    const currentRequest = ++requestId.current
    dispatch(transactionsLoading(groupId))
    groupsApi.history(groupId, { page_size: 20 }).then((page) => {
      if (currentRequest === requestId.current) dispatch(setTransactions({ groupId, page }))
    }).catch((error) => {
      if (currentRequest === requestId.current) dispatch(transactionsFailed({ groupId, error: getApiError(error, 'Transaction history could not be loaded.').message }))
    })
  }, [dispatch, groupId])

  useEffect(() => {
    if (!isFresh(groupsState.lastLoadedAt)) {
      const currentRequest = ++requestId.current
      dispatch(groupsLoading())
      groupsApi.list({ page_size: 50 }).then((page) => {
        if (currentRequest === requestId.current) dispatch(setGroupsPage({ ...page, results: (page?.results ?? []).map(mapGroupSummary) }))
      }).catch((error) => {
        if (currentRequest === requestId.current) dispatch(groupsFailed(getApiError(error, 'Groups could not be loaded.').message))
      })
      return () => { requestId.current += 1 }
    }
    if (!groupId) return undefined
    setMemberFilter('all')
    setDateFilter('all')
    setStatusFilter('all')
    if (!isFresh(pageState?.lastLoadedAt)) loadHistory()
    return () => { requestId.current += 1 }
  }, [dispatch, groupId, groupsState.lastLoadedAt, loadHistory, pageState?.lastLoadedAt])

  const transactions = useMemo(() => (pageState?.results ?? []).map(mapTransaction), [pageState])
  const members = useMemo(() => {
    const byId = new Map()
    ;(group?.members ?? []).forEach((member) => byId.set(String(member.user_id), { id: String(member.user_id), name: member.display_name, avatar: member.profile_image ?? null }))
    transactions.forEach((transaction) => { if (transaction.payer?.id) byId.set(transaction.payer.id, transaction.payer) })
    return [...byId.values()]
  }, [group, transactions])
  const newestTransactionDate = transactions.reduce((latest, transaction) => Math.max(latest, getDateValue(transaction.created_at)), 0)
  const visibleTransactions = useMemo(() => transactions.filter((transaction) => memberFilter === 'all' || transaction.payerId === memberFilter).filter((transaction) => statusFilter === 'all' || transaction.status === statusFilter).filter((transaction) => {
    const transactionDate = getDateValue(transaction.created_at)
    if (dateFilter === 'older') return transactionDate < newestTransactionDate - 30 * 24 * 60 * 60 * 1000
    if (dateFilter === '7') return transactionDate >= newestTransactionDate - 7 * 24 * 60 * 60 * 1000
    if (dateFilter === '30') return transactionDate >= newestTransactionDate - 30 * 24 * 60 * 60 * 1000
    return true
  }), [dateFilter, memberFilter, newestTransactionDate, statusFilter, transactions])

  function resetFilters() { setMemberFilter('all'); setDateFilter('all'); setStatusFilter('all') }
  function loadNextPage() {
    if (!groupId || !pageState?.next) return
    const currentRequest = ++requestId.current
    groupsApi.page(pageState.next).then((page) => { if (currentRequest === requestId.current) dispatch(appendTransactions({ groupId, page })) }).catch((error) => { if (currentRequest === requestId.current) dispatch(transactionsFailed({ groupId, error: getApiError(error, 'More transactions could not be loaded.').message })) })
  }

  const pageTitle = group?.name ? `Payments / ${group.name}` : 'Payments'
  if ((groupsState.status === 'loading' || groupsState.status === 'idle') && groupsState.groups.length === 0) return <DashboardLayout pageTitle="Payments" activeNav="Payments"><PaymentHistorySkeleton /></DashboardLayout>
  if (groupsState.status === 'error') return <DashboardLayout pageTitle="Payments" activeNav="Payments"><TransactionState title="Groups unavailable" description={groupsState.error} role="alert" /></DashboardLayout>
  if (!group) return <DashboardLayout pageTitle="Payments" activeNav="Payments"><TransactionState title="Transaction history not found" description="Choose a group to view its server-backed payment history." role="alert" /></DashboardLayout>
  if ((pageState?.status === 'loading' && !(pageState.results?.length)) || !pageState) return <DashboardLayout pageTitle={pageTitle} activeNav="Payments"><PaymentHistorySkeleton /></DashboardLayout>
  if (pageState.status === 'error') return <DashboardLayout pageTitle={pageTitle} activeNav="Payments"><TransactionState title="Transaction history unavailable" description={pageState.error} groupId={groupId} role="alert" onRetry={loadHistory} /></DashboardLayout>

  return <DashboardLayout pageTitle={pageTitle} activeNav="Payments"><div className="transaction-history-page"><section className="transaction-history-heading" aria-labelledby="transaction-history-title"><h1 id="transaction-history-title">Transaction history</h1><p>Payment records for {group.name}. The server controls visibility and ordering.</p></section><section className="transaction-filters-card" aria-labelledby="transaction-filters-title"><div className="transaction-filters-heading"><h2 id="transaction-filters-title">Filters</h2><button type="button" onClick={resetFilters}>Reset filters</button></div><div className="transaction-filters-grid"><FilterSelect id="transaction-member" label="Member" value={memberFilter} onChange={(event) => setMemberFilter(event.target.value)}><option value="all">All members</option>{members.map((member) => <option value={member.id} key={member.id}>{member.name}{member.id === String(authUser?.id) ? ' (you)' : ''}</option>)}</FilterSelect><FilterSelect id="transaction-date" label="Date" value={dateFilter} onChange={(event) => setDateFilter(event.target.value)}><option value="all">All dates</option><option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="older">Older than 30 days</option></FilterSelect><FilterSelect id="transaction-status" label="Status" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option value="all">All statuses</option><option value="confirmed">Confirmed</option><option value="cancelled">Cancelled</option><option value="failed">Failed</option></FilterSelect></div></section><section className="transaction-history-results" aria-labelledby="recent-transactions-title"><div className="transaction-results-heading"><h2 id="recent-transactions-title">Recent transactions</h2><span>Newest first</span></div>{transactions.length === 0 ? <div className="transaction-empty-state">No transactions recorded yet.</div> : visibleTransactions.length === 0 ? <div className="transaction-empty-state">No transactions match these filters.</div> : <TransactionRows transactions={visibleTransactions} currentUserId={authUser?.id} />}{pageState.next && <button type="button" className="button-secondary" onClick={loadNextPage}>Load more</button>}</section><p className="transaction-history-footer">Only confirmed payments advance the rotation.</p></div></DashboardLayout>
}
