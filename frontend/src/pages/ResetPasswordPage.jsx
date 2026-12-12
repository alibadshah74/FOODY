import { useState } from 'react'
import { ArrowLeft } from 'lucide-react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { authApi, getApiError } from '../services/api'

export function ResetPasswordPage() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const [values, setValues] = useState({ password: '', confirmation: '' })
  const [error, setError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)

  async function handleSubmit(event) {
    event.preventDefault()
    setError('')
    const uid = searchParams.get('uid')
    const token = searchParams.get('token')
    if (!uid || !token) {
      setError('This password reset link is incomplete or invalid.')
      return
    }
    if (values.password.length < 8 || values.password !== values.confirmation) {
      setError('Use at least 8 characters and make sure both passwords match.')
      return
    }

    setIsSubmitting(true)
    try {
      await authApi.resetPassword({
        uid,
        token,
        new_password: values.password,
        new_password_confirmation: values.confirmation,
      })
      navigate('/login', { replace: true, state: { message: 'Password reset. Log in with your new password.' } })
    } catch (requestError) {
      setError(getApiError(requestError, 'This password reset link is invalid or expired.').message)
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-cream px-6 py-12 text-espresso">
      <div className="auth-form-shell rounded-[16px] border border-[#d8bca4] bg-white p-8 shadow-[0_8px_24px_rgba(59,32,15,0.06)] sm:p-10">
        <Link to="/login" className="auth-link inline-flex items-center gap-2 text-[13px] transition-colors focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-coffee">
          <ArrowLeft size={14} strokeWidth={1.8} aria-hidden="true" />
          Back to login
        </Link>
        <h1 className="mt-7 font-display text-[clamp(1.9rem,3.6vw,2.4rem)] leading-[1.08] tracking-[-0.05em] text-espresso">
          Choose a new password
        </h1>
        <form className="mt-7 space-y-4" onSubmit={handleSubmit} noValidate>
          <input aria-label="New password" type="password" placeholder="New password" value={values.password} onChange={(event) => setValues((current) => ({ ...current, password: event.target.value }))} autoComplete="new-password" className="auth-input" />
          <input aria-label="Confirm new password" type="password" placeholder="Confirm new password" value={values.confirmation} onChange={(event) => setValues((current) => ({ ...current, confirmation: event.target.value }))} autoComplete="new-password" className="auth-input" />
          {error && <p className="text-xs text-red-800" role="alert">{error}</p>}
          <button type="submit" disabled={isSubmitting} className="button-primary w-full">
            {isSubmitting ? 'Resetting…' : 'Reset password'}
          </button>
        </form>
      </div>
    </main>
  )
}
