import axios from 'axios'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import api, { API_BASE_URL } from './api'
import { authService } from './authService'

const originalAdapter = api.defaults.adapter

// Answers 401 unless the request carries the refreshed access token.
function adapterAcceptingOnly(token) {
  return async (config) => {
    if (config.headers.Authorization === `Bearer ${token}`) {
      return { status: 200, statusText: 'OK', data: { ok: true }, headers: {}, config }
    }
    const error = new Error('Unauthorized')
    error.config = config
    error.response = { status: 401, data: {}, headers: {}, config }
    throw error
  }
}

describe('session tokens', () => {
  beforeEach(() => {
    localStorage.setItem('access_token', 'expired-access')
    localStorage.setItem('refresh_token', 'refresh-1')
  })

  afterEach(() => {
    api.defaults.adapter = originalAdapter
    vi.restoreAllMocks()
    localStorage.clear()
  })

  it('keeps the rotated refresh token and refreshes once for parallel requests', async () => {
    api.defaults.adapter = adapterAcceptingOnly('new-access')
    const refresh = vi.spyOn(axios, 'post').mockResolvedValue({
      data: { success: true, data: { access: 'new-access', refresh: 'refresh-2' } },
    })

    const results = await Promise.all([api.get('/claims/'), api.get('/policies/'), api.get('/vehicles/')])

    expect(results.map((r) => r.data.ok)).toEqual([true, true, true])
    expect(refresh).toHaveBeenCalledTimes(1)
    expect(refresh).toHaveBeenCalledWith(`${API_BASE_URL}/auth/token/refresh/`, { refresh: 'refresh-1' })
    expect(localStorage.getItem('access_token')).toBe('new-access')
    expect(localStorage.getItem('refresh_token')).toBe('refresh-2')
  })

  it('revokes the refresh token on the server before clearing the session', async () => {
    const post = vi.spyOn(axios, 'post').mockResolvedValue({ data: { success: true } })

    await authService.logout()

    expect(post).toHaveBeenCalledWith(
      `${API_BASE_URL}/auth/logout/`,
      { refresh: 'refresh-1' },
      expect.objectContaining({ headers: { Authorization: 'Bearer expired-access' } }),
    )
    expect(localStorage.getItem('access_token')).toBeNull()
    expect(localStorage.getItem('refresh_token')).toBeNull()
  })
})

describe('fetchAllPages', () => {
  afterEach(() => {
    api.defaults.adapter = originalAdapter
  })

  it('follows every page so counts are complete', async () => {
    const pages = {
      1: { count: 3, next: 'p2', results: [{ id: 1 }, { id: 2 }] },
      2: { count: 3, next: null, results: [{ id: 3 }] },
    }
    api.defaults.adapter = async (config) => ({
      status: 200, statusText: 'OK', headers: {}, config, data: pages[config.params.page],
    })
    const { fetchAllPages } = await import('./api')
    const all = await fetchAllPages('/claims/')
    expect(all.count).toBe(3)
    expect(all.results.map((row) => row.id)).toEqual([1, 2, 3])
    expect(all.truncated).toBe(false)
  })
})
