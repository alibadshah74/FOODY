export function FriendSearchLoadingState({ query }) {
  return (
    <section aria-labelledby="friend-search-status-heading" className="mt-7" aria-busy="true">
      <h2
        id="friend-search-status-heading"
        className="font-display text-[25px] leading-tight tracking-[-0.04em] text-espresso sm:text-[26px]"
      >
        Searching for &ldquo;{query}&rdquo;...
      </h2>

      <div className="mt-6 flex items-center gap-3 text-[13px] text-muted" role="status">
        <span className="foody-loading-spinner" aria-hidden="true" />
        <span>Finding people on Foody</span>
      </div>

      <div className="mt-7 space-y-7" aria-hidden="true">
        {[1, 2, 3].map((skeleton) => (
          <div
            key={skeleton}
            className="flex h-24 items-center gap-5 rounded-[18px] bg-white px-6"
          >
            <span className="foody-skeleton h-12 w-12 shrink-0 rounded-full bg-soft-beige" />
            <span className="flex min-w-0 flex-col gap-2.5">
              <span className="foody-skeleton h-3 w-[140px] rounded-full bg-soft-beige sm:w-[220px]" />
              <span className="foody-skeleton h-3 w-[110px] rounded-full bg-soft-beige sm:w-[180px]" />
            </span>
          </div>
        ))}
      </div>
    </section>
  )
}
