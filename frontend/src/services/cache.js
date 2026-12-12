export const DEFAULT_CACHE_TTL_MS = 30_000

export function isFresh(loadedAt, ttl = DEFAULT_CACHE_TTL_MS) {
  return Boolean(loadedAt) && Date.now() - loadedAt < ttl
}
