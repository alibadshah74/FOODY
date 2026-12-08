import { Avatar } from '../Avatar'
import { FriendRequestButton } from './FriendRequestButton'

export function FriendSearchResultCard({ user, status, onSendRequest }) {
  return (
    <article className="rounded-[18px] bg-white p-6 shadow-[0_2px_10px_rgba(59,32,15,0.025)] sm:flex sm:min-h-[96px] sm:items-center sm:justify-between sm:gap-6">
      <div className="flex min-w-0 items-start gap-4 sm:items-center">
        <Avatar src={user.avatar} name={user.name} sizeClass="h-12 w-12" />
        <div className="min-w-0">
          <h3 className="truncate text-[15px] font-semibold text-espresso">{user.name}</h3>
          <p className="mt-1 truncate text-[12px] text-muted">{user.email}</p>
          {status === 'pending' && (
            <p className="mt-1 text-[12px] text-muted">Waiting for acceptance</p>
          )}
          {status === 'existing' && (
            <p className="mt-1 text-[12px] text-muted">Already in your circle</p>
          )}
        </div>
      </div>

      <div className="mt-5 sm:mt-0 sm:shrink-0">
        <FriendRequestButton status={status} onSend={() => onSendRequest(user.id)} />
      </div>
    </article>
  )
}
