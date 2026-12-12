import { useCallback, useEffect, useRef } from 'react'
import { ArrowLeft } from 'lucide-react'
import { useDispatch, useSelector } from 'react-redux'
import { Link, useParams } from 'react-router-dom'
import { Avatar } from '../components/Avatar'
import { ActiveGroupCard } from '../components/dashboard/ActiveGroupCard'
import { GroupsSkeleton } from '../components/skeletons/PageSkeletons'
import { DashboardLayout } from '../layouts/DashboardLayout'
import { isFresh } from '../services/cache'
import { getApiError, groupsApi } from '../services/api'
import { mapGroupSummary } from '../services/domainMappers'
import { appendGroupsPage, groupsFailed, groupsLoading, setGroupsPage } from '../store/groupSlice'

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
  const friend = useSelector((state) => state.friendsDirectory.acceptedFriends.find((item) => item.id === friendId))

  if (!friend) {
    return (
      <PlaceholderShell
        pageTitle="Your circle / Friends"
        eyebrow="Friend profile"
        heading="Friend profile unavailable"
        description="This friend is no longer in your accepted friend list, or the profile link is no longer valid."
      >
        <Link to="/friends" className="button-primary">Back to Friends</Link>
      </PlaceholderShell>
    )
  }

  return (
    <PlaceholderShell
      pageTitle={`Your circle / Friends / ${friend.name}`}
      eyebrow="Friend profile"
      heading={friend.name}
      description="Connected Foody member."
    >
      <div className="flex items-center gap-4 rounded-[14px] bg-cream p-4">
        <Avatar src={friend.profile_image} name={friend.name} sizeClass="h-14 w-14" />
        <div>
          <p className="text-[15px] font-semibold text-espresso">{friend.name}</p>
          <p className="text-[13px] text-muted">Accepted Foody friend</p>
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
  const dispatch = useDispatch()
  const groupsState = useSelector((state) => state.groups)
  const requestId = useRef(0)

  const loadGroups = useCallback(() => {
    const currentRequest = ++requestId.current
    dispatch(groupsLoading())
    groupsApi.list({ page_size: 20 }).then((page) => {
      if (currentRequest === requestId.current) dispatch(setGroupsPage({ ...page, results: (page?.results ?? []).map(mapGroupSummary) }))
    }).catch((error) => {
      if (currentRequest === requestId.current) dispatch(groupsFailed(getApiError(error, 'Groups could not be loaded.').message))
    })
  }, [dispatch])

  useEffect(() => {
    if (!isFresh(groupsState.lastLoadedAt)) loadGroups()
    return () => { requestId.current += 1 }
  }, [groupsState.lastLoadedAt, loadGroups])

  function loadNextPage() {
    const currentRequest = ++requestId.current
    groupsApi.page(groupsState.next).then((page) => {
      if (currentRequest === requestId.current) dispatch(appendGroupsPage({ ...page, results: (page?.results ?? []).map(mapGroupSummary) }))
    }).catch((error) => {
      if (currentRequest === requestId.current) dispatch(groupsFailed(getApiError(error, 'More groups could not be loaded.').message))
    })
  }

  return (
    <PlaceholderShell
      pageTitle="Groups"
      eyebrow="Saved rotations"
      heading="Your Groups"
      description="Every circle has its own group and saved payment turn order."
    >
      {(groupsState.status === 'loading' || groupsState.status === 'idle') && groupsState.groups.length === 0 && <GroupsSkeleton />}
      {groupsState.status === 'error' && groupsState.groups.length === 0 && <div className="rounded-[18px] bg-cream p-6 text-[13px] text-muted" role="alert"><p>{groupsState.error}</p><button type="button" className="button-primary mt-4" onClick={loadGroups}>Try again</button></div>}
      {groupsState.groups.length > 0 || groupsState.status === 'ready' || groupsState.status === 'refreshing' || groupsState.status === 'stale' ? <div className="space-y-4">
        {groupsState.groups.map((group) => (
          <ActiveGroupCard key={group.id} group={group} />
        ))}
        {groupsState.groups.length === 0 && <p className="rounded-[18px] bg-cream p-6 text-[13px] text-muted">No groups yet. Create one with accepted friends.</p>}
        {groupsState.next && <button type="button" className="button-secondary mt-4" onClick={loadNextPage}>Load more groups</button>}
      </div> : null}
      <div className="mt-6">
        <Link to="/groups/create" className="button-primary">
          Create Group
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
