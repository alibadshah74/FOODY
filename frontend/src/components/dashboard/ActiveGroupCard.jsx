import { ArrowRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Avatar } from '../Avatar'

/**
 * Card representing one active food circle and its next scheduled payer.
 */
export function ActiveGroupCard({ group }) {
  return (
    <article className="rounded-[18px] bg-white p-5 shadow-[0_2px_10px_rgba(59,32,15,0.03)] sm:p-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h3 className="font-display text-[22px] leading-[1.15] tracking-[-0.035em] text-espresso sm:text-[24px]">
            {group.name}
          </h3>
          <p className="mt-1 text-[12px] text-muted">{group.membersLabel}</p>
        </div>

        <Link
          to={`/groups/${group.slug}`}
          className="auth-link inline-flex shrink-0 items-center gap-1 pt-1 text-[12px] font-semibold transition-colors hover:underline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-coffee"
        >
          <span>Open</span>
          <ArrowRight size={13} strokeWidth={2} aria-hidden="true" />
        </Link>
      </div>

      <div className="mt-4 flex items-center gap-3 rounded-[12px] bg-[#f6eee3] px-3.5 py-2.5">
        <Avatar src={group.nextAvatar} name={group.nextName} sizeClass="h-7 w-7" textClass="text-[10px]" />
        <p className="text-[12px] font-semibold text-espresso sm:text-[13px]">
          Next: {group.nextDisplay}
        </p>
      </div>
    </article>
  )
}
