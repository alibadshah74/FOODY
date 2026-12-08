import { Link } from 'react-router-dom'
import heroPhoto from '../assets/hero-chai-circle.jpg'

export function HeroSection() {
  return (
    <section className="site-shell grid items-center gap-10 pb-12 pt-12 sm:gap-12 sm:pb-16 sm:pt-16 lg:grid-cols-[0.92fr_1.08fr] lg:gap-20 lg:pb-[72px] lg:pt-[45px]">
      <div className="max-w-[600px]">
        <p className="eyebrow">Good company. No awkward math.</p>
        <h1 className="mt-7 max-w-[590px] font-display text-[52px] leading-[0.98] tracking-[-0.06em] text-espresso sm:text-[68px] lg:mt-9 lg:text-[78px]">
          Good Friends.
          <br />
          Great Food.
          <br />
          Fair Turns.
        </h1>
        <p className="mt-8 text-[19px] font-medium leading-[1.35] text-coffee sm:mt-9 sm:text-[20px]">
          Let&apos;s eat together. Take turns fairly.
        </p>
        <p className="mt-6 max-w-[600px] text-[15px] leading-[1.55] text-muted sm:text-[16px]">
          From evening chai to late-night bites, keep your group&apos;s payment turns fair—so the only thing you share is a good time.
        </p>
        <div className="mt-8 flex flex-wrap items-center gap-3">
          <Link className="button-primary" to="/signup">
            Get Started
          </Link>
          <Link className="button-secondary" to="/login">
            Login
          </Link>
        </div>
        <p className="mt-6 text-[12px] text-muted">Free to start&nbsp; · &nbsp;Made for your circle</p>
      </div>

      <div className="hero-visual relative aspect-[1.08] overflow-hidden rounded-[20px] bg-coffee shadow-[0_12px_30px_rgba(63,34,16,0.08)] sm:aspect-[1.52] lg:aspect-[1.13]">
        <img className="absolute inset-0 h-full w-full object-cover object-center" src={heroPhoto} alt="Friends sharing chai together" />
        <div className="absolute inset-0 bg-gradient-to-t from-[#3f2110]/25 via-transparent to-[#3f2110]/5" />
        <div className="absolute bottom-5 left-5 right-5 rounded-[15px] bg-white px-5 py-4 text-espresso shadow-[0_8px_20px_rgba(44,24,11,0.12)] sm:bottom-6 sm:left-6 sm:right-6 sm:px-6 sm:py-5">
          <div className="flex items-center justify-between gap-4 text-[9px] font-bold uppercase tracking-[0.02em] text-muted">
            <span>The Chai Circle</span>
            <span>Up next</span>
          </div>
          <p className="mt-2 font-display text-[23px] leading-none tracking-[-0.03em] sm:text-[25px]">Aarav&apos;s turn to treat</p>
          <p className="mt-2 text-[11px] text-muted sm:text-[12px]">Last paid by Meera&nbsp; · &nbsp;Yesterday</p>
        </div>
      </div>
    </section>
  )
}
