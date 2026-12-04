import api, { fetchAllPages } from './api'

export const claimService = {
  // All records unless a specific page is requested, so lists and dashboard counts are complete.
  async getClaims(params = {}) {
    if (params.page) {
      const response = await api.get('/claims/', { params })
      return response.data
    }
    return fetchAllPages('/claims/', params)
  },

  async getClaim(id) {
    const response = await api.get(`/claims/${id}/`)
    return response.data
  },

  async createClaim(data, idempotencyKey) {
    const response = await api.post('/claims/', data, {
      headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {},
    })
    return response.data
  },

  async deleteClaim(id) {
    const response = await api.delete(`/claims/${id}/`)
    return response.data
  },

  async getClaimDocuments(claimId) {
    const response = await api.get(`/claims/${claimId}/documents/`)
    return response.data
  },

  async uploadClaimDocument(claimId, formData) {
    const response = await api.post(`/claims/${claimId}/documents/`, formData)
    return response.data
  },

  async updateClaimStatus(claimId, status) {
    const response = await api.patch(`/claims/${claimId}/update-status/`, { status })
    return response.data
  },

  async setFraudOutcome(claimId, { outcome, note }) {
    const response = await api.post(`/claims/${claimId}/fraud-outcome/`, { outcome, note })
    return response.data
  },

  async assignInvestigator(claimId, investigatorId) {
    const response = await api.post(`/claims/${claimId}/assign-investigator/`, {
      investigator_id: investigatorId,
    })
    return response.data
  },

  async assignAdjuster(claimId, adjusterId, reason) {
    const response = await api.post(`/claims/${claimId}/assign-adjuster/`, {
      adjuster_id: adjusterId,
      reason,
    })
    return response.data
  },

  async getAssignmentDashboard() {
    const response = await api.get('/claims/assignment-dashboard/')
    return response.data
  },

  async updateAssignmentSettings(settings) {
    const response = await api.patch('/claims/assignment-dashboard/', settings)
    return response.data
  },

  async retryPendingAssignments() {
    const response = await api.post('/claims/retry-pending-assignments/')
    return response.data
  },

}

export default claimService
