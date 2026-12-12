export function formatCurrency(amount, currency = 'INR') {
  const value = Number(amount)
  if (!Number.isFinite(value)) return `${currency} ${amount ?? '0.00'}`
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency, maximumFractionDigits: 2 }).format(value)
}

export function formatApiDate(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }).format(date)
}

export function mapGroupSummary(group) {
  const members = group.members ?? []
  const rotationMembers = [...(group.rotation?.data?.members ?? [])].sort((a, b) => a.position - b.position)
  const nextPayer = group.next_payer
  return {
    ...group,
    id: String(group.id),
    slug: String(group.id),
    name: group.name || 'Foody group',
    membersLabel: members.map((member) => member.display_name).join(', '),
    memberIds: members.map((member) => String(member.user_id)),
    rotationIds: rotationMembers.map((member) => String(member.user_id)),
    nextName: nextPayer?.display_name ?? 'Not assigned',
    nextDisplay: nextPayer?.display_name ?? 'Not assigned',
    nextAvatar: nextPayer?.profile_image ?? null,
    paymentCount: group.confirmed_payment_count ?? 0,
    paymentAmount: group.total_recorded_spending ?? '0.00',
    firstPayerId: group.current_payer?.user_id ? String(group.current_payer.user_id) : null,
  }
}

export function mapTransaction(transaction) {
  const payer = transaction.payer ?? {}
  return {
    ...transaction,
    id: String(transaction.id),
    payerId: String(payer.user_id ?? ''),
    payer: {
      id: String(payer.user_id ?? ''),
      name: payer.display_name ?? 'Unknown member',
      avatar: payer.profile_image ?? null,
    },
    title: `${payer.display_name ?? 'A member'} paid`,
    group: transaction.group_name ?? 'Foody group',
    avatar: null,
    amount: formatCurrency(transaction.amount, transaction.currency),
    date: formatApiDate(transaction.created_at),
  }
}
