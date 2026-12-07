import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { SubmitClaim } from './SubmitClaim'
import { claimService } from '../../services/claimService'

vi.mock('../../context/useAuth', () => ({ useAuth: () => ({ user: { id: 1, role: 'customer' } }) }))
vi.mock('../../services/claimService', () => ({ claimService: { createClaim: vi.fn() } }))
vi.mock('../../services/policyService', () => ({
  policyService: {
    getPolicies: vi.fn().mockResolvedValue([{ id: 2, customer: 1, policy_number: 'POL-TEST', status: 'active' }]),
  },
}))
vi.mock('../../services/vehicleService', () => ({
  vehicleService: {
    getVehicles: vi.fn().mockResolvedValue([{ id: 3, customer: 1, policy: 2, make: 'Honda', model: 'Civic', year: 2022 }]),
  },
}))

const next = () => fireEvent.click(screen.getByRole('button', { name: 'Next' }))
const previous = () => fireEvent.click(screen.getByRole('button', { name: 'Previous' }))
const fill = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } })
const checkPart = (name) => fireEvent.click(screen.getByRole('checkbox', { name }))
const ratePart = (part, name) => fireEvent.click(within(screen.getByRole('group', { name: part })).getByRole('radio', { name }))

async function enterCollisionDetails() {
  render(<MemoryRouter><SubmitClaim /></MemoryRouter>)
  await screen.findByText(/POL-TEST.*Active|POL-TEST ·/)
  next()
  fill(/Incident Location/, 'Main Street')
  fill('State where it happened', 'OH')
  fill('Who caused the collision?', 'NOT_AT_FAULT')
  next()
}

function submitClaim() {
  fill(/Estimated Repair or Claim Amount/, '1800')
  fill(/Accident Description/, 'Another car hit the front of my car.')
  fireEvent.click(screen.getByRole('button', { name: 'Submit claim' }))
}

describe('collision damage in the claim wizard', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    claimService.createClaim.mockImplementation(async ({ vehicle_damage }) => ({
      id: 7,
      claim_number: 'CLM-TEST',
      vehicle_damage,
      reported_damage_estimate: vehicle_damage && {
        total: 1229,
        line_items: [
          { part: 'front_bumper', severity: 'moderate', cost: 531 },
          { part: 'left_headlight', severity: 'severe', cost: 698 },
        ],
      },
    }))
  })

  it('requires a rating for each selected part and shows the returned estimate', async () => {
    await enterCollisionDetails()
    checkPart('Front bumper')
    checkPart('Left headlight')
    checkPart('Fender')
    ratePart('Front bumper', 'Moderate')
    ratePart('Fender', 'Minor')
    next()
    expect(screen.getByText(/Choose a damage severity for each affected vehicle part/)).toBeInTheDocument()
    ratePart('Left headlight', 'Severe')
    checkPart('Fender')
    next()

    const review = screen.getByRole('region', { name: 'Review your claim' })
    expect(within(review).getByText('Left headlight')).toBeInTheDocument()
    expect(within(review).getByText('Severe')).toBeInTheDocument()
    expect(within(review).queryByText('Fender')).not.toBeInTheDocument()
    submitClaim()

    expect(await screen.findByText('Preliminary repair estimate')).toBeInTheDocument()
    expect(screen.getByText('$1,229')).toBeInTheDocument()
    expect(claimService.createClaim).toHaveBeenCalledWith(expect.objectContaining({
      vehicle_damage: { front_bumper: 'moderate', left_headlight: 'severe' },
    }), expect.any(String))
  })

  it('hides and clears collision damage when the incident type changes', async () => {
    await enterCollisionDetails()
    checkPart('Front bumper')
    ratePart('Front bumper', 'Severe')
    previous()
    fill('Incident Type', 'hail')
    next()
    expect(screen.queryByRole('checkbox', { name: 'Front bumper' })).not.toBeInTheDocument()
    next()
    expect(screen.queryByText('Reported vehicle damage')).not.toBeInTheDocument()
    submitClaim()
    expect(await screen.findByText('Your claim has been submitted')).toBeInTheDocument()
    expect(claimService.createClaim.mock.calls[0][0]).not.toHaveProperty('vehicle_damage')
  })

  it('reuses the same submission key after a timeout', async () => {
    claimService.createClaim.mockRejectedValueOnce({ code: 'ECONNABORTED' })
    await enterCollisionDetails()
    next()
    submitClaim()

    expect(await screen.findByText(/Select Submit claim again to check the same submission/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Submit claim' }))

    expect(await screen.findByText('Your claim has been submitted')).toBeInTheDocument()
    expect(claimService.createClaim).toHaveBeenCalledTimes(2)
    expect(claimService.createClaim.mock.calls[1]).toEqual(claimService.createClaim.mock.calls[0])
  })
})
