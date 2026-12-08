import { createSlice } from '@reduxjs/toolkit'
import { activeGroups } from '../data/dashboardData'
import { getParticipantSetKey } from './groupSelectionSlice'

export function formatPaymentAmount(value) {
  return `₹${Number(value).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`
}

function normalizeGroup(group) {
  const memberIds = group.memberIds ?? []
  const rotationIds = group.rotationIds ?? memberIds

  return {
    ...group,
    memberIds,
    rotationIds,
    participantSetKey: getParticipantSetKey(memberIds.filter((id) => id !== 'aarav')),
    firstPayerId: rotationIds[0] ?? null,
    createdFromPreview: false,
  }
}

const initialState = {
  groups: activeGroups.map(normalizeGroup),
}

const groupSlice = createSlice({
  name: 'groups',
  initialState,
  reducers: {
    createGroup(state, action) {
      const group = action.payload
      const alreadyExists = state.groups.some(
        (existingGroup) => existingGroup.participantSetKey === group.participantSetKey,
      )

      if (alreadyExists) return

      state.groups.push({
        ...group,
        createdFromPreview: true,
      })
    },
    confirmPayment(state, action) {
      const { groupId, expectedPayerId, nextPayer, paymentAmount, paymentDate, paymentId } = action.payload
      const group = state.groups.find((item) => item.id === groupId)
      if (!group) return

      const numericAmount = Number(paymentAmount)
      if (!Number.isFinite(numericAmount) || numericAmount <= 0 || !paymentDate) return

      const rotationIds = group.rotationIds ?? []
      const currentPayerId = group.firstPayerId ?? rotationIds[0]
      if (rotationIds.length < 2 || currentPayerId !== expectedPayerId || !nextPayer) return

      const currentIndex = rotationIds.indexOf(currentPayerId)
      if (currentIndex < 0) return

      const paymentHistory = group.paymentHistory ?? []
      group.paymentHistory = [
        ...paymentHistory,
        {
          id: paymentId ?? `${group.id}-payment-${paymentHistory.length + 1}`,
          payerId: currentPayerId,
          date: paymentDate,
          amount: formatPaymentAmount(numericAmount),
          status: 'confirmed',
        },
      ]
      group.paymentCount = (group.paymentCount ?? paymentHistory.length) + 1
      group.lastPayerId = currentPayerId
      group.lastPaymentDate = paymentDate

      group.rotationIds = [
        ...rotationIds.slice(currentIndex + 1),
        ...rotationIds.slice(0, currentIndex + 1),
      ]
      group.firstPayerId = group.rotationIds[0]
      group.nextName = nextPayer.name
      group.nextDisplay = nextPayer.id === 'aarav' ? 'Aarav (you)' : nextPayer.name.split(' ')[0]
      group.nextAvatar = nextPayer.avatar
    },
  },
})

export function getGroupIdForParticipantSet(participantSetKey) {
  return `group-${participantSetKey.replaceAll('|', '-')}`
}

export const { confirmPayment, createGroup } = groupSlice.actions
export default groupSlice.reducer
