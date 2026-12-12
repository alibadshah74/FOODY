function Bone({ className = '' }) {
  return <span className={`foody-skeleton block rounded-[10px] bg-[#eadcca] ${className}`} aria-hidden="true" />
}

export function DashboardSkeleton() {
  return (
    <div className="space-y-7" role="status" aria-busy="true" aria-label="Loading dashboard">
      <div className="flex items-start justify-between gap-6"><div className="space-y-3"><Bone className="h-10 w-64" /><Bone className="h-4 w-48" /></div><Bone className="h-11 w-32" /></div>
      <div className="grid grid-cols-3 gap-3 sm:gap-4"><Bone className="h-24" /><Bone className="h-24" /><Bone className="h-24" /></div>
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]"><section className="space-y-4"><Bone className="h-8 w-48" /><Bone className="h-28" /><Bone className="h-28" /></section><section className="space-y-4"><Bone className="h-8 w-48" /><Bone className="h-48" /></section></div>
    </div>
  )
}

export function FriendsSkeleton() {
  return (
    <div className="space-y-5" role="status" aria-busy="true" aria-label="Loading friends">
      <div className="flex items-start justify-between gap-6"><div className="space-y-3"><Bone className="h-10 w-56" /><Bone className="h-4 w-72" /></div><Bone className="h-11 w-32" /></div>
      <Bone className="h-12 w-full" />
      <Bone className="h-4 w-32" />
      {[1, 2, 3].map((item) => <Bone key={item} className="h-20 w-full" />)}
    </div>
  )
}

export function GroupsSkeleton() {
  return (
    <div className="space-y-5" role="status" aria-busy="true" aria-label="Loading groups">
      <div className="space-y-3"><Bone className="h-10 w-56" /><Bone className="h-4 w-80" /></div>
      {[1, 2, 3].map((item) => <Bone key={item} className="h-28 w-full" />)}
    </div>
  )
}

export function ProfileSkeleton() {
  return (
    <div className="space-y-6" role="status" aria-busy="true" aria-label="Loading profile">
      <div className="space-y-3"><Bone className="h-10 w-64" /><Bone className="h-4 w-80" /></div>
      <Bone className="h-48 w-full" />
      <Bone className="h-56 w-full" />
    </div>
  )
}

export function PaymentHistorySkeleton() {
  return (
    <div className="space-y-5" role="status" aria-busy="true" aria-label="Loading payment history">
      <div className="space-y-3"><Bone className="h-10 w-64" /><Bone className="h-4 w-80" /></div>
      <Bone className="h-28 w-full" />
      <Bone className="h-80 w-full" />
    </div>
  )
}

export function PaymentConfirmationSkeleton() {
  return (
    <div className="space-y-6" role="status" aria-busy="true" aria-label="Loading payment details">
      <div className="space-y-3"><Bone className="h-8 w-40" /><Bone className="h-10 w-72" /><Bone className="h-4 w-80" /></div>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]"><Bone className="h-[420px]" /><Bone className="h-64" /></div>
    </div>
  )
}

export function GroupDetailsSkeleton() {
  return (
    <div className="group-dashboard-page group-details-skeleton" role="status" aria-busy="true" aria-label="Loading group details">
      <div className="group-skeleton-heading"><span className="group-skeleton-line group-skeleton-title" /><span className="group-skeleton-line group-skeleton-meta" /></div>
      <div className="group-skeleton-banner"><span className="group-skeleton-circle" /><span className="group-skeleton-line group-skeleton-banner-line" /><span className="group-skeleton-button" /></div>
      <div className="group-dashboard-content-grid"><div className="group-dashboard-main-column"><section className="group-dashboard-card"><span className="group-skeleton-line group-skeleton-card-title" /><span className="group-skeleton-block" /></section><section className="group-dashboard-card"><span className="group-skeleton-line group-skeleton-card-title" /><span className="group-skeleton-block group-skeleton-short" /></section></div><div className="group-dashboard-side-column"><section className="group-dashboard-card"><span className="group-skeleton-line group-skeleton-card-title" /><span className="group-skeleton-block group-skeleton-members" /></section><aside className="group-dashboard-info-card"><span className="group-skeleton-line group-skeleton-card-title" /><span className="group-skeleton-block group-skeleton-info" /></aside></div></div>
    </div>
  )
}
