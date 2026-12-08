import { ArrowLeft } from 'lucide-react'
import { useDispatch, useSelector } from 'react-redux'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Avatar } from '../components/Avatar'
import { ActiveGroupCard } from '../components/dashboard/ActiveGroupCard'
import { RecentPaymentsCard } from '../components/dashboard/RecentPaymentsCard'
import { currentUser, friendsList, recentPayments } from '../data/dashboardData'
import { DashboardLayout } from '../layouts/DashboardLayout'
import { clearLocalDemoSession, logoutDemoSession } from '../store/authSlice'

function PlaceholderShell({ pageTitle, eyebrow, heading, description, children }) {
  return (
    <DashboardLayout pageTitle={pageTitle}>
      <div className="rounded-[20px] bg-white p-6 shadow-[0_2px_12px_rgba(59,32,15,0.04)] sm:p-8">
        <Link
          to="/dashboard"
          className="auth-link inline-flex items-center gap-2 text-[13px] font-medium transition-colors hover:underline"
        >
          <ArrowLeft size={14} strokeWidth={1.8} aria-hidden="true" />
          Back to Dashboard
        </Link>

        <p className="mt-6 text-[10px] font-bold uppercase tracking-[0.16em] text-coffee">
          {eyebrow}
        </p>
        <h1 className="mt-2 font-display text-[30px] leading-[1.08] tracking-[-0.04em] text-espresso sm:text-[36px]">
          {heading}
        </h1>
        <p className="mt-3 max-w-[560px] text-[14px] leading-[1.55] text-muted">
          {description}
        </p>

        {children && <div className="mt-7">{children}</div>}
      </div>
    </DashboardLayout>
  )
}

export function FriendProfilePage() {
  const { friendId } = useParams()
  const friend = friendsList.find((item) => item.slug === friendId || item.id === friendId) ?? friendsList[0]
  const sharedLabel = `${friend.sharedGroups} ${friend.sharedGroups === 1 ? 'shared group' : 'shared groups'}`

  return (
    <PlaceholderShell
      pageTitle={`Your circle / Friends / ${friend.name}`}
      eyebrow="Friend profile"
      heading={friend.name}
      description={`Connected in ${friend.circleNote}.`}
    >
      <div className="flex items-center gap-4 rounded-[14px] bg-cream p-4">
        <Avatar src={friend.avatar} name={friend.name} sizeClass="h-14 w-14" />
        <div>
          <p className="text-[15px] font-semibold text-espresso">{friend.name}</p>
          <p className="text-[13px] text-muted">{friend.email}</p>
          <p className="mt-0.5 text-[12px] text-muted">{sharedLabel}</p>
        </div>
      </div>

      <div className="mt-6 flex flex-wrap gap-3">
        <Link to="/friends" className="button-primary">
          Back to Friends
        </Link>
        <Link to="/groups" className="button-secondary">
          View Groups
        </Link>
      </div>
    </PlaceholderShell>
  )
}

export function GroupsPage() {
  const groups = useSelector((state) => state.groups.groups)

  return (
    <PlaceholderShell
      pageTitle="Groups"
      eyebrow="Saved rotations"
      heading="Your Groups"
      description="Every circle has its own group and saved payment turn order."
    >
      <div className="space-y-4">
        {groups.map((group) => (
          <ActiveGroupCard key={group.id} group={group} />
        ))}
      </div>
      <div className="mt-6">
        <Link to="/groups/create" className="button-primary">
          Create Group
        </Link>
      </div>
    </PlaceholderShell>
  )
}

export function CreateGroupPage() {
  return (
    <PlaceholderShell
      pageTitle="Create Group"
      eyebrow="New circle"
      heading="Create a Group"
      description="Set up a new food circle and choose your starting rotation. Group creation will be connected to the backend soon."
    >
      <Link to="/groups" className="button-secondary">
        View All Groups
      </Link>
    </PlaceholderShell>
  )
}

