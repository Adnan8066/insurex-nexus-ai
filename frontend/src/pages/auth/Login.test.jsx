import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { Login } from './Login'

const mocks = vi.hoisted(() => ({ customerLogin: vi.fn() }))

vi.mock('../../context/useAuth', () => ({
  useAuth: () => ({ customerLogin: mocks.customerLogin }),
}))

vi.mock('../../components/auth/BrandArtwork', () => ({
  AuthLayout: ({ children }) => <div>{children}</div>,
}))

function renderLogin() {
  render(
    <MemoryRouter initialEntries={['/login']}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/dashboard" element={<div>PAGE:Dashboard</div>} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('Customer sign-in with email and password', () => {
  beforeEach(() => vi.clearAllMocks())

  it('shows email and password fields without a sign-in code option', () => {
    renderLogin()

    expect(screen.getByLabelText('Email address')).toBeInTheDocument()
    expect(screen.getByLabelText('Password')).toBeInTheDocument()
    expect(screen.queryByText(/sign-in code/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/email code/i)).not.toBeInTheDocument()
  })

  it('signs in with the entered email and password', async () => {
    mocks.customerLogin.mockResolvedValue({ success: true })
    renderLogin()

    fireEvent.change(screen.getByPlaceholderText('you@example.com'), { target: { value: 'pat@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'secret-pass' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))

    await waitFor(() =>
      expect(mocks.customerLogin).toHaveBeenCalledWith({ email: 'pat@example.com', password: 'secret-pass' }),
    )
    expect(await screen.findByText('PAGE:Dashboard')).toBeInTheDocument()
  })

  it('requires both email and password', async () => {
    renderLogin()
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByText('Email is required')).toBeInTheDocument()
    expect(screen.getByText('Password is required')).toBeInTheDocument()
    expect(mocks.customerLogin).not.toHaveBeenCalled()
  })

  it('shows a rejected login error', async () => {
    mocks.customerLogin.mockResolvedValue({ success: false, error: 'Invalid email or password.' })
    renderLogin()
    fireEvent.change(screen.getByPlaceholderText('you@example.com'), { target: { value: 'pat@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'wrong-pass' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByText('Invalid email or password.')).toBeInTheDocument()
    expect(screen.queryByText('PAGE:Dashboard')).not.toBeInTheDocument()
  })
})
