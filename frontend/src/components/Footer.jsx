import { Link } from 'react-router-dom'

export function Footer() {
  return (
    <footer className="bg-soft-beige">
      <div className="site-shell grid gap-10 py-10 sm:py-12 lg:grid-cols-[1fr_auto] lg:gap-6 lg:py-14">
        <div>
          <p className="font-display text-[31px] font-semibold leading-none tracking-[-0.06em] text-coffee">Foody.</p>
          <p className="mt-3 text-[12px] text-muted">A fair turn. A fuller table.</p>
          <p className="mt-10 text-[11px] text-muted">© 2026 Foody. Made for good company.</p>
        </div>
        <div className="flex flex-col gap-4 text-[12px] text-coffee sm:flex-row sm:items-start sm:gap-8 lg:pt-1">
          <a className="transition-opacity hover:opacity-60" href="#how-it-works">How it works</a>
          <Link className="transition-opacity hover:opacity-60" to="/signup">Sign Up</Link>
          <Link className="transition-opacity hover:opacity-60" to="/login">Login</Link>
          <div className="mt-2 text-[11px] text-muted sm:ml-5 sm:mt-0">
            <a className="transition-opacity hover:opacity-60" href="#privacy">Privacy Policy</a>
            <span className="mx-2">·</span>
            <a className="transition-opacity hover:opacity-60" href="#terms">Terms of Use</a>
          </div>
        </div>
      </div>
    </footer>
  )
}
