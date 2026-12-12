import { useState } from 'react'
import { ArrowLeft } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { authApi, getApiError } from '../services/api'

const initialValues = {
  name: '',
  email: '',
  password: '',
  confirmPassword: '',
}

function validate(values) {
  const errors = {}

  if (!values.name.trim()) errors.name = 'Please enter your name.'

  if (!values.email.trim()) {
    errors.email = 'Please enter your email.'
  } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(values.email)) {
    errors.email = 'Please enter a valid email address.'
  }

  if (!values.password) {
    errors.password = 'Please create a password.'
  } else if (values.password.length < 8) {
    errors.password = 'Password must be at least 8 characters.'
  }

  if (!values.confirmPassword) {
    errors.confirmPassword = 'Please confirm your password.'
  } else if (values.password !== values.confirmPassword) {
    errors.confirmPassword = 'Passwords do not match.'
  }

  return errors
}

function FormField({ id, label, value, onChange, placeholder, error, type = 'text', children }) {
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
          aria-invalid={Boolean(error)}
          aria-describedby={error ? `${id}-error` : undefined}
          className="signup-input"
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

export function SignupForm() {
  const navigate = useNavigate()
  const [values, setValues] = useState(initialValues)
  const [errors, setErrors] = useState({})
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirmPassword, setShowConfirmPassword] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [serverError, setServerError] = useState('')

  function handleChange(event) {
    const { name, value } = event.target
    setValues((current) => ({ ...current, [name]: value }))
    setServerError('')
    setErrors((current) => ({ ...current, [name]: undefined }))
  }

  async function handleSubmit(event) {
    event.preventDefault()
    const nextErrors = validate(values)
    setErrors(nextErrors)
    setServerError('')
    if (Object.keys(nextErrors).length > 0 || isSubmitting) return

    setIsSubmitting(true)
    try {
      await authApi.register({
        name: values.name.trim(),
        email: values.email.trim(),
        password: values.password,
      })
      navigate('/login', {
        replace: true,
        state: { message: 'Your account was created. Log in to continue.' },
      })
    } catch (error) {
      const apiError = getApiError(error, 'Account creation failed. Please try again.')
      setErrors((current) => ({ ...current, ...apiError.fields }))
      setServerError(apiError.message)
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div className="signup-form-shell">
      <Link to="/" className="inline-flex items-center gap-2 text-[13px] text-coffee transition-colors hover:text-espresso focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-coffee">
        <ArrowLeft size={14} strokeWidth={1.8} aria-hidden="true" />
        Back to home
      </Link>

      <div className="mt-7">
        <h1 className="font-display text-[clamp(2.2rem,4vw,2.75rem)] leading-[1.05] tracking-[-0.055em] text-espresso">
          Create your account
        </h1>
        <p className="mt-4 text-[15px] leading-[1.4] text-muted">
          Your circle&apos;s next chapter starts here.
        </p>
      </div>

      {serverError && (
        <p className="mt-5 rounded-[10px] bg-[#fff1ef] px-4 py-3 text-center text-xs text-red-800" role="alert">
          {serverError}
        </p>
      )}

      <form noValidate onSubmit={handleSubmit} className="mt-7 space-y-[17px]">
        <FormField
          id="name"
          label="Name"
          value={values.name}
          onChange={handleChange}
          placeholder="Your full name"
          error={errors.name}
        />

        <FormField
          id="email"
          label="Email"
          type="email"
          value={values.email}
          onChange={handleChange}
          placeholder="you@example.com"
          error={errors.email}
        />

        <div>
          <FormField
            id="password"
            label="Password"
            type={showPassword ? 'text' : 'password'}
            value={values.password}
            onChange={handleChange}
            placeholder="Create a password"
            error={errors.password}
          >
            <button
              type="button"
              onClick={() => setShowPassword((current) => !current)}
              className="absolute right-4 top-1/2 -translate-y-1/2 text-[12px] font-semibold text-coffee hover:text-espresso focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-coffee"
              aria-label={showPassword ? 'Hide password' : 'Show password'}
            >
              {showPassword ? 'Hide' : 'Show'}
            </button>
          </FormField>
          <p className="mt-3 text-[11px] leading-[1.3] text-muted">Use at least 8 characters.</p>
        </div>

        <FormField
          id="confirmPassword"
          label="Confirm password"
          type={showConfirmPassword ? 'text' : 'password'}
          value={values.confirmPassword}
          onChange={handleChange}
          placeholder="Re-enter your password"
          error={errors.confirmPassword}
        >
          <button
            type="button"
            onClick={() => setShowConfirmPassword((current) => !current)}
            className="absolute right-4 top-1/2 -translate-y-1/2 text-[12px] font-semibold text-coffee hover:text-espresso focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-coffee"
            aria-label={showConfirmPassword ? 'Hide confirm password' : 'Show confirm password'}
          >
            {showConfirmPassword ? 'Hide' : 'Show'}
          </button>
        </FormField>

        <button type="submit" disabled={isSubmitting} className="button-primary mt-2 min-h-[52px] w-full rounded-[10px] text-[14px]">
          {isSubmitting ? 'Creating account…' : 'Sign Up'}
        </button>
      </form>

      <p className="mx-auto mt-7 max-w-[260px] text-center text-[11px] leading-[1.45] text-muted">
        By signing up, you agree to our <a href="#terms" className="underline underline-offset-2 hover:text-espresso">Terms of Use</a>
        <br />
        and <a href="#privacy" className="underline underline-offset-2 hover:text-espresso">Privacy Policy.</a>
      </p>

      <p className="mt-6 text-center text-[12px] text-muted">
        Already have an account?{' '}
        <Link to="/login" className="font-semibold text-coffee underline-offset-2 hover:underline">
          Login
        </Link>
      </p>

      <p className="mt-7 text-center text-[11px] text-muted">A fair turn. A fuller table.</p>
    </div>
  )
}
