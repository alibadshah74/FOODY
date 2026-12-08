import { useEffect, useState } from 'react'
import { useDispatch, useSelector } from 'react-redux'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { Avatar } from '../components/Avatar'
import { currentUser } from '../data/dashboardData'
import { DashboardLayout } from '../layouts/DashboardLayout'
import { clearLocalDemoSession, logoutDemoSession, persistDemoUser, updateUserProfile } from '../store/authSlice'
import { persistPreferences, setPreference } from '../store/settingsSlice'

const preferenceItems = [
  {
    key: 'turnReminders',
    label: 'Turn reminders',
    description: 'Get a reminder when it’s your turn to pay.',
  },
  {
    key: 'groupActivity',
    label: 'Group activity',
    description: 'Get notified when someone records a payment.',
  },
  {
    key: 'emailUpdates',
    label: 'Email updates',
    description: 'Get occasional news from Foody.',
  },
]

function ProfileCard({ user, avatar, onSave }) {
  const [isEditing, setIsEditing] = useState(false)
  const [draft, setDraft] = useState({ name: user.name, email: user.email })
  const [errors, setErrors] = useState({})
  const [message, setMessage] = useState('')

  useEffect(() => {
    setDraft({ name: user.name, email: user.email })
  }, [user.email, user.name])

  function handleChange(event) {
    setDraft((currentDraft) => ({ ...currentDraft, [event.target.name]: event.target.value }))
    setErrors((currentErrors) => ({ ...currentErrors, [event.target.name]: '' }))
    setMessage('')
  }

  function handleCancel() {
    setDraft({ name: user.name, email: user.email })
    setErrors({})
    setMessage('')
    setIsEditing(false)
  }

  function handleSubmit(event) {
    event.preventDefault()
    const nextErrors = {}
    const name = draft.name.trim()
    const email = draft.email.trim()

    if (name.length < 2) nextErrors.name = 'Enter your name.'
    if (!/^\S+@\S+\.\S+$/.test(email)) nextErrors.email = 'Enter a valid email address.'

    if (Object.keys(nextErrors).length > 0) {
      setErrors(nextErrors)
      return
    }

    onSave({ name, email, firstName: name.split(/\s+/)[0] })
    setMessage('Profile saved.')
    setIsEditing(false)
  }

  return (
    <section className="profile-settings-card profile-card" aria-labelledby="your-profile-heading">
      <h2 id="your-profile-heading">Your profile</h2>
      {isEditing ? (
        <form className="profile-edit-form" onSubmit={handleSubmit} noValidate>
          <div className="profile-edit-fields">
            <label>
              <span>Name</span>
              <input name="name" value={draft.name} onChange={handleChange} aria-invalid={Boolean(errors.name)} />
              {errors.name && <small role="alert">{errors.name}</small>}
            </label>
            <label>
              <span>Email</span>
              <input name="email" type="email" value={draft.email} onChange={handleChange} aria-invalid={Boolean(errors.email)} />
              {errors.email && <small role="alert">{errors.email}</small>}
            </label>
          </div>
          <div className="profile-edit-actions">
            <button type="submit" className="button-primary">Save changes</button>
            <button type="button" className="button-secondary" onClick={handleCancel}>Cancel</button>
          </div>
          {message && <p className="profile-settings-success" role="status">{message}</p>}
        </form>
      ) : (
        <>
          <div className="profile-summary">
            <div className="profile-summary-person">
              <Avatar src={avatar} name={user.name} sizeClass="h-16 w-16" />
              <div>
                <p>{user.name}</p>
                <span>{user.email}</span>
              </div>
            </div>
            <button type="button" className="profile-edit-button" onClick={() => setIsEditing(true)}>
              Edit profile
            </button>
          </div>
          {message && <p className="profile-settings-success" role="status">{message}</p>}
        </>
      )}
    </section>
  )
}

