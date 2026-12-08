import { BenefitsSection } from '../components/BenefitsSection'
import { CTASection } from '../components/CTASection'
import { FeatureSection } from '../components/FeatureSection'
import { Footer } from '../components/Footer'
import { HeroSection } from '../components/HeroSection'
import { HowItWorks } from '../components/HowItWorks'
import { Navbar } from '../components/Navbar'

export function LandingPage() {
  return (
    <div className="min-h-screen overflow-hidden bg-cream text-espresso">
      <Navbar />
      <main>
        <HeroSection />
        <div className="tagline-strip">For chai breaks, snack runs &amp; everything in between.</div>
        <HowItWorks />
        <FeatureSection />
        <BenefitsSection />
        <CTASection />
      </main>
      <Footer />
    </div>
  )
}
