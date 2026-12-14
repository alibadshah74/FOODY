import { useEffect, useState } from 'react'
import { apiClient } from '../services/api'

function normalizeAvatarName(value) {
  if (typeof value === 'string') {
    return value.trim() || 'Foody member'
  }
  if (typeof value === 'number' || typeof value === 'bigint') {
    return String(value)
  }
  if (Array.isArray(value)) {
    const parts = value
      .map((item) => normalizeAvatarName(item))
      .filter((item) => item !== 'Foody member')
    return parts.join(' ').trim() || 'Foody member'
  }
  if (value && typeof value === 'object') {
    return normalizeAvatarName(value.display_name ?? value.name ?? value.full_name)
  }
  return 'Foody member'
}

function resolveAvatarSource(value) {
  if (typeof value !== 'string' || !value.trim()) return null
  const source = value.trim()
  try {
    return new URL(source, apiClient.defaults.baseURL).toString()
  } catch {
    return source
  }
}

/**
 * Circular user avatar with graceful initials fallback if an image fails to load.
 */
export function Avatar({ src, name, sizeClass = 'h-9 w-9', textClass = 'text-xs' }) {
  const [hasError, setHasError] = useState(false)
  useEffect(() => {
    setHasError(false)
  }, [src])

  const safeName = normalizeAvatarName(name)
  const safeSrc = resolveAvatarSource(src)
  const initials = safeName
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? '')
    .join('')

  if (!safeSrc || hasError) {
    return (
      <span
        aria-label={safeName}
        className={`${sizeClass} ${textClass} inline-flex shrink-0 items-center justify-center rounded-full bg-soft-beige font-semibold text-espresso`}
      >
        {initials}
      </span>
    )
  }

  return (
    <img
      src={safeSrc}
      alt={safeName}
      onError={() => setHasError(true)}
      className={`${sizeClass} shrink-0 rounded-full object-cover object-center`}
    />
  )
}
