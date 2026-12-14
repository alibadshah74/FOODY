import { configureStore } from '@reduxjs/toolkit'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { Provider } from 'react-redux'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { apiClient, authApi, friendsApi } from '../services/api'
import authReducer, { authenticationSucceeded } from '../store/authSlice'
import dashboardReducer from '../store/dashboardSlice'
import { DashboardPage } from './DashboardPage'

// This integration suite exercises Axios itself, including in shared-worker runs.
vi.hoisted(() => vi.resetModules())
vi.unmock('axios')
vi.unmock('../services/api')

const originalAdapter = apiClient.defaults.adapter
afterEach(() => { apiClient.defaults.adapter = originalAdapter })

const html = { status: 200, headers: { 'content-type': 'text/html' }, data: '<!doctype html><div id="root"></div>' }
function json(payload) {
  return { status: 200, headers: { 'content-type': 'application/json' }, data: { success: true, data: payload } }
}

function populatedDashboard(count) {
  return json({
    stats: { friends_count: count, total_groups: 0, active_groups: 0, total_confirmed_payments: 0,
      total_recorded_spending: '0.00', total_personally_paid: '0.00', currency: 'INR' },
    groups: [], recent_transactions: [],
  })
}

it.each([
  ['SPA HTML', html, 3],
  ['missing stats', json({}), 0],
  ['missing count', json({ stats: {}, groups: [], recent_transactions: [] }), 2],
])('recovers from %s and shows the server count on retry', async (_, invalid, count) => {
  apiClient.defaults.adapter = vi.fn().mockResolvedValueOnce(invalid).mockResolvedValueOnce(populatedDashboard(count))
  const store = configureStore({ reducer: { dashboard: dashboardReducer, auth: authReducer } })
  store.dispatch(authenticationSucceeded({ id: '1', name: 'Meera' }))
  render(<Provider store={store}><MemoryRouter><DashboardPage /></MemoryRouter></Provider>)

  expect(screen.getByRole('status', { name: /loading dashboard/i })).toBeInTheDocument()
  expect(await screen.findByRole('alert')).toHaveTextContent('Dashboard unavailable')
  expect(store.getState().dashboard.data).toBeNull()
  expect(screen.queryByText('Total Friends')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
  const label = await screen.findByText('Total Friends')
  expect(within(label.closest('article')).getByText(String(count))).toBeInTheDocument()
  expect(screen.getByText(/No groups yet/)).toBeInTheDocument()
})

it('rejects the SPA shell during session restoration, profile and friends requests', async () => {
  apiClient.defaults.adapter = vi.fn().mockResolvedValue(html)
  for (const read of [authApi.verify, authApi.profile, friendsApi.listFriends]) {
    await expect(read()).rejects.toThrow(/unexpected response/)
  }
})

it('rejects a successful envelope without the expected user or pagination count', async () => {
  apiClient.defaults.adapter = vi.fn().mockResolvedValue(json({ results: [] }))
  await expect(authApi.verify()).rejects.toThrow(/incomplete user profile/)
  await expect(friendsApi.listFriends()).rejects.toThrow(/incomplete friends list/)
})