export function GroupDetailPage() {
  const { groupId } = useParams()
  const groups = useSelector((state) => state.groups.groups)
  const group = groups.find((item) => item.slug === groupId || item.id === groupId) ?? groups[0]

  return (
    <PlaceholderShell
      pageTitle={group.name}
      eyebrow="Group rotation"
      heading={group.name}
      description={`Members: ${group.membersLabel}.`}
    >
      <div className="flex items-center gap-3.5 rounded-[14px] bg-[#f6eee3] p-4">
        <Avatar src={group.nextAvatar} name={group.nextName} sizeClass="h-10 w-10" />
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.1em] text-coffee">Up next</p>
          <p className="text-[15px] font-semibold text-espresso">{group.nextDisplay}</p>
        </div>
      </div>
      <div className="mt-6 flex flex-wrap gap-3">
        <Link to="/groups" className="button-secondary">
          All Groups
        </Link>
        <Link to="/payments" className="button-primary">
          View Payments
        </Link>
      </div>
    </PlaceholderShell>
  )
}

export function PaymentsPage() {
  const [searchParams] = useSearchParams()
  const groups = useSelector((state) => state.groups.groups)
  const groupId = searchParams.get('groupId')
  const group = groups.find((item) => item.id === groupId || item.slug === groupId)
  const groupPayments = (group?.paymentHistory ?? []).map((payment) => {
    const payer = [currentUser, ...friendsList].find((person) => person.id === payment.payerId)
    return {
      ...payment,
      payer: payer?.name ?? 'Unknown member',
      title: payer?.name ?? 'Unknown member',
      group: group.name,
      avatar: payer?.avatar,
    }
  })
  const visiblePayments = groupId && group ? groupPayments : groupId ? [] : recentPayments

  return (
    <PlaceholderShell
      pageTitle={group ? `${group.name} / Payment history` : 'Payments'}
      eyebrow="Shared history"
      heading={group ? `${group.name} history` : 'Recent Payments'}
      description={
        group
          ? `Payments recorded for ${group.name}.`
          : 'Track who treated and keep every round transparent across your circles.'
      }
    >
      {visiblePayments.length > 0 ? (
        <RecentPaymentsCard payments={visiblePayments} />
      ) : (
        <div className="rounded-[18px] bg-white p-6 text-[13px] text-muted">
          No payments recorded for this group yet.
        </div>
      )}
    </PlaceholderShell>
  )
}

export function ProfilePage() {
  const dispatch = useDispatch()
  const navigate = useNavigate()

  function handleLogout() {
    clearLocalDemoSession()
    dispatch(logoutDemoSession())
    navigate('/login')
  }

  return (
    <PlaceholderShell
      pageTitle="Profile & Settings"
      eyebrow="Account"
      heading={currentUser.name}
      description="Manage your Foody profile details and demo session preferences."
    >
      <div className="flex items-center gap-4 rounded-[14px] bg-cream p-4">
        <Avatar src={currentUser.avatar} name={currentUser.name} sizeClass="h-14 w-14" />
        <div>
          <p className="text-[15px] font-semibold text-espresso">{currentUser.name}</p>
          <p className="text-[13px] text-muted">{currentUser.email}</p>
        </div>
      </div>

      <div className="mt-6 flex flex-wrap gap-3">
        <button
          type="button"
          onClick={handleLogout}
          className="button-primary cursor-pointer"
        >
          Log out
        </button>
        <Link to="/dashboard" className="button-secondary">
          Back to Dashboard
        </Link>
      </div>
    </PlaceholderShell>
  )
}

export function HelpSupportPage() {
  return (
    <PlaceholderShell
      pageTitle="Help & Support"
      eyebrow="Support"
      heading="Help & Support"
      description="Have questions about group rotations or payment history? Support resources will be available here soon."
    >
      <Link to="/dashboard" className="button-primary">
        Return to Dashboard
      </Link>
    </PlaceholderShell>
  )
}
