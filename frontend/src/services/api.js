import axios from 'axios'

const SAFE_METHODS = new Set(['get', 'head', 'options'])
const CSRF_ENDPOINT = 'accounts/csrf/'
const REFRESH_ENDPOINT = 'accounts/refresh/'
const SESSION_ENDPOINTS = new Set([
  'accounts/login/',
  'accounts/register/',
  'accounts/password/forgot/',
  'accounts/password/reset/',
])

function normalizeBaseUrl(value) {
  const baseUrl = (value || getDefaultApiBaseUrl()).trim().replace(/\/+$/, '')
  return baseUrl.endsWith('/v1') ? `${baseUrl}/` : `${baseUrl}/v1/`
}

function getDefaultApiBaseUrl() {
  // Browser requests stay on the frontend origin in every environment. Vite
  // proxies this path locally and Vercel proxies it in production.
  return '/api/v1/'
}

export const apiClient = axios.create({
  baseURL: normalizeBaseUrl(import.meta.env.VITE_API_BASE_URL),
  withCredentials: true,
  timeout: Number(import.meta.env.VITE_API_TIMEOUT_MS) || 15000,
  headers: {
    'Content-Type': 'application/json',
  },
})

let csrfToken = null
let csrfBootstrapPromise = null
let refreshPromise = null
let sessionExpiredHandler = null
let sessionExpiredNotified = false
const inFlightGetRequests = new Map()

class InvalidApiResponse extends Error {}

function requireUser(user) {
  if (!user?.id || typeof user.name !== 'string') {
    throw new InvalidApiResponse('Foody returned an incomplete user profile.')
  }
  return user
}

function requireFriendsPage(page) {
  if (!Number.isSafeInteger(page?.count) || page.count < 0 || !Array.isArray(page.results)) {
    throw new InvalidApiResponse('Foody returned an incomplete friends list.')
  }
  return page
}

function requireDashboard(data) {
  const stats = data?.stats
  const counts = ['friends_count', 'active_groups', 'total_confirmed_payments', 'total_groups']
  if (!stats || !counts.every((key) => Number.isSafeInteger(stats[key]) && stats[key] >= 0)
    || !Array.isArray(data.groups) || !Array.isArray(data.recent_transactions)) {
    throw new InvalidApiResponse('Foody returned incomplete dashboard statistics. Please try again.')
  }
  return data
}

function getCookie(name) {
  if (typeof document === 'undefined') return null
  const prefix = `${name}=`
  const cookie = document.cookie.split('; ').find((item) => item.startsWith(prefix))
  return cookie ? decodeURIComponent(cookie.slice(prefix.length)) : null
}

