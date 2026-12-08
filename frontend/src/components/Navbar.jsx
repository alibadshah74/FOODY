import { Link } from 'react-router-dom'

export function Navbar() {
  return (
    <header className="relative z-10">
      <div className="site-shell flex h-[84px] items-center justify-between lg:h-[104px]">
        <Link className="font-display text-[30px] font-semibold tracking-[-0.06em] text-espresso lg:text-[34px]" to="/">
          Foody.
        </Link>

        <nav className="flex items-center gap-7 text-[13px] font-medium text-coffee lg:gap-9">
          <a className="hidden transition-opacity hover:opacity-60 lg:inline" href="#how-it-works">
            How it works
          </a>
          <a className="hidden transition-opacity hover:opacity-60 lg:inline" href="#why-foody">
            Why Foody
          </a>
          <Link className="transition-opacity hover:opacity-60" to="/login">
            Login
          </Link>
          <Link className="nav-cta hidden rounded-[10px] bg-coffee px-6 py-4 font-semibold transition-colors hover:bg-espresso focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-coffee sm:inline-flex" to="/signup">
            Get Started
          </Link>
        </nav>
      </div>
    </header>
  )
}
