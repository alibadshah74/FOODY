import { useEffect } from 'react'

/**
 * Confirmation modal before removing a friend from the user's mock circle.
 */
export function RemoveFriendDialog({ friend, onCancel, onConfirm }) {
  useEffect(() => {
    if (!friend) return undefined

    function handleKeyDown(event) {
      if (event.key === 'Escape') onCancel()
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [friend, onCancel])

  if (!friend) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#38220f]/45 px-4 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="remove-friend-title"
      onClick={onCancel}
    >
      <div
        className="w-full max-w-[400px] rounded-[18px] border border-[#e7d8c6] bg-white p-6 shadow-[0_18px_40px_rgba(56,34,15,0.18)]"
        onClick={(event) => event.stopPropagation()}
      >
        <h2 id="remove-friend-title" className="font-display text-[24px] leading-tight tracking-[-0.03em] text-espresso">
          Remove {friend.name}?
        </h2>
        <p className="mt-2.5 text-[13px] leading-[1.55] text-muted">
          They will be removed from your friends list. Your past shared group history will remain unchanged.
        </p>

        <div className="mt-6 flex items-center justify-end gap-3">
          <button
            type="button"
            onClick={onCancel}
            className="inline-flex min-h-[42px] cursor-pointer items-center justify-center rounded-[10px] border border-[#e7d8c6] bg-white px-5 py-2 text-[13px] font-semibold text-espresso transition-colors hover:bg-cream focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-coffee"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={() => onConfirm(friend.id)}
            className="inline-flex min-h-[42px] cursor-pointer items-center justify-center rounded-[10px] bg-[#603813] px-5 py-2 text-[13px] font-semibold text-white transition-colors hover:bg-espresso focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-coffee"
          >
            Remove
          </button>
        </div>
      </div>
    </div>
  )
}
