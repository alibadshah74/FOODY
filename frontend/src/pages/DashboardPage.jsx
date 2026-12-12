import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useDispatch, useSelector } from 'react-redux'
import { ActiveGroupCard } from '../components/dashboard/ActiveGroupCard'
import { RecentPaymentsCard } from '../components/dashboard/RecentPaymentsCard'
import { StatCard } from '../components/dashboard/StatCard'
import { UpNextCard } from '../components/dashboard/UpNextCard'
import { DashboardLayout } from '../layouts/DashboardLayout'
import { dashboardApi, friendsApi, getApiError, groupsApi } from '../services/api'
import { mapGroupSummary, mapTransaction } from '../services/domainMappers'
import { dashboardFailed, dashboardLoading, setDashboard } from '../store/dashboardSlice'
import { groupsFailed, groupsLoading, setGroupsPage } from '../store/groupSlice'

export function DashboardPage() {
  const dispatch = useDispatch()
  const authUser = useSelector((state) => state.auth.user)
  const dashboard = useSelector((state) => state.dashboard)
  const groupsState = useSelector((state) => state.groups)
  const [friendsCount, setFriendsCount] = useState(0)
  const requestId = useRef(0)

  useEffect(() => {
    const currentRequest = ++requestId.current
    dispatch(dashboardLoading())
    dispatch(groupsLoading())
    Promise.allSettled([dashboardApi.get(), groupsApi.list({ page_size: 50 }), friendsApi.listFriends({ page_size: 1 })]).then(([dashboardResult, groupsResult, friendsResult]) => {
      if (currentRequest !== requestId.current) return
      if (dashboardResult.status === 'fulfilled') dispatch(setDashboard(dashboardResult.value))
      else dispatch(dashboardFailed(getApiError(dashboardResult.reason, 'Dashboard could not be loaded.').message))
      if (groupsResult.status === 'fulfilled') {
        const page = groupsResult.value
        dispatch(setGroupsPage({ ...page, results: (page?.results ?? []).map(mapGroupSummary) }))
      } else {
        dispatch(groupsFailed(getApiError(groupsResult.reason, 'Groups could not be loaded.').message))
      }
      if (friendsResult.status === 'fulfilled') setFriendsCount(friendsResult.value?.count ?? friendsResult.value?.results?.length ?? 0)
    })
    return () => { requestId.current += 1 }
  }, [dispatch])

  const data = dashboard.data
  const recentPayments = useMemo(() => (data?.recent_transactions ?? []).map(mapTransaction), [data])
  const currentPayerGroup = groupsState.groups.find((group) => String(group.current_payer?.user_id) === String(authUser?.id) && group.operational)
  const currentUser = { name: authUser?.name ?? 'Foody member', avatar: authUser?.profile_image, status: 'Current payer - You' }

  if (dashboard.status === 'error' || groupsState.status === 'error') {
    return <DashboardLayout pageTitle="Overview"><div className="group-dashboard-state" role="alert"><h1>Dashboard unavailable</h1><p>{dashboard.error || groupsState.error}</p><button type="button" className="button-primary" onClick={() => window.location.reload()}>Try again</button></div></DashboardLayout>
  }

  if (dashboard.status === 'loading' || groupsState.status === 'loading' || !data) {
    return <DashboardLayout pageTitle="Overview"><div className="group-dashboard-state" role="status">Loading your dashboard...</div></DashboardLayout>
  }

  const stats = data.stats
  const statCards = [
    { id: 'friends', label: 'Total Friends', value: String(friendsCount), subtitle: 'Your food-loving circle' },
    { id: 'groups', label: 'Active Groups', value: String(stats.active_groups), subtitle: 'Every circle, its own turn' },
    { id: 'payments', label: 'Total Payments', value: String(stats.total_confirmed_payments), subtitle: 'Treats shared so far' },
  ]

  return (
    <DashboardLayout pageTitle="Overview">
      <section aria-label="Welcome" className="lg:flex lg:items-center lg:justify-between lg:gap-6">
        <div>
          <h1 className="font-display text-[34px] leading-[1.08] tracking-[-0.05em] text-espresso sm:text-[38px] lg:text-[42px]">Welcome back, {(authUser?.name ?? 'there').split(/\s+/)[0]}.</h1>
          <p className="mt-2 text-[14px] text-muted">Good company. A fair turn. What&apos;s next?</p>
        </div>
        <div className="mt-5 flex flex-wrap items-center gap-3 lg:mt-0 lg:shrink-0">
          <Link to="/friends/add" className="inline-flex min-h-[44px] items-center justify-center rounded-[10px] border border-[#eadcc9]/80 bg-white px-5 py-2.5 text-[13px] font-semibold text-espresso">Add Friends</Link>
          <Link to="/groups/create" className="inline-flex min-h-[44px] items-center justify-center rounded-[10px] bg-[#603813] px-5 py-2.5 text-[13px] font-semibold text-white">Create Group</Link>
        </div>
      </section>

      <section aria-label="Dashboard statistics" className="mt-6 grid grid-cols-3 gap-3 sm:gap-4 lg:mt-7 lg:gap-5">
        {statCards.map((stat) => <StatCard key={stat.id} label={stat.label} value={stat.value} subtitle={stat.subtitle} />)}
      </section>

      {currentPayerGroup && (
        <div className="mt-6">
          <UpNextCard
            label={`UP NEXT · ${currentPayerGroup.name}`}
            heading="It&apos;s your turn to treat."
            description="The saved rotation says you are next. Confirm only after paying outside Foody."
            user={currentUser}
            groupRoute={`/groups/${currentPayerGroup.id}`}
          />
        </div>
      )}

      <div className="mt-8 grid gap-8 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)] lg:items-start lg:gap-6">
        <section aria-label="Active groups">
          <div className="flex items-baseline justify-between gap-4"><h2 className="font-display text-[24px] leading-none tracking-[-0.04em] text-espresso sm:text-[26px]">Active groups</h2><span className="text-[12px] text-muted">{groupsState.count} groups</span></div>
          <div className="mt-4 space-y-4">{groupsState.groups.map((group) => <ActiveGroupCard key={group.id} group={group} />)}</div>
          {groupsState.groups.length === 0 && <p className="mt-4 rounded-[18px] bg-white p-8 text-center text-[13px] text-muted">No groups yet. Create one with your accepted friends.</p>}
        </section>
        <section aria-label="Recent payments"><h2 className="font-display text-[24px] leading-none tracking-[-0.04em] text-espresso sm:text-[26px]">Recent payments</h2><div className="mt-4">{recentPayments.length > 0 ? <RecentPaymentsCard payments={recentPayments} /> : <p className="rounded-[18px] bg-white p-8 text-center text-[13px] text-muted">No payments recorded yet.</p>}</div></section>
      </div>
      <p className="mt-8 text-[11px] text-muted">Shared spending: {stats.total_recorded_spending} {stats.currency} · Personally paid: {stats.total_personally_paid} {stats.currency}</p>
    </DashboardLayout>
  )
}
