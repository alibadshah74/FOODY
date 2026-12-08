export function FriendSearchInput({ value, onChange, onClear, inputRef }) {
  return (
    <div className="relative">
      <label htmlFor="friend-search" className="sr-only">
        Search Foody by name or email
      </label>
      <input
        id="friend-search"
        ref={inputRef}
        type="search"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder="Search by name or email"
        className="block h-[53px] w-full rounded-[12px] border border-coffee bg-white px-4 pr-20 text-[14px] text-espresso outline-none transition-shadow placeholder:text-muted focus:ring-3 focus:ring-coffee/12"
      />
      {value && (
        <button
          type="button"
          onClick={onClear}
          className="absolute right-4 top-1/2 inline-flex -translate-y-1/2 cursor-pointer items-center gap-1 text-[12px] font-semibold text-coffee transition-colors hover:text-espresso focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-coffee"
        >
          <span>Clear</span>
        </button>
      )}
    </div>
  )
}
