import { Link } from 'react-router-dom'
import { Avatar } from '../Avatar'

/**
 * Friend card with stacked actions on mobile and inline right-aligned actions on tablet/desktop.
 */
export function FriendCard({ friend, onRequestRemove }) {
  const sharedLabel = `${friend.sharedGroups} ${friend.sharedGroups === 1 ? 'shared group' : 'shared groups'}`

  return (
    <article className="rounded-[18px] bg-white p-5 shadow-[0_2px_10px_rgba(59,32,15,0.03)] sm:flex sm:items-center sm:justify-between sm:gap-6 sm:px-6 sm:py-5">
      <div className="flex items-center gap-4 min-w-0">
        <Avatar src={friend.avatar} name={friend.name} sizeClass="h-12 w-12" />
        <div className="min-w-0">
          <h2 className="truncate text-[15px] font-semibold text-espresso">{friend.name}</h2>
          <p className="mt-0.5 truncate text-[12px] text-muted">{friend.email}</p>
          <p className="mt-0.5 text-[12px] text-muted">{sharedLabel}</p>
        </div>
      </div>

      <div className="mt-4 grid grid-cols-2 gap-3 sm:mt-0 sm:flex sm:shrink-0 sm:items-center sm:gap-3">
        <Link
          to={`/friends/${friend.slug}`}
          className="inline-flex min-h-[40px] items-center justify-center rounded-[10px] border border-[#e7d8c6] bg-white px-4 py-2 text-[12px] font-semibold text-espresso transition-colors hover:bg-cream focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-coffee sm:px-5 sm:text-[13px]"
        >
          View profile
        </Link>
        <button
          type="button"
          onClick={() => onRequestRemove(friend)}
          className="inline-flex min-h-[40px] cursor-pointer items-center justify-center rounded-[10px] border border-[#e7d8c6] bg-white px-4 py-2 text-[12px] font-semibold text-espresso transition-colors hover:bg-cream focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-coffee sm:px-5 sm:text-[13px]"
        >
          Remove
        </button>
      </div>
    </article>
  )
}
