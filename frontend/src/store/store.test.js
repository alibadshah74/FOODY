import { afterEach, describe, expect, it } from 'vitest'
import { clearDashboard, setDashboard } from './dashboardSlice'
import { clearFriends, removeFriendFromState, setAcceptedFriends } from './friendsSlice'
import { store } from './store'

async function flushListeners() {
  await new Promise((resolve) => setTimeout(resolve, 0))
}

afterEach(() => {
  store.dispatch(clearDashboard())
  store.dispatch(clearFriends())
})

describe('store friendship count synchronization', () => {
  it('updates the cached dashboard count from accepted friends and removals', async () => {
    store.dispatch(setDashboard({ stats: { friends_count: 0 } }))
    store.dispatch(setAcceptedFriends({
      count: 3,
      results: [
        { friendshipId: 'friendship-1' },
        { friendshipId: 'friendship-2' },
      ],
    }))
    await flushListeners()
    expect(store.getState().dashboard.data.stats.friends_count).toBe(3)

    store.dispatch(removeFriendFromState('friendship-1'))
    await flushListeners()
    expect(store.getState().dashboard.data.stats.friends_count).toBe(2)
    expect(store.getState().friendsDirectory.acceptedPage.count).toBe(2)
  })
})
