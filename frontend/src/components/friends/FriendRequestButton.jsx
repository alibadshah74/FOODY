export function FriendRequestButton({ status, onSend }) {
  const isPending = status === 'pending'
  const isExisting = status === 'existing'

  return (
    <button
      type="button"
      onClick={onSend}
      disabled={isPending || isExisting}
      className={[
        'inline-flex min-h-[44px] w-full cursor-pointer items-center justify-center rounded-[12px] px-5 py-2.5 text-[13px] font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-coffee sm:w-auto',
        isPending || isExisting
          ? 'border border-[#ead8c5] bg-white text-coffee disabled:cursor-default'
          : 'bg-coffee text-white hover:bg-espresso',
      ].join(' ')}
    >
      {isExisting ? 'Friends' : isPending ? 'Request sent' : 'Send Request'}
    </button>
  )
}