function PreferencesCard({ preferences, onToggle }) {
  return (
    <section className="profile-settings-card preferences-card" aria-labelledby="preferences-heading">
      <h2 id="preferences-heading">Preferences</h2>
      <div className="preferences-list">
        {preferenceItems.map((item) => {
          const isEnabled = Boolean(preferences[item.key])
          return (
            <div className="preference-row" key={item.key}>
              <div>
                <strong>{item.label}</strong>
                <span>{item.description}</span>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={isEnabled}
                aria-label={`${item.label}: ${isEnabled ? 'on' : 'off'}`}
                className={`profile-toggle${isEnabled ? ' is-on' : ''}`}
                onClick={() => onToggle(item.key, !isEnabled)}
              >
                <span aria-hidden="true" />
              </button>
            </div>
          )
        })}
      </div>
    </section>
  )
}

function AccountSettingsCard({ onLogout }) {
  const [message, setMessage] = useState('')

  return (
    <section className="profile-settings-card account-settings-card" aria-labelledby="account-settings-heading">
      <h2 id="account-settings-heading">Account settings</h2>
      <div className="account-settings-list">
        <div className="account-setting-row">
          <div>
            <strong>Password</strong>
            <span>Manage your sign-in password.</span>
          </div>
          <button type="button" onClick={() => setMessage('Password changes are unavailable in this frontend demo.')}>
            Change
          </button>
        </div>
        <div className="account-setting-row">
          <div>
            <strong>Help &amp; support</strong>
            <span>Get help with your account.</span>
          </div>
          <Link to="/help">Open</Link>
        </div>
      </div>
      <button type="button" className="profile-logout-button" onClick={onLogout}>Log out</button>
      {message && <p className="profile-settings-note" role="status">{message}</p>}
    </section>
  )
}

function PrivacyCard() {
  return (
    <aside className="profile-privacy-card">
      <h2>What friends can see</h2>
      <p>Your name and profile photo appear in your groups and alongside your payment records.</p>
    </aside>
  )
}

export function ProfileSettingsPage() {
  const dispatch = useDispatch()
  const navigate = useNavigate()
  const isAuthenticated = useSelector((state) => state.auth.isAuthenticated)
  const user = useSelector((state) => state.auth.user)
  const preferences = useSelector((state) => state.settings.preferences)
  const [loadState, setLoadState] = useState('loading')

  useEffect(() => {
    setLoadState('loading')
    const timeoutId = window.setTimeout(() => setLoadState('ready'), 100)
    return () => window.clearTimeout(timeoutId)
  }, [])

  useEffect(() => {
    persistPreferences(preferences)
  }, [preferences])

  if (!isAuthenticated) return <Navigate to="/login" replace />

  function handleSaveProfile(nextUser) {
    const updatedUser = { ...user, ...nextUser }
    dispatch(updateUserProfile(nextUser))
    persistDemoUser(updatedUser)
  }

  function handleToggle(key, value) {
    dispatch(setPreference({ key, value }))
  }

  function handleLogout() {
    clearLocalDemoSession()
    dispatch(logoutDemoSession())
    navigate('/login')
  }

  if (loadState === 'loading') {
    return (
      <DashboardLayout pageTitle="Account / Profile & settings">
        <div className="profile-settings-state" role="status" aria-live="polite" aria-busy="true">
          Loading profile settings…
        </div>
      </DashboardLayout>
    )
  }

  return (
    <DashboardLayout pageTitle="Account / Profile & settings">
      <div className="profile-settings-page">
        <section className="profile-settings-heading" aria-labelledby="profile-settings-title">
          <h1 id="profile-settings-title">Profile &amp; settings</h1>
          <p>Manage your Foody profile and choose which updates you receive.</p>
        </section>

        <div className="profile-settings-layout">
          <div className="profile-settings-main-column">
            <ProfileCard user={user} avatar={currentUser.avatar} onSave={handleSaveProfile} />
            <PreferencesCard preferences={preferences} onToggle={handleToggle} />
          </div>
          <div className="profile-settings-side-column">
            <AccountSettingsCard onLogout={handleLogout} />
            <PrivacyCard />
          </div>
        </div>
      </div>
    </DashboardLayout>
  )
}
