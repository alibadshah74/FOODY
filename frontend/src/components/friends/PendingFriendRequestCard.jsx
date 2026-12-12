import { Avatar } from '../Avatar'

export function PendingFriendRequestCard({ request, direction, busy, onAccept, onReject }) {
  const person = request.other_user
  const isIncoming = direction === 'received'

  return (
    <article className="rounded-[18px] bg-white p-5 shadow-[0_2px_10px_rgba(59,32,15,0.03)] sm:flex sm:items-center sm:justify-between sm:gap-6 sm:px-6 sm:py-5">
      <div className="flex min-w-0 items-center gap-4">
        <Avatar src={person.profile_image} name={person.name} sizeClass="h-12 w-12" />
        <div className="min-w-0">
          <h3 className="truncate text-[15px] font-semibold text-espresso">{person.name}</h3>
          <p className="mt-1 text-[12px] text-muted">{isIncoming ? 'Wants to be your friend' : 'Waiting for acceptance'}</p>
        </div>
      </div>
      <div className="mt-4 flex gap-3 sm:mt-0 sm:shrink-0">
        {isIncoming ? (
          <>
          <button type="button" disabled={busy} onClick={() => onAccept(request.id)} className="button-primary">
            {busy === 'accept' ? 'Accepting…' : 'Accept'}
          </button>
          <button type="button" disabled={Boolean(busy)} onClick={() => onReject(request.id)} className="button-secondary">
            {busy === 'reject' ? 'Rejecting…' : 'Reject'}
          </button>
          </>
        ) : <span className="self-center text-[12px] font-semibold text-coffee">Pending</span>}
      </div>
    </article>
  )
}
