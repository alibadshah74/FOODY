import { useState } from 'react'
import { ArrowLeft } from 'lucide-react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useDispatch } from 'react-redux'
import { authApi, getApiError } from '../services/api'
import { authenticationSucceeded } from '../store/authSlice'

const initialValues = {
  email: '',
  password: '',
  rememberMe: false,
}

function validate(values) {
  const errors = {}

  if (!values.email.trim()) {
    errors.email = 'Please enter your email.'
  } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(values.email.trim())) {
    errors.email = 'Please enter a valid email address.'
  }

  if (!values.password) {
    errors.password = 'Please enter your password.'
  }

  return errors
}

function FormField({
  id,
  label,
  value,
  onChange,
  placeholder,
  error,
  type = 'text',
  autoComplete,
  inputClassName = 'auth-input',
  children,
}) {
  return (
    <div>
      <label htmlFor={id} className="block text-[13px] font-medium text-espresso">
        {label}
      </label>
      <div className="relative mt-2">
        <input
          id={id}
          name={id}
          type={type}
          value={value}
          onChange={onChange}
          placeholder={placeholder}
          autoComplete={autoComplete}
          aria-invalid={Boolean(error)}
          aria-describedby={error ? `${id}-error` : undefined}
          className={inputClassName}
        />
        {children}
      </div>
      {error && (
        <p id={`${id}-error`} className="mt-2 text-xs text-red-800" role="alert">
          {error}
        </p>
      )}
    </div>
  )
}

/**
 * Controlled login form with client-side validation, password visibility toggle,
 * remember-me checkbox, and navigation links.
 */
export function LoginForm() {
  const dispatch = useDispatch()
  const navigate = useNavigate()
  const location = useLocation()
  const [values, setValues] = useState(initialValues)
  const [errors, setErrors] = useState({})
  const [showPassword, setShowPassword] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [serverError, setServerError] = useState('')

  function handleChange(event) {
    const { name, type, value, checked } = event.target
    const nextValue = type === 'checkbox' ? checked : value
    setValues((current) => ({ ...current, [name]: nextValue }))
    setServerError('')
    if (errors[name]) {
      setErrors((current) => ({ ...current, [name]: undefined }))
    }
  }

  async function handleSubmit(event) {
    event.preventDefault()
    const nextErrors = validate(values)
    setErrors(nextErrors)
    setServerError('')
    if (Object.keys(nextErrors).length > 0 || isSubmitting) return

    setIsSubmitting(true)
    try {
      const user = await authApi.login({ email: values.email.trim(), password: values.password })
      dispatch(authenticationSucceeded(user))
      navigate(location.state?.from || '/dashboard', { replace: true })
    } catch (error) {
      const apiError = getApiError(error, 'Login failed. Check your details and try again.')
      setErrors((current) => ({ ...current, ...apiError.fields }))
      setServerError(apiError.message)
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div className="auth-form-shell">
      <Link
        to="/"
        className="auth-link inline-flex items-center gap-2 text-[13px] transition-colors focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-coffee"
      >
        <ArrowLeft size={14} strokeWidth={1.8} aria-hidden="true" />
        Back to home
      </Link>

      <div className="mt-5 sm:mt-7">
        <h1 className="font-display text-[clamp(2.2rem,4vw,2.75rem)] leading-[1.05] tracking-[-0.055em] text-espresso">
          Welcome back
        </h1>
        <p className="mt-3 text-[15px] leading-[1.4] text-muted sm:mt-4">
          Your friends, your groups, your next turn.
        </p>
      </div>

      {location.state?.message && (
        <p className="mt-5 rounded-[10px] bg-soft-beige px-4 py-3 text-center text-xs text-coffee" role="status">
          {location.state.message}
        </p>
      )}

      <form noValidate onSubmit={handleSubmit} className="mt-6 space-y-[16px] sm:mt-7 sm:space-y-[18px]">
        <FormField
          id="email"
          label="Email"
          type="email"
          value={values.email}
          onChange={handleChange}
          placeholder="you@example.com"
          autoComplete="email"
          error={errors.email}
        />

        <FormField
          id="password"
          label="Password"
          type={showPassword ? 'text' : 'password'}
          value={values.password}
          onChange={handleChange}
          placeholder="Enter your password"
          autoComplete="current-password"
          inputClassName="auth-input pr-16"
          error={errors.password}
        >
          <button
            type="button"
            onClick={() => setShowPassword((current) => !current)}
            className="absolute right-4 top-1/2 -translate-y-1/2 cursor-pointer text-[12px] font-semibold text-coffee hover:text-espresso focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-coffee"
            aria-label={showPassword ? 'Hide password' : 'Show password'}
          >
            {showPassword ? 'Hide' : 'Show'}
          </button>
        </FormField>

        <div className="flex items-center justify-between gap-4 pt-0.5">
          <label
            htmlFor="rememberMe"
            className="inline-flex cursor-pointer select-none items-center gap-2.5 text-[12px] text-muted"
          >
            <input
              id="rememberMe"
              name="rememberMe"
              type="checkbox"
              checked={values.rememberMe}
              onChange={handleChange}
              className="auth-checkbox"
            />
            <span>Remember me</span>
          </label>

          <Link
            to="/forgot-password"
            className="auth-link text-[12px] font-semibold underline-offset-2 transition-colors hover:underline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-coffee"
          >
            Forgot Password?
          </Link>
        </div>

        <button
          type="submit"
          disabled={isSubmitting}
          className="button-primary mt-2 min-h-[52px] w-full cursor-pointer rounded-[10px] text-[14px]"
        >
          {isSubmitting ? 'Logging in…' : 'Login'}
        </button>

        {serverError && (
          <p className="text-center text-xs text-red-800" role="alert">
            {serverError}
          </p>
        )}
      </form>

      <p className="mt-6 text-center text-[12px] text-muted sm:mt-7">
        New to Foody?{' '}
        <Link to="/signup" className="auth-link font-semibold underline-offset-2 hover:underline">
          Sign Up
        </Link>
      </p>

      <p className="mt-5 text-center text-[11px] text-muted sm:mt-7">A fair turn. A fuller table.</p>
    </div>
  )
}
