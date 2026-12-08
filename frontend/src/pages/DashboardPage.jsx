import { Link } from 'react-router-dom'
import { useSelector } from 'react-redux'
import { ActiveGroupCard } from '../components/dashboard/ActiveGroupCard'
import { RecentPaymentsCard } from '../components/dashboard/RecentPaymentsCard'
import { StatCard } from '../components/dashboard/StatCard'
import { UpNextCard } from '../components/dashboard/UpNextCard'
import {
  currentUser,
  dashboardStats,
  recentPayments,
  upNextTreat,
} from '../data/dashboardData'
import { DashboardLayout } from '../layouts/DashboardLayout'

/**
 * Authenticated Foody dashboard page reproducing the responsive
 * mobile, tablet, and desktop layouts from Figma.
 */
export function DashboardPage() {
  const groups = useSelector((state) => state.groups.groups)

  return (
    <DashboardLayout pageTitle="Overview">
      {/* Welcome Row */}
      <section aria-label="Welcome" className="lg:flex lg:items-center lg:justify-between lg:gap-6">
        <div>
          <h1 className="font-display text-[34px] leading-[1.08] tracking-[-0.05em] text-espresso sm:text-[38px] lg:text-[42px]">
            Welcome back, {currentUser.firstName}.
          </h1>
          <p className="mt-2 text-[14px] text-muted">
            Good company. A fair turn. What&apos;s next?
          </p>
        </div>

        <div className="mt-5 flex flex-wrap items-center gap-3 lg:mt-0 lg:shrink-0">
          <Link
            to="/friends/add"
            className="inline-flex min-h-[44px] items-center justify-center rounded-[10px] border border-[#eadcc9]/80 bg-white px-5 py-2.5 text-[13px] font-semibold text-espresso shadow-[0_1px_2px_rgba(59,32,15,0.04)] transition-colors hover:bg-soft-beige focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-coffee"
          >
            Add Friends
          </Link>
          <Link
            to="/groups/create"
            className="inline-flex min-h-[44px] items-center justify-center rounded-[10px] bg-[#603813] px-5 py-2.5 text-[13px] font-semibold text-white transition-colors hover:bg-espresso focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-coffee"
          >
            Create Group
          </Link>
        </div>
      </section>

      {/* Summary Statistics */}
      <section aria-label="Dashboard statistics" className="mt-6 grid grid-cols-3 gap-3 sm:gap-4 lg:mt-7 lg:gap-5">
        {dashboardStats.map((stat) => (
          <StatCard
            key={stat.id}
            label={stat.label}
            value={stat.id === 'groups' ? String(groups.length) : stat.value}
            subtitle={stat.subtitle}
          />
        ))}
      </section>

      {/* Up Next Highlight Card */}
      <div className="mt-6">
        <UpNextCard
          label={upNextTreat.label}
          heading={upNextTreat.heading}
          description={upNextTreat.description}
          user={upNextTreat.user}
          groupRoute={`/groups/${upNextTreat.groupSlug}`}
        />
      </div>

      {/* Active Groups & Recent Payments */}
      <div className="mt-8 grid gap-8 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)] lg:items-start lg:gap-6">
        <section aria-label="Active groups">
          <div className="flex items-baseline justify-between gap-4">
            <h2 className="font-display text-[24px] leading-none tracking-[-0.04em] text-espresso sm:text-[26px]">
              Active groups
            </h2>
          <span className="text-[12px] text-muted">{groups.length} groups</span>
          </div>

          <div className="mt-4 space-y-4">
            {groups.map((group) => (
              <ActiveGroupCard key={group.id} group={group} />
            ))}
          </div>
        </section>

        <section aria-label="Recent payments">
          <h2 className="font-display text-[24px] leading-none tracking-[-0.04em] text-espresso sm:text-[26px]">
            Recent payments
          </h2>
          <div className="mt-4">
            <RecentPaymentsCard payments={recentPayments} />
          </div>
        </section>
      </div>

      <p className="mt-8 text-[11px] text-muted">
        Every unique circle has its own group and saved rotation.
      </p>
    </DashboardLayout>
  )
}
