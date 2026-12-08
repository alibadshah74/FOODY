export function FriendSearchEmptyState({ query, onClear }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-[18px] bg-white px-6 py-12 text-center sm:py-16">
      <h3 className="font-display text-[30px] leading-tight tracking-[-0.04em] text-espresso sm:text-[36px]">
        No matches for &ldquo;{query}&rdquo;
      </h3>
      <p className="mx-auto mt-4 max-w-[720px] text-[15px] leading-[1.45] text-muted">
        Try a different name or check the email address. A full email can help you find the right person.
      </p>
      <button
        type="button"
        onClick={onClear}
        className="mt-5 inline-flex h-11 w-full max-w-[294px] cursor-pointer items-center justify-center rounded-[10px] bg-coffee px-5 text-[13px] font-semibold text-white transition-colors hover:bg-espresso focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-coffee sm:w-auto sm:min-w-[120px]"
      >
        Clear search
      </button>
    </div>
  )
}
