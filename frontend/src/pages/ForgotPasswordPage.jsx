import { useState } from 'react'
import { ArrowLeft } from 'lucide-react'
import { Link } from 'react-router-dom'
import { authApi, getApiError } from '../services/api'

export function ForgotPasswordPage() {
  const [email, setEmail] = useState('')
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)

  async function handleSubmit(event) {
    event.preventDefault()
    setError('')
    setMessage('')
    if (!/^\S+@\S+\.\S+$/.test(email.trim())) {
      setError('Enter a valid email address.')
      return
    }

    setIsSubmitting(true)
    try {
      await authApi.forgotPassword({ email: email.trim() })
      setMessage('If an account exists for that email, a reset link has been sent.')
    } catch (requestError) {
      const apiError = getApiError(requestError, 'Password recovery could not be requested.')
      setError(apiError.message)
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
          Reset your password
        </h1>
        <p className="mt-4 text-[14px] leading-[1.55] text-muted">
          Enter your email and we&apos;ll send a recovery link if an account exists.
        </p>

        <form className="mt-7 space-y-4" onSubmit={handleSubmit} noValidate>
          <label className="block text-[13px] font-medium text-espresso" htmlFor="forgot-email">
            Email
            <input id="forgot-email" type="email" value={email} onChange={(event) => setEmail(event.target.value)} className="auth-input mt-2" autoComplete="email" />
          </label>
          {error && <p className="text-xs text-red-800" role="alert">{error}</p>}
          {message && <p className="text-xs text-coffee" role="status">{message}</p>}
          <button type="submit" disabled={isSubmitting} className="button-primary w-full">
            {isSubmitting ? 'Sending…' : 'Send reset link'}
          </button>
        </form>
      </div>
    </main>
  )
}
