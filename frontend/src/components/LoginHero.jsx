import heroPhoto from '../assets/hero-chai-circle.jpg'

/**
 * Split-screen / top-banner hero section for the Foody login page.
 */
export function LoginHero() {
  return (
    <section className="auth-hero" aria-label="Foody introduction">
      <img
        src={heroPhoto}
        alt="Friends sharing chai together"
        className="auth-hero__image"
      />
      <div className="auth-hero__overlay" />

      <div className="auth-hero__content">
        <div className="auth-hero__logo">Foody.</div>

        <div className="auth-hero__copy">
          <div className="hidden lg:block">
            <h1 className="font-display text-[clamp(3.25rem,4.1vw,4.65rem)] leading-[0.99] tracking-[-0.06em] text-cream">
              Back for another
              <br />
              round of good
              <br />
              company?
            </h1>
            <p className="mt-7 text-[19px] leading-[1.3] text-cream">
              Let&apos;s eat together. Take turns fairly.
            </p>
            <p className="mt-6 max-w-[365px] text-[16px] leading-[1.45] text-cream/80">
              From your first chai to your next snack run, keep friendship at the heart of every treat.
            </p>
          </div>

          <div className="lg:hidden">
            <h1 className="font-display text-[clamp(1.85rem,4.6vw,2.35rem)] leading-[1.05] tracking-[-0.045em] text-cream">
              Your next good moment awaits.
            </h1>
            <p className="mt-8 text-[13px] leading-[1.3] text-cream sm:mt-14 sm:text-[14px]">
              Let&apos;s eat together. Take turns fairly.
            </p>
          </div>
        </div>

        <p className="hidden text-[10px] font-semibold uppercase tracking-[0.18em] text-cream/90 lg:block">
          For friends who share more than a table.
        </p>
      </div>
    </section>
  )
}
