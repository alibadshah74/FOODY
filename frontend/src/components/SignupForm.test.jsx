import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { SignupForm } from './SignupForm'

const { register } = vi.hoisted(() => ({ register: vi.fn() }))

vi.mock('../services/api', () => ({
  authApi: { register },
  getApiError: (error) => ({ message: error?.message ?? 'Request failed.', fields: {} }),
}))

function renderForm() {
  return render(<MemoryRouter><SignupForm /></MemoryRouter>)
}

describe('SignupForm', () => {
  beforeEach(() => register.mockReset())

  it('shows client validation and does not submit incomplete data', async () => {
    renderForm()
    fireEvent.submit(screen.getByRole('button', { name: 'Sign Up' }).closest('form'))

    expect(await screen.findByText('Please enter your name.')).toBeInTheDocument()
    expect(register).not.toHaveBeenCalled()
  })

  it('prevents duplicate submissions while registration is pending', async () => {
    let resolveRequest
    register.mockImplementationOnce(() => new Promise((resolve) => { resolveRequest = resolve }))
    renderForm()

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Asha Rao' } })
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'asha@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'strong-password-123' } })
    fireEvent.change(screen.getByLabelText('Confirm password'), { target: { value: 'strong-password-123' } })
    const form = screen.getByRole('button', { name: 'Sign Up' }).closest('form')
    fireEvent.submit(form)
    fireEvent.submit(form)

    expect(register).toHaveBeenCalledTimes(1)
    resolveRequest()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Sign Up' })).not.toBeDisabled())
  })

  it('submits normalized account data and navigates to login', async () => {
    register.mockResolvedValue({ id: 'new-user' })
    renderForm()

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: '  Asha Rao  ' } })
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: ' asha@example.com ' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'strong-password-123' } })
    fireEvent.change(screen.getByLabelText('Confirm password'), { target: { value: 'strong-password-123' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign Up' }))

    await waitFor(() => expect(register).toHaveBeenCalledWith({
      name: 'Asha Rao',
      email: 'asha@example.com',
      password: 'strong-password-123',
    }))
    expect(screen.getByRole('button', { name: 'Sign Up' })).not.toBeDisabled()
  })

  it('shows password and confirmation validation and server errors', async () => {
    renderForm()
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Asha Rao' } })
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'bad-email' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'short' } })
    fireEvent.change(screen.getByLabelText('Confirm password'), { target: { value: 'different' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign Up' }))

    expect(await screen.findByText('Please enter a valid email address.')).toBeVisible()
    expect(screen.getByText('Password must be at least 8 characters.')).toBeVisible()
    expect(screen.getByText('Passwords do not match.')).toBeVisible()
    expect(register).not.toHaveBeenCalled()

    register.mockRejectedValueOnce(new Error('Email already registered.'))
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'asha@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'strong-password-123' } })
    fireEvent.change(screen.getByLabelText('Confirm password'), { target: { value: 'strong-password-123' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign Up' }))
    expect(await screen.findByText('Email already registered.')).toBeVisible()
  })

  it('toggles both password fields', () => {
    renderForm()
    const password = screen.getByLabelText('Password')
    const confirmation = screen.getByLabelText('Confirm password')
    fireEvent.click(screen.getByRole('button', { name: 'Show password' }))
    fireEvent.click(screen.getByRole('button', { name: 'Show confirm password' }))
    expect(password).toHaveAttribute('type', 'text')
    expect(confirmation).toHaveAttribute('type', 'text')
  })
})

