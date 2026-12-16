import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

const { axiosGet, axiosPost, axiosPatch, axiosDelete, requestHandlers, responseHandlers, axiosClient } = vi.hoisted(() => {
  const requestHandlers = []
  const responseHandlers = []
  const axiosClient = vi.fn()
  axiosClient.get = vi.fn()
  axiosClient.post = vi.fn()
  axiosClient.patch = vi.fn()
  axiosClient.delete = vi.fn()
  axiosClient.interceptors = {
    request: { use: vi.fn((fulfilled) => requestHandlers.push(fulfilled)) },
    response: { use: vi.fn((fulfilled, rejected) => responseHandlers.push({ fulfilled, rejected })) },
  }
  return {
    axiosGet: axiosClient.get,
    axiosPost: axiosClient.post,
    axiosPatch: axiosClient.patch,
    axiosDelete: axiosClient.delete,
    requestHandlers,
    responseHandlers,
    axiosClient,
  }
})

vi.mock('axios', () => ({
  default: { create: vi.fn(() => axiosClient) },
}))

describe('API client and error handling', () => {
  let api

  beforeAll(async () => {
    vi.resetModules()
    api = await vi.importActual('./api')
  })

  beforeEach(() => {
    api.clearCsrfToken()
    axiosGet.mockReset()
    axiosPost.mockReset()
    axiosPatch.mockReset()
    axiosDelete.mockReset()
    axiosGet.mockResolvedValue({ data: { data: { ok: true } } })
    axiosPost.mockResolvedValue({ data: { data: { ok: true } } })
    axiosPatch.mockResolvedValue({ data: { data: { ok: true } } })
    axiosDelete.mockResolvedValue({ data: { data: { ok: true } } })
  })

  afterEach(() => {
    document.cookie = 'csrftoken=; Max-Age=0; path=/'
  })

  it('configures a credentialed API client with request and response middleware', () => {
    expect(api.apiClient).toBeDefined()
    expect(requestHandlers).toHaveLength(1)
    expect(responseHandlers).toHaveLength(1)
  })

  it('normalizes successful envelope responses', () => {
    expect(api.unwrapApiResponse({ data: { data: { id: 'user-1' } } })).toEqual({ id: 'user-1' })
    expect(api.unwrapApiResponse({ data: { id: 'raw' } })).toEqual({ id: 'raw' })
    expect(api.unwrapApiResponse(undefined)).toBeUndefined()
  })

  it('bootstraps CSRF once when concurrent unsafe requests need a token', async () => {
    axiosGet.mockResolvedValue({ data: { data: { csrf_token: 'csrf-123' } } })

    const values = await Promise.all([api.bootstrapCsrf(), api.bootstrapCsrf()])

    expect(values).toEqual(['csrf-123', 'csrf-123'])
    expect(axiosGet).toHaveBeenCalledTimes(1)
    expect(axiosGet).toHaveBeenCalledWith('accounts/csrf/', { skipCsrf: true, skipAuthRefresh: true })
    expect(await requestHandlers[0]({ method: 'POST', url: 'accounts/profile/', headers: {} })).toMatchObject({
      headers: { 'X-CSRFToken': 'csrf-123' },
    })
  })

  it('skips CSRF bootstrap for safe and explicitly skipped requests', async () => {
    await requestHandlers[0]({ method: 'GET', url: 'accounts/profile/' })
    await requestHandlers[0]({ method: 'POST', url: 'accounts/logout/', skipCsrf: true })
    await requestHandlers[0]({ method: 'POST', url: 'accounts/csrf/' })
    expect(axiosGet).not.toHaveBeenCalled()
  })

  it('retries safe requests after a 401 and does not replay unsafe mutations', async () => {
    axiosPost.mockResolvedValue({ data: { data: { refreshed: true } } })
    const rejected = responseHandlers[0].rejected
    const safeRequest = { method: 'GET', url: 'dashboard/' }
    axiosClient.mockResolvedValue({ data: { data: { ok: true } } })
    await expect(rejected({ response: { status: 401 }, config: safeRequest })).resolves.toEqual({ data: { data: { ok: true } } })
    expect(axiosPost).toHaveBeenCalledWith('accounts/refresh/', null, { skipAuthRefresh: true })
    expect(axiosClient).toHaveBeenCalledWith(expect.objectContaining({ _authRetry: true }))

    const unsafeRequest = { method: 'POST', url: 'groups/1/sessions/' }
    await expect(rejected({ response: { status: 401 }, config: unsafeRequest })).rejects.toMatchObject({ response: { status: 401 } })
    expect(axiosClient).toHaveBeenCalledTimes(1)
  })

  it('refreshes an expired verify request so a browser restart can restore the session', async () => {
    axiosPost.mockResolvedValue({ data: { data: { refreshed: true } } })
    axiosClient.mockResolvedValue({ data: { data: { user: true } } })

    await expect(responseHandlers[0].rejected({
      response: { status: 401 },
      config: { method: 'GET', url: 'accounts/verify/' },
    })).resolves.toEqual({ data: { data: { user: true } } })

    expect(axiosPost).toHaveBeenCalledWith('accounts/refresh/', null, { skipAuthRefresh: true })
    expect(axiosClient).toHaveBeenCalledWith(expect.objectContaining({ _authRetry: true }))
  })

  it('shares one refresh request across concurrent expired requests', async () => {
    let resolveRefresh
    axiosPost.mockReturnValue(new Promise((resolve) => { resolveRefresh = resolve }))
    axiosClient.mockResolvedValue({ data: { data: { ok: true } } })

    const first = responseHandlers[0].rejected({
      response: { status: 401 },
      config: { method: 'GET', url: 'dashboard/' },
    })
    const second = responseHandlers[0].rejected({
      response: { status: 401 },
      config: { method: 'GET', url: 'friends/' },
    })
    resolveRefresh({ data: { data: { refreshed: true } } })

    await expect(Promise.all([first, second])).resolves.toHaveLength(2)
    expect(axiosPost).toHaveBeenCalledTimes(1)
  })

  it('notifies the application when refresh remains unauthorized', async () => {
    const onExpired = vi.fn()
    const removeHandler = api.setSessionExpiredHandler(onExpired)
    axiosPost.mockRejectedValue({ response: { status: 401 }, config: { url: 'accounts/refresh/' } })

    await expect(responseHandlers[0].rejected({
      response: { status: 401 },
      config: { method: 'GET', url: 'dashboard/' },
    })).rejects.toMatchObject({ response: { status: 401 } })
    expect(onExpired).toHaveBeenCalledTimes(1)

    await expect(responseHandlers[0].rejected({
      response: { status: 401 },
      config: { method: 'POST', url: 'accounts/login/' },
    })).rejects.toMatchObject({ response: { status: 401 } })
    expect(onExpired).toHaveBeenCalledTimes(1)
    removeHandler()
  })

  it('normalizes connection, field-level, and fallback API errors', () => {
    expect(api.getApiError(new Error('offline'))).toEqual({
      message: 'Unable to reach Foody. Check your connection and try again.',
      fields: {},
    })
    expect(api.getApiError({
      response: {
        status: 400,
        data: { error: { message: 'Validation failed', details: { email: ['Invalid email'], password: 'Too short' } } },
      },
    })).toEqual({
      message: 'Validation failed',
      fields: { email: 'Invalid email', password: 'Too short' },
      status: 400,
    })
    expect(api.getApiError({ response: { status: 500, data: {} } }, 'Try later')).toMatchObject({
      message: 'Try later',
      fields: {},
      status: 500,
    })
  })

  it('passes FormData without forcing a JSON content type', async () => {
    const payload = new FormData()
    axiosPatch.mockResolvedValue({ data: { data: { saved: true } } })

    await api.authApi.updateProfile(payload, { headers: { 'X-Test': 'yes' } })

    expect(axiosPatch).toHaveBeenCalledWith('accounts/profile/', payload, {
      headers: { 'X-Test': 'yes', 'Content-Type': undefined },
    })
  })

  it('maps the authenticated, friendship, dashboard, and group API calls', async () => {
    const userResponse = { data: { data: { id: '1', name: 'Meera' } } }
    const friendsPage = { data: { data: { count: 0, results: [] } } }
    await api.authApi.register({ email: 'a@example.com' })
    axiosPost.mockResolvedValueOnce(userResponse)
    await api.authApi.login({ email: 'a@example.com' })
    await api.authApi.logout()
    axiosGet.mockResolvedValueOnce(userResponse).mockResolvedValueOnce(userResponse)
    await api.authApi.verify()
    await api.authApi.profile()
    await api.authApi.changePassword({ old_password: 'a', new_password: 'b' })
    await api.authApi.forgotPassword({ email: 'a@example.com' })
    await api.authApi.resetPassword({ token: 't' })

    await api.friendsApi.searchUsers('me', { params: { page: 2 } })
    axiosGet.mockResolvedValueOnce(friendsPage)
    await api.friendsApi.listFriends({ page: 1 })
    await api.friendsApi.listRequests('incoming', { page: 1 })
    axiosGet.mockResolvedValueOnce(friendsPage)
    await api.friendsApi.page('/api/v1/friends/?page=2')
    await api.friendsApi.sendRequest('2')
    await api.friendsApi.acceptRequest('3')
    await api.friendsApi.rejectRequest('4')
    await api.friendsApi.removeFriend('5')
    axiosGet.mockResolvedValueOnce({ data: { data: {
      stats: { friends_count: 0, active_groups: 0, total_confirmed_payments: 0, total_groups: 0 },
      groups: [], recent_transactions: [],
    } } })
    await api.dashboardApi.get()

    await api.groupsApi.list({ page: 1 })
    await api.groupsApi.resolve(['1', '2'], { create: true, headers: { 'X-Test': 'yes' } })
    await api.groupsApi.resolve(['1', '2'], undefined, { groupName: ' Friday Chai Circle ', signal: 'test-signal' })
    await api.groupsApi.resolve(['1', '2'])
    await api.groupsApi.details('7', { skipAuthRefresh: true })
    await api.groupsApi.rotation('7')
    await api.groupsApi.history('7', { page: 2 })
    await api.groupsApi.page('/api/v1/groups/?page=2')
    await api.groupsApi.confirmPayment('7', { amount: '100' })

    expect(axiosPost).toHaveBeenCalledWith('accounts/logout/', null, { skipAuthRefresh: true })
    expect(axiosGet).toHaveBeenCalledWith('users/search/', expect.objectContaining({
      params: { q: 'me', page_size: 50, page: 2 },
    }))
    expect(axiosPost).toHaveBeenCalledWith('groups/resolve/', {
      participant_ids: ['1', '2'],
      create: true,
    }, { headers: { 'X-Test': 'yes' } })
    expect(axiosPost).toHaveBeenCalledWith('groups/resolve/', {
      participant_ids: ['1', '2'],
      name: 'Friday Chai Circle',
    }, { signal: 'test-signal' })
    expect(axiosPost).toHaveBeenCalledWith('groups/resolve/', { participant_ids: ['1', '2'] }, {})
    expect(axiosPost).toHaveBeenCalledWith('groups/7/sessions/', { amount: '100' })
  })
})
