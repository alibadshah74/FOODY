import { describe, expect, it } from 'vitest'
import reducer, { clearGroupSelection, setSelectedFriends, setSelectedGroupName } from './groupSelectionSlice'

describe('groupSelectionSlice', () => {
  it('stores the optional group name alongside participant selection', () => {
    let state = reducer(undefined, setSelectedFriends(['friend-2', 'friend-1', 'friend-2']))
    state = reducer(state, setSelectedGroupName('Friday Chai Circle'))

    expect(state).toEqual({
      selectedFriendIds: ['friend-2', 'friend-1'],
      selectedGroupName: 'Friday Chai Circle',
    })
  })

  it('clears the name when the group selection is discarded', () => {
    const state = reducer(
      { selectedFriendIds: ['friend-1'], selectedGroupName: 'Old name' },
      clearGroupSelection(),
    )

    expect(state).toEqual({ selectedFriendIds: [], selectedGroupName: '' })
  })
})
