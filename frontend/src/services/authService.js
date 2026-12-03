import axios from 'axios'
import api, { API_BASE_URL, clearSession } from './api'

const responseData = (response) => response.data?.data ?? response.data

export const authService = {
  async login(credentials) {
    const response = await api.post('/auth/login/', credentials)
    return responseData(response)
  },

  async customerLogin({ email, password }) {
    const response = await api.post('/auth/customer-password-login/', { email, password })
    return responseData(response)
  },

  // Customer sign-in by emailed one-time code: request a code, then verify it.
  async requestCustomerCode(email) {
    const response = await api.post('/auth/customer-login/request-code/', { email })
    return responseData(response)
  },

  async verifyCustomerCode({ email, code }) {
    const response = await api.post('/auth/customer-login/verify-code/', { email, code })
    return responseData(response)
  },

  async register(userData) {
    // Public signup is customer-only; the backend enforces this independently.
    const registrationData = { ...userData }
    delete registrationData.role
    const response = await api.post('/auth/register/', registrationData)
    return responseData(response)
  },

  async logout() {
    const refreshToken = localStorage.getItem('refresh_token')
    const accessToken = localStorage.getItem('access_token')

    // Revoke the refresh token on the server first, while the access token is still sent. A plain
    // axios call skips the refresh interceptor, so an expired session cannot trigger a refresh loop.
    if (refreshToken && accessToken) {
      try {
        await axios.post(`${API_BASE_URL}/auth/logout/`, { refresh: refreshToken },
          { headers: { Authorization: `Bearer ${accessToken}` }, timeout: 10000 })
      } catch {
        // The session is cleared locally even when the server cannot be reached.
      }
    }
    clearSession()
  },

  async forgotPassword(email) {
    const response = await api.post('/auth/password-reset/', { email })
    return responseData(response)
  },

  async resetPassword(token, password) {
    const response = await api.post('/auth/password-reset/confirm/', {
      token,
      password,
      confirm_password: password,
    })
    return responseData(response)
  },

  async getProfile() {
    const response = await api.get('/auth/profile/')
    return responseData(response)
  },

  async getSupportContacts() {
    const response = await api.get('/auth/support-contacts/')
    return responseData(response).contacts || []
  },

  async updateProfile(data) {
    const profileData = { ...data }
    delete profileData.email
    if (profileData.name) {
      const [firstName, ...lastName] = profileData.name.trim().split(/\s+/)
      profileData.first_name = firstName || ''
      profileData.last_name = lastName.join(' ')
      delete profileData.name
    }
    const response = await api.patch('/auth/profile/', profileData)
    return responseData(response)
  },

  async changePassword(data) {
    const response = await api.post('/auth/change-password/', {
      current_password: data.currentPassword ?? data.current_password,
      new_password: data.newPassword ?? data.new_password,
      confirm_password: data.confirmPassword ?? data.confirm_password ?? data.newPassword ?? data.new_password,
    })
    // The server signs out every device and returns fresh tokens for this one.
    const tokens = response.data?.data
    if (tokens?.access && tokens?.refresh) {
      localStorage.setItem('access_token', tokens.access)
      localStorage.setItem('refresh_token', tokens.refresh)
    }
    return responseData(response)
  },
}

export default authService
