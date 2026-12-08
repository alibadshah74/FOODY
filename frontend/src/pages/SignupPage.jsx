import { SignupForm } from '../components/SignupForm'
import { SignupHero } from '../components/SignupHero'

export function SignupPage() {
  return (
    <main className="signup-page">
      <SignupHero />
      <section className="signup-panel" aria-label="Create your Foody account">
        <SignupForm />
      </section>
    </main>
  )
}
