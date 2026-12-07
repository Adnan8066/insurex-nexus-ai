import api from './api'

export const settlementService = {
  // Returns the claim's settlement, or null when the claim has none yet.
  async getByClaim(claimId) {
    try {
      const response = await api.get(`/settlements/by-claim/${claimId}/`)
      return response.data
    } catch (err) {
      if (err?.response?.status === 404) return null
      throw err
    }
  },

  // The server enforces maker-checker (the preparer cannot approve) and the employee approval limit.
  async approve(id, { approved_amount, notes = '' }) {
    const response = await api.post(`/settlements/${id}/approve/`, { approved_amount, notes })
    return response.data
  },

  async reject(id, notes = '') {
    const response = await api.post(`/settlements/${id}/reject/`, { notes })
    return response.data
  },
}

export default settlementService
