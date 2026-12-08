import { LoginForm } from '../components/LoginForm'
import { LoginHero } from '../components/LoginHero'

/**
 * Login page displaying the Foody hero alongside the login form.
 */
export function LoginPage() {
  return (
    <main className="auth-page">
      <LoginHero />
      <section className="auth-panel" aria-label="Sign in to your Foody account">
        <LoginForm />
      </section>
    </main>
  )
}
