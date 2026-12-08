import { useState } from 'react'

/**
 * Circular user avatar with graceful initials fallback if an image fails to load.
 */
export function Avatar({ src, name, sizeClass = 'h-9 w-9', textClass = 'text-xs' }) {
  const [hasError, setHasError] = useState(false)
  const initials = name
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? '')
    .join('')

  if (!src || hasError) {
    return (
      <span
        aria-label={name}
        className={`${sizeClass} ${textClass} inline-flex shrink-0 items-center justify-center rounded-full bg-soft-beige font-semibold text-espresso`}
      >
        {initials}
      </span>
    )
  }

  return (
    <img
      src={src}
      alt={name}
      onError={() => setHasError(true)}
      className={`${sizeClass} shrink-0 rounded-full object-cover object-center`}
    />
  )
}
