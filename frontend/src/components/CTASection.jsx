import { Link } from 'react-router-dom'

export function CTASection() {
  return (
    <section className="site-shell pb-20 pt-4 sm:pb-24 sm:pt-5 lg:pb-[100px] lg:pt-8">
      <div className="rounded-[17px] bg-caramel px-6 py-12 text-center text-cream sm:px-10 sm:py-16 lg:py-[70px]">
        <h2 className="mx-auto max-w-[720px] font-display text-[38px] leading-[1.02] tracking-[-0.06em] sm:text-[52px]">
          Good food tastes better together.
        </h2>
        <p className="mt-6 text-[14px] text-cream/90 sm:text-[15px]">Start your first group. We&apos;ll help keep the turns fair.</p>
        <Link className="cta-button mt-7 inline-flex rounded-[10px] bg-cream px-6 py-4 text-[13px] font-semibold transition-colors hover:bg-white focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-cream" to="/signup">
          Get Started
        </Link>
        <p className="mt-7 text-[11px] text-cream/80">Let&apos;s eat together. Take turns fairly.</p>
      </div>
    </section>
  )
}
