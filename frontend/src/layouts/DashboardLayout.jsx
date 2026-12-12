import { useDispatch, useSelector } from 'react-redux'
import { Link, NavLink, useNavigate } from 'react-router-dom'
import { Avatar } from '../components/Avatar'
import { authApi, clearCsrfToken } from '../services/api'
import { sessionEnded } from '../store/authSlice'

const navItems = [
  { label: 'Dashboard', to: '/dashboard' },
  { label: 'Friends', to: '/friends' },
  { label: 'Groups', to: '/groups' },
  { label: 'Payments', to: '/payments' },
]

function getNavLinkClass(isActive, variant) {
  if (variant === 'sidebar') {
    return isActive
      ? 'block rounded-[10px] bg-soft-beige px-4 py-2.5 text-[13px] font-semibold text-espresso transition-colors'
      : 'block rounded-[10px] px-4 py-2.5 text-[13px] font-medium text-muted transition-colors hover:bg-cream/60 hover:text-espresso'
  }

  return isActive
    ? 'block rounded-[10px] bg-soft-beige px-2 py-2 text-center text-[12px] font-semibold text-espresso transition-colors sm:text-[13px]'
    : 'block rounded-[10px] px-2 py-2 text-center text-[12px] font-medium text-muted transition-colors hover:text-espresso sm:text-[13px]'
}

/**
 * Shared authenticated application shell for Foody:
 * - Mobile & Tablet: white top bar with Foody logo, profile avatar, and horizontal tab bar.
 * - Desktop (lg+): fixed-height white left sidebar + top bar with Overview and user profile.
 */
export function DashboardLayout({ pageTitle = 'Overview', activeNav, children }) {
  const dispatch = useDispatch()
  const navigate = useNavigate()
  const authUser = useSelector((state) => state.auth.user)

  async function handleLogout() {
    try {
      await authApi.logout()
    } finally {
      clearCsrfToken()
      dispatch(sessionEnded())
      navigate('/login', { replace: true })
    }
  }

  return (
    <div className="min-h-screen bg-cream text-espresso lg:grid lg:grid-cols-[240px_minmax(0,1fr)]">
      {/* Desktop Left Sidebar */}
      <aside className="hidden border-r border-[#efe4d6]/80 bg-white px-6 py-7 lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col lg:justify-between">
        <div>
          <Link
            to="/dashboard"
            className="inline-block font-display text-[32px] font-bold leading-none tracking-[-0.06em] text-espresso"
          >
            Foody.
          </Link>

          <nav aria-label="Dashboard navigation" className="mt-9 space-y-1.5">
            {navItems.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === '/dashboard'}
                className={({ isActive }) => getNavLinkClass(activeNav ? activeNav === item.label : isActive, 'sidebar')}
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
        </div>

        <div>
          <div className="rounded-[14px] bg-[#f7efe4] p-4">
            <p className="font-display text-[17px] leading-[1.2] tracking-[-0.03em] text-espresso">
              A fair turn.
              <br />
              A fuller table.
            </p>
            <p className="mt-2 text-[11px] leading-[1.4] text-muted">
              Let&apos;s eat together.
              <br />
              Take turns fairly.
            </p>
          </div>

          <div className="mt-5 flex flex-col items-start gap-2.5 px-2 text-[12px] font-medium text-muted">
            <Link
              to="/help"
              className="transition-colors hover:text-espresso focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-coffee"
            >
              Help &amp; support
            </Link>
            <button
              type="button"
              onClick={handleLogout}
              className="cursor-pointer transition-colors hover:text-espresso focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-coffee"
            >
              Log out
            </button>
          </div>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex min-w-0 flex-col bg-cream">
        {/* Mobile & Tablet Top Header */}
        <header className="min-w-0 border-b border-[#efe4d6]/70 bg-white lg:hidden">
          <div className="mx-auto w-full min-w-0 max-w-[920px] px-6 pt-6 sm:px-8">
            <div className="flex min-w-0 items-center justify-between pb-5">
              <Link
                to="/dashboard"
                className="font-display text-[28px] font-bold leading-none tracking-[-0.06em] text-espresso sm:text-[30px]"
              >
                Foody.
              </Link>

              <Link
                to="/profile"
                aria-label="Open profile and settings"
                className="rounded-full focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-coffee"
              >
                <Avatar src={authUser.profile_image} name={authUser.name} sizeClass="h-9 w-9" />
              </Link>
            </div>

            <nav aria-label="Mobile navigation" className="grid w-full min-w-0 grid-cols-4 gap-1.5 pb-[19px] sm:gap-4">
              {navItems.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === '/dashboard'}
                  className={({ isActive }) => getNavLinkClass(activeNav ? activeNav === item.label : isActive, 'topbar')}
                >
                  {item.label}
                </NavLink>
              ))}
            </nav>
          </div>
        </header>

        {/* Desktop Top Bar */}
        <header className="hidden items-center justify-between border-b border-[#efe4d6]/80 bg-white px-10 py-6 lg:flex">
          <p className="text-[13px] font-medium text-muted">{pageTitle}</p>

          <Link
            to="/profile"
            aria-label="Open profile and settings"
            className="flex items-center gap-3 rounded-full pr-1 transition-opacity hover:opacity-80 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-coffee"
          >
            <Avatar src={authUser.profile_image} name={authUser.name} sizeClass="h-9 w-9" />
            <span className="text-[13px] font-semibold text-espresso">{authUser.name}</span>
          </Link>
        </header>

        {/* Page Content */}
        <main className="mx-auto w-full min-w-0 max-w-[920px] flex-1 px-6 pb-10 pt-5 sm:px-8 sm:pt-6 lg:mx-0 lg:max-w-[1160px] lg:px-10 lg:py-8">
          <p className="mb-5 text-[11px] font-medium text-muted sm:mb-6 sm:text-[12px] lg:hidden">
            {pageTitle}
          </p>
          {children}
        </main>
      </div>
    </div>
  )
}