function isCsrfRequest(config) {
  return config.url?.replace(/^\//, '') === CSRF_ENDPOINT
}

function isSessionEndpoint(config) {
  const url = config.url?.replace(/^\//, '') ?? ''
  return SESSION_ENDPOINTS.has(url) || url === REFRESH_ENDPOINT
}

function getResponseCsrfToken(response) {
  return response.data?.data?.csrf_token || getCookie('csrftoken') || null
}

export function clearCsrfToken() {
  csrfToken = null
}

function serializeParams(params = {}) {
  return Object.keys(params)
    .sort()
    .map((key) => `${key}=${String(params[key])}`)
    .join('&')
}

function dedupedGet(key, request) {
  const existing = inFlightGetRequests.get(key)
  if (existing) return existing
  const promise = request().finally(() => {
    if (inFlightGetRequests.get(key) === promise) inFlightGetRequests.delete(key)
  })
  inFlightGetRequests.set(key, promise)
  return promise
}

function getJson(url, config = {}, key = `${url}?${serializeParams(config.params)}`) {
  return dedupedGet(key, () => apiClient.get(url, config)).then(unwrapApiResponse)
}

export async function bootstrapCsrf() {
  if (csrfToken) return csrfToken
  if (!csrfBootstrapPromise) {
    csrfBootstrapPromise = apiClient
      .get(CSRF_ENDPOINT, { skipCsrf: true, skipAuthRefresh: true })
      .then((response) => {
        csrfToken = getResponseCsrfToken(response)
        return csrfToken
      })
      .finally(() => {
        csrfBootstrapPromise = null
      })
  }
  return csrfBootstrapPromise
}

export function setSessionExpiredHandler(handler) {
  sessionExpiredHandler = handler
  return () => {
    if (sessionExpiredHandler === handler) sessionExpiredHandler = null
  }
}

function notifySessionExpired() {
  if (sessionExpiredNotified) return
  sessionExpiredNotified = true
  clearCsrfToken()
  sessionExpiredHandler?.()
}

async function refreshSession() {
  if (!refreshPromise) {
    refreshPromise = apiClient
      .post(REFRESH_ENDPOINT, null, { skipAuthRefresh: true })
      .then((response) => {
        sessionExpiredNotified = false
        return response
      })
      .finally(() => {
        refreshPromise = null
      })
  }
  return refreshPromise
}

apiClient.interceptors.request.use(async (config) => {
  const method = (config.method || 'get').toLowerCase()
  if (!config.skipCsrf && !SAFE_METHODS.has(method) && !isCsrfRequest(config)) {
    const token = await bootstrapCsrf()
    if (token) {
      config.headers = config.headers || {}
      config.headers['X-CSRFToken'] = token
    }
  }
  return config
})

apiClient.interceptors.response.use(
  (response) => {
    if (response.status !== 204) {
      const contentType = response.headers?.['content-type'] ?? ''
      if (!/^application\/json(?:\s*;|$)/i.test(contentType)
        || response.data?.success !== true || !Object.hasOwn(response.data, 'data')) {
        throw new InvalidApiResponse('The Foody API returned an unexpected response. Please try again.')
      }
    }
    const url = response.config?.url?.replace(/^\//, '')
    if (url === 'accounts/login/' || url === REFRESH_ENDPOINT) {
      sessionExpiredNotified = false
    }
    return response
  },
  async (error) => {
    const originalRequest = error.config
    const status = error.response?.status

    if (
      status === 401 &&
      originalRequest &&
      !originalRequest._authRetry &&
      !originalRequest.skipAuthRefresh &&
      !isSessionEndpoint(originalRequest)
    ) {
      originalRequest._authRetry = true
      try {
        await refreshSession()
        if (SAFE_METHODS.has((originalRequest.method || 'get').toLowerCase())) {
          return apiClient(originalRequest)
        }
        // Refresh the cookie for the next explicit attempt, but never replay
        // an unsafe mutation automatically (payment, profile, logout, etc.).
        throw error
      } catch (refreshError) {
        if (refreshError === error) throw refreshError
        notifySessionExpired()
        throw refreshError
      }
    }

    if (status === 401 && originalRequest?.url?.replace(/^\//, '') === REFRESH_ENDPOINT) {
      notifySessionExpired()
    }

    throw error
  },
)

export function unwrapApiResponse(response) {
  return response?.data?.data ?? response?.data
}

export function getApiError(error, fallback = 'Something went wrong. Please try again.') {
  if (error instanceof InvalidApiResponse) return { message: error.message, fields: {} }
  if (!error?.response) {
    return { message: 'Unable to reach Foody. Check your connection and try again.', fields: {} }
  }

  const payload = error.response.data
  const details = payload?.error?.details
  const fields = details && typeof details === 'object' && !Array.isArray(details)
    ? Object.fromEntries(
        Object.entries(details).map(([key, value]) => [
          key,
          Array.isArray(value) ? value.join(' ') : String(value),
        ]),
      )
    : {}
  return {
    message: payload?.error?.message || fallback,
    fields,
    status: error.response.status,
  }
}

export const authApi = {
  register: (payload) => apiClient.post('accounts/register/', payload).then(unwrapApiResponse),
  login: (payload) => apiClient.post('accounts/login/', payload).then(unwrapApiResponse).then(requireUser),
  logout: () => apiClient.post('accounts/logout/', null, { skipAuthRefresh: true }).then(unwrapApiResponse),
  verify: () => getJson('accounts/verify/', {}, 'accounts/verify/').then(requireUser),
  profile: () => getJson('accounts/profile/', {}, 'accounts/profile/').then(requireUser),
  updateProfile: (payload, config = {}) => apiClient.patch(
    'accounts/profile/',
    payload,
    typeof FormData !== 'undefined' && payload instanceof FormData
      ? { ...config, headers: { ...config.headers, 'Content-Type': undefined } }
      : config,
  ).then(unwrapApiResponse),
  changePassword: (payload) => apiClient.post('accounts/password/change/', payload).then(unwrapApiResponse),
  forgotPassword: (payload) => apiClient.post('accounts/password/forgot/', payload).then(unwrapApiResponse),
  resetPassword: (payload) => apiClient.post('accounts/password/reset/', payload).then(unwrapApiResponse),
}

export const friendsApi = {
  searchUsers: (query, config = {}) => getJson('users/search/', {
    ...config,
    params: { q: query, page_size: 50, ...config.params },
  }, `users/search/?${query}&${serializeParams(config.params)}`),
  listFriends: (params = {}) => getJson('friends/', { params }).then(requireFriendsPage),
  listRequests: (direction, params = {}) => getJson('friend-requests/', {
    params: { direction, ...params },
  }),
  page: (url) => getJson(url, {}, url).then(requireFriendsPage),
  sendRequest: (receiverId) => apiClient.post('friend-requests/', { receiver_id: receiverId }).then(unwrapApiResponse),
  acceptRequest: (requestId) => apiClient.post(`friend-requests/${requestId}/accept/`).then(unwrapApiResponse),
  rejectRequest: (requestId) => apiClient.post(`friend-requests/${requestId}/reject/`).then(unwrapApiResponse),
  removeFriend: (friendshipId) => apiClient.delete(`friends/${friendshipId}/`).then(unwrapApiResponse),
}

export const dashboardApi = {
  get: () => getJson('dashboard/', {}, 'dashboard/').then(requireDashboard),
}

export const groupsApi = {
  list: (params = {}) => getJson('groups/', { params }),
  resolve: (participantIds, options, config = {}) => {
    // Accept the former (firstPayerId, config) call shape during rollout, but
    // never forward the caller-supplied payer to the backend.
    const legacyCall = typeof options === 'string' || options == null
    const normalizedOptions = legacyCall ? config : options
    const { groupName, create = false, ...requestConfig } = normalizedOptions ?? {}
    return apiClient.post('groups/resolve/', {
      participant_ids: participantIds,
      ...(create ? { create: true } : {}),
      ...(groupName?.trim() ? { name: groupName.trim() } : {}),
    }, requestConfig).then(unwrapApiResponse)
  },
  details: (groupId, config = {}) => config.signal
    ? apiClient.get(`groups/${groupId}/`, config).then(unwrapApiResponse)
    : getJson(`groups/${groupId}/`, config, `groups/${groupId}/`),
  rotation: (groupId) => getJson(`groups/${groupId}/rotation/`, {}, `groups/${groupId}/rotation/`),
  history: (groupId, params = {}) => getJson(`groups/${groupId}/sessions/`, { params }),
  page: (url) => getJson(url, {}, url),
  confirmPayment: (groupId, payload) => apiClient.post(`groups/${groupId}/sessions/`, payload).then(unwrapApiResponse),
}
