import { describe, expect, it } from 'vitest'
import { formatApiDate, formatCurrency, mapGroupSummary, mapTransaction } from './domainMappers'

describe('domain mappers', () => {
  it('formats valid and invalid currency values predictably', () => {
    expect(formatCurrency('1250.5')).toContain('1,250.50')
    expect(formatCurrency('not-a-number')).toBe('INR not-a-number')
    expect(formatCurrency(null, 'USD')).toBe('$0.00')
  })

  it('formats API dates and uses an em dash for missing dates', () => {
    expect(formatApiDate('2025-01-15T00:00:00.000Z')).toMatch(/15 Jan 2025/)
    expect(formatApiDate('not-a-date')).toBe('—')
    expect(formatApiDate(null)).toBe('—')
  })

  it('maps group summaries including ordered rotation and payer fallbacks', () => {
    const group = mapGroupSummary({
      id: 7,
      members: [
        { user_id: 2, display_name: 'B' },
        { user_id: 1, display_name: 'A' },
      ],
      rotation: { data: { members: [{ user_id: 2, position: 2 }, { user_id: 1, position: 1 }] } },
      current_payer: { user_id: 2 },
      confirmed_payment_count: 3,
      total_recorded_spending: '400.00',
    })

    expect(group).toMatchObject({
      id: '7',
      slug: '7',
      name: 'Foody group',
      membersLabel: 'B, A',
      memberIds: ['2', '1'],
      rotationIds: ['1', '2'],
      nextName: 'Not assigned',
      paymentCount: 3,
      firstPayerId: '2',
    })
  })

  it('maps transactions with safe payer and group defaults', () => {
    expect(mapTransaction({
      id: 12,
      amount: '90',
      currency: 'INR',
      group_name: 'Dinner club',
      created_at: '2025-01-15T00:00:00.000Z',
      payer: { user_id: 4, display_name: 'Meera', profile_image: '/meera.jpg' },
    })).toMatchObject({
      id: '12',
      payerId: '4',
      title: 'Meera paid',
      group: 'Dinner club',
      avatar: null,
      payer: { id: '4', name: 'Meera', avatar: '/meera.jpg' },
    })
    expect(mapTransaction({ id: 13, amount: '10' })).toMatchObject({
      payerId: '',
      title: 'A member paid',
      group: 'Foody group',
    })
  })
})
