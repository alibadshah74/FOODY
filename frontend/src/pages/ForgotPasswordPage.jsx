import { ArrowLeft } from 'lucide-react'
import { Link } from 'react-router-dom'

/**
 * Placeholder Forgot Password page matching Foody's cream and espresso aesthetic.
 */
export function ForgotPasswordPage() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-cream px-6 py-12 text-espresso">
      <div className="auth-form-shell rounded-[16px] border border-[#d8bca4] bg-white p-8 shadow-[0_8px_24px_rgba(59,32,15,0.06)] sm:p-10">
        <Link
          to="/login"
          className="auth-link inline-flex items-center gap-2 text-[13px] transition-colors focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-coffee"
        >
          <ArrowLeft size={14} strokeWidth={1.8} aria-hidden="true" />
          Back to login
        </Link>

        <h1 className="mt-7 font-display text-[clamp(1.9rem,3.6vw,2.4rem)] leading-[1.08] tracking-[-0.05em] text-espresso">
          Reset your password
        </h1>
        <p className="mt-4 text-[14px] leading-[1.55] text-muted">
          Password recovery is not connected to a backend service yet. Please return to the login page or create a new account.
        </p>

        <div className="mt-7 flex flex-col gap-3 sm:flex-row">
          <Link to="/login" className="button-primary w-full sm:w-auto">
            Return to Login
          </Link>
          <Link to="/" className="button-secondary w-full sm:w-auto">
            Back to home
          </Link>
        </div>
      </div>
    </main>
  )
}
