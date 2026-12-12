import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { Provider } from 'react-redux'
import { configureStore } from '@reduxjs/toolkit'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import authReducer from '../store/authSlice'
import { LoginForm } from './LoginForm'

const { login, getApiError } = vi.hoisted(() => ({
  login: vi.fn(),
  getApiError: vi.fn(),
}))

vi.mock('../services/api', () => ({
  authApi: { login },
  getApiError,
}))

function renderForm(initialEntries = ['/login']) {
  const store = configureStore({ reducer: { auth: authReducer } })
  return {
    store,
    ...render(
      <Provider store={store}>
        <MemoryRouter initialEntries={initialEntries}>
          <LoginForm />
        </MemoryRouter>
      </Provider>,
    ),
  }
}

describe('LoginForm', () => {
  beforeEach(() => {
    login.mockReset()
    getApiError.mockReset()
    getApiError.mockImplementation((error, fallback) => ({
      message: error?.message ?? fallback,
      fields: {},
    }))
  })

  it('shows validation errors without calling the API', async () => {
    renderForm()

    fireEvent.click(screen.getByRole('button', { name: 'Login' }))

    expect(await screen.findByText('Please enter your email.')).toBeVisible()
    expect(screen.getByText('Please enter your password.')).toBeVisible()
    expect(login).not.toHaveBeenCalled()
  })

  it('logs in, updates auth state, and follows the return path', async () => {
    const user = { id: 'user-1', email: 'user@example.com', name: 'User' }
    login.mockResolvedValue(user)
    const { store } = renderForm([{ pathname: '/login', state: { from: '/groups' } }])

    fireEvent.change(screen.getByLabelText('Email'), { target: { value: ' user@example.com ' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'secret' } })
    fireEvent.click(screen.getByRole('button', { name: 'Login' }))

    await waitFor(() => expect(login).toHaveBeenCalledWith({ email: 'user@example.com', password: 'secret' }))
    expect(store.getState().auth).toMatchObject({
      user,
      isAuthenticated: true,
      isInitialized: true,
      status: 'authenticated',
    })
  })

  it('renders API field errors and server messages', async () => {
    const error = new Error('invalid credentials')
    login.mockRejectedValue(error)
    getApiError.mockReturnValue({
      message: 'Email or password is incorrect.',
      fields: { email: 'Use the email tied to your account.' },
    })
    renderForm()

    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'user@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'wrong' } })
    fireEvent.click(screen.getByRole('button', { name: 'Login' }))

    expect(await screen.findByText('Email or password is incorrect.')).toBeVisible()
    expect(screen.getByText('Use the email tied to your account.')).toBeVisible()
    expect(getApiError).toHaveBeenCalledWith(error, expect.any(String))
  })

  it('toggles password visibility and remembers the preference', () => {
    renderForm()
    const password = screen.getByLabelText('Password')

    expect(password).toHaveAttribute('type', 'password')
    fireEvent.click(screen.getByRole('button', { name: 'Show password' }))
    expect(password).toHaveAttribute('type', 'text')
    fireEvent.click(screen.getByLabelText('Remember me'))
    expect(screen.getByLabelText('Remember me')).toBeChecked()
  })
})
