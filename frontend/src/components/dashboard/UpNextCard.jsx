import { Link } from 'react-router-dom'
import { Avatar } from '../Avatar'

/**
 * Highlighted coffee-brown card showing whose turn is up next.
 */
export function UpNextCard({ label, heading, description, user, groupRoute }) {
  return (
    <section
      aria-label="Up next payer"
      className="rounded-[20px] bg-[#603813] p-6 text-cream shadow-[0_8px_24px_rgba(56,34,15,0.12)] sm:px-8 sm:py-7"
    >
      <div className="flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between sm:gap-8">
        <div className="max-w-[520px]">
          <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-cream/75">
            {label}
          </p>
          <h2 className="mt-3 font-display text-[28px] leading-[1.12] tracking-[-0.04em] text-white sm:text-[32px]">
            {heading}
          </h2>
          <p className="mt-3 text-[13px] leading-[1.5] text-cream/85 sm:text-[14px]">
            {description}
          </p>

          <div className="mt-5 hidden sm:block">
            <Link
              to={groupRoute}
              className="inline-flex min-h-[44px] items-center justify-center rounded-[10px] bg-white px-6 py-2.5 text-[13px] font-semibold text-espresso transition-colors hover:bg-soft-beige focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-white"
            >
              Open Group
            </Link>
          </div>
        </div>

        <div className="flex items-center gap-3.5 sm:shrink-0">
          <Avatar src={user.avatar} name={user.name} sizeClass="h-11 w-11 sm:h-12 sm:w-12" />
          <div>
            <p className="text-[14px] font-semibold text-white">{user.name}</p>
            <p className="mt-0.5 text-[12px] text-cream/75">{user.status}</p>
          </div>
        </div>

        <Link
          to={groupRoute}
          className="inline-flex min-h-[46px] w-full items-center justify-center rounded-[10px] bg-white px-6 py-3 text-[13px] font-semibold text-espresso transition-colors hover:bg-soft-beige focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-white sm:hidden"
        >
          Open Group
        </Link>
      </div>
    </section>
  )
}
