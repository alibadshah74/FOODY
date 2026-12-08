import ishaAvatar from '../assets/avatars/isha.jpg'
import meeraAvatar from '../assets/avatars/meera.jpg'

export const friendSearchUsers = [
  {
    id: 'ananya-rao',
    name: 'Ananya Rao',
    email: 'ananya.rao@example.com',
    avatar: ishaAvatar,
    initialStatus: 'available',
  },
  {
    id: 'ananya-shah',
    name: 'Ananya Shah',
    email: 'ananya.shah@example.com',
    avatar: meeraAvatar,
    initialStatus: 'pending',
  },
]

/**
 * Local stand-in for the friend directory endpoint. The delay keeps the
 * loading state observable while the AbortSignal prevents old searches from
 * resolving after a newer query has started.
 */
export function searchFriendUsers(query, { signal } = {}) {
  return new Promise((resolve, reject) => {
    const normalizedQuery = query.trim().toLowerCase()

    if (signal?.aborted) {
      reject(new DOMException('Search was cancelled', 'AbortError'))
      return
    }

    const finish = () => {
      if (signal?.aborted) return

      if (normalizedQuery === 'error') {
        reject(new Error('We could not search for people right now.'))
        return
      }

      resolve(
        friendSearchUsers.filter(
          (user) =>
            user.name.toLowerCase().includes(normalizedQuery) ||
            user.email.toLowerCase().includes(normalizedQuery),
        ),
      )
    }

    const timeoutId = window.setTimeout(finish, 550)
    signal?.addEventListener('abort', () => window.clearTimeout(timeoutId), { once: true })
  })
}
