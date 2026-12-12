import { useEffect, useRef, useState } from 'react'
import { useDispatch, useSelector } from 'react-redux'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { Avatar } from '../components/Avatar'
import { ProfileSkeleton } from '../components/skeletons/PageSkeletons'
import { DashboardLayout } from '../layouts/DashboardLayout'
import { isFresh } from '../services/cache'
import { authApi, getApiError, clearCsrfToken } from '../services/api'
import { sessionEnded, userProfileUpdated } from '../store/authSlice'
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

const PROFILE_IMAGE_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp'])
const PROFILE_IMAGE_MAX_SIZE = 5 * 1024 * 1024

function ProfilePhotoControl({ user, onSave }) {
  const inputRef = useRef(null)
  const [selectedFile, setSelectedFile] = useState(null)
  const [preview, setPreview] = useState(user.profile_image ?? null)
  const [isSaving, setIsSaving] = useState(false)
  const [progress, setProgress] = useState(0)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  useEffect(() => {
    if (!selectedFile) setPreview(user.profile_image ?? null)
  }, [selectedFile, user.profile_image])

  useEffect(() => {
    if (!selectedFile) return undefined
    const objectUrl = URL.createObjectURL(selectedFile)
    setPreview(objectUrl)
    return () => URL.revokeObjectURL(objectUrl)
  }, [selectedFile])

  function handleFileChange(event) {
    const file = event.target.files?.[0]
    if (!file) return
    setError('')
    setMessage('')
    if (!PROFILE_IMAGE_TYPES.has(file.type)) {
      setError('Choose a JPEG, PNG, or WebP image.')
      event.target.value = ''
      return
    }
    if (file.size > PROFILE_IMAGE_MAX_SIZE) {
      setError('Profile photos must be 5 MB or smaller.')
      event.target.value = ''
      return
    }
    setSelectedFile(file)
  }

  function handleCancel() {
    setSelectedFile(null)
    setError('')
    setMessage('')
    setProgress(0)
    if (inputRef.current) inputRef.current.value = ''
  }

  async function handleSave() {
    if (!selectedFile || isSaving) return
    const formData = new FormData()
    formData.append('profile_image', selectedFile)
    setIsSaving(true)
    setError('')
    setMessage('')
    setProgress(0)
    try {
      await onSave(formData, {
        onUploadProgress: (event) => {
          if (event.total) setProgress(Math.round((event.loaded / event.total) * 100))
        },
      })
      setSelectedFile(null)
      setProgress(100)
      setMessage('Profile photo updated.')
      if (inputRef.current) inputRef.current.value = ''
    } catch (saveError) {
      setError(getApiError(saveError, 'Profile photo could not be saved.').message)
    } finally {
      setIsSaving(false)
    }
  }

  async function handleRemove() {
    if (!user.profile_image || isSaving) return
    setIsSaving(true)
    setError('')
    setMessage('')
    try {
      await onSave({ profile_image: null })
      handleCancel()
      setMessage('Profile photo removed.')
    } catch (removeError) {
      setError(getApiError(removeError, 'Profile photo could not be removed.').message)
    } finally {
      setIsSaving(false)
    }
  }

  return (
    <div className="profile-photo-control">
      <Avatar src={preview} name={user.name} sizeClass="h-16 w-16" />
      <div className="profile-photo-actions">
        <div>
          <strong>Profile photo</strong>
          <span>JPEG, PNG, or WebP up to 5 MB.</span>
        </div>
        <input ref={inputRef} type="file" accept="image/jpeg,image/png,image/webp" onChange={handleFileChange} className="sr-only" />
        <div className="profile-photo-buttons">
          <button type="button" className="profile-edit-button" onClick={() => inputRef.current?.click()} disabled={isSaving}>
            {selectedFile ? 'Choose another' : user.profile_image ? 'Change photo' : 'Upload photo'}
          </button>
          {selectedFile && <><button type="button" className="button-primary" onClick={handleSave} disabled={isSaving}>{isSaving ? `Uploading ${progress}%` : 'Save photo'}</button><button type="button" className="button-secondary" onClick={handleCancel} disabled={isSaving}>Cancel</button></>}
          {!selectedFile && user.profile_image && <button type="button" className="button-secondary" onClick={handleRemove} disabled={isSaving}>{isSaving ? 'Removing...' : 'Remove'}</button>}
        </div>
        {(error || message) && <p className={error ? 'profile-photo-error' : 'profile-settings-success'} role={error ? 'alert' : 'status'}>{error || message}</p>}
      </div>
    </div>
  )
}

function ProfileCard({ user, onSave, onPhotoSave }) {
  const [isEditing, setIsEditing] = useState(false)
  const [draft, setDraft] = useState({ name: user.name, email: user.email })
  const [errors, setErrors] = useState({})
  const [message, setMessage] = useState('')
  const [isSaving, setIsSaving] = useState(false)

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

    setIsSaving(true)
    onSave({ name })
      .then(() => {
        setMessage('Profile saved.')
        setIsEditing(false)
      })
      .catch((error) => {
        const apiError = getApiError(error, 'Profile could not be saved.')
        setErrors((currentErrors) => ({ ...currentErrors, ...apiError.fields }))
        setMessage(apiError.message)
      })
      .finally(() => setIsSaving(false))
  }

  return (
    <section className="profile-settings-card profile-card" aria-labelledby="your-profile-heading">
      <h2 id="your-profile-heading">Your profile</h2>
      {isEditing ? (
        <form className="profile-edit-form" onSubmit={handleSubmit} noValidate>
          <ProfilePhotoControl user={user} onSave={onPhotoSave} />
          <div className="profile-edit-fields">
            <label>
              <span>Name</span>
              <input name="name" value={draft.name} onChange={handleChange} aria-invalid={Boolean(errors.name)} />
              {errors.name && <small role="alert">{errors.name}</small>}
            </label>
            <label>
              <span>Email</span>
                <input name="email" type="email" value={draft.email} readOnly aria-readonly="true" />
              {errors.email && <small role="alert">{errors.email}</small>}
            </label>
          </div>
          <div className="profile-edit-actions">
            <button type="submit" disabled={isSaving} className="button-primary">{isSaving ? 'Saving…' : 'Save changes'}</button>
            <button type="button" disabled={isSaving} className="button-secondary" onClick={handleCancel}>Cancel</button>
          </div>
          {message && <p className="profile-settings-success" role="status">{message}</p>}
        </form>
      ) : (
        <>
          <div className="profile-summary">
            <div className="profile-summary-person">
              <Avatar src={user.profile_image} name={user.name} sizeClass="h-16 w-16" />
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

function AccountSettingsCard({ onLogout, onChangePassword }) {
  const [message, setMessage] = useState('')
  const [isChangingPassword, setIsChangingPassword] = useState(false)
  const [isSavingPassword, setIsSavingPassword] = useState(false)
  const [passwords, setPasswords] = useState({ current: '', next: '', confirmation: '' })

  async function handlePasswordSubmit(event) {
    event.preventDefault()
    if (!passwords.current || passwords.next.length < 8 || passwords.next !== passwords.confirmation) {
      setMessage('Enter your current password, a new password of at least 8 characters, and matching confirmation.')
      return
    }
    setIsSavingPassword(true)
    setMessage('')
    try {
      await onChangePassword({
        current_password: passwords.current,
        new_password: passwords.next,
        new_password_confirmation: passwords.confirmation,
      })
      setPasswords({ current: '', next: '', confirmation: '' })
      setIsChangingPassword(false)
      setMessage('Password changed. Please log in again.')
    } catch (error) {
      setMessage(getApiError(error, 'Password could not be changed.').message)
    } finally {
      setIsSavingPassword(false)
    }
  }

  return (
    <section className="profile-settings-card account-settings-card" aria-labelledby="account-settings-heading">
      <h2 id="account-settings-heading">Account settings</h2>
      <div className="account-settings-list">
        <div className="account-setting-row">
          <div>
            <strong>Password</strong>
            <span>Manage your sign-in password.</span>
          </div>
          <button type="button" onClick={() => { setMessage(''); setIsChangingPassword((current) => !current) }}>
            {isChangingPassword ? 'Cancel' : 'Change'}
          </button>
        </div>
        {isChangingPassword && (
          <form className="mt-4 space-y-3" onSubmit={handlePasswordSubmit} noValidate>
            <input aria-label="Current password" type="password" placeholder="Current password" value={passwords.current} onChange={(event) => setPasswords((current) => ({ ...current, current: event.target.value }))} />
            <input aria-label="New password" type="password" placeholder="New password" value={passwords.next} onChange={(event) => setPasswords((current) => ({ ...current, next: event.target.value }))} />
            <input aria-label="Confirm new password" type="password" placeholder="Confirm new password" value={passwords.confirmation} onChange={(event) => setPasswords((current) => ({ ...current, confirmation: event.target.value }))} />
            <button type="submit" disabled={isSavingPassword} className="button-primary">{isSavingPassword ? 'Saving…' : 'Update password'}</button>
          </form>
        )}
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
  const profileLoadedAt = useSelector((state) => state.auth.profileLoadedAt)
  const preferences = useSelector((state) => state.settings.preferences)
  const [loadState, setLoadState] = useState(() => (user ? 'ready' : 'loading'))
  const [loadError, setLoadError] = useState('')

  useEffect(() => {
    if (!user || isFresh(profileLoadedAt)) return undefined
    let isActive = true
    authApi.profile()
      .then((profile) => {
        if (isActive) {
          dispatch(userProfileUpdated(profile))
          setLoadState('ready')
        }
      })
      .catch((error) => {
        if (!isActive) return
        const apiError = getApiError(error, 'Profile could not be loaded.')
        setLoadError(apiError.message)
        if (!user) setLoadState('error')
      })
    return () => {
      isActive = false
    }
  }, [dispatch, profileLoadedAt, user])

  useEffect(() => {
    persistPreferences(preferences)
  }, [preferences])

  if (!isAuthenticated) return <Navigate to="/login" replace />

  function handleSaveProfile(nextUser) {
    return authApi.updateProfile(nextUser).then((profile) => {
      dispatch(userProfileUpdated(profile))
    })
  }

  async function handleChangePassword(payload) {
    await authApi.changePassword(payload)
    clearCsrfToken()
    dispatch(sessionEnded())
    navigate('/login', { replace: true, state: { message: 'Password changed. Log in again with your new password.' } })
  }

  function handleToggle(key, value) {
    dispatch(setPreference({ key, value }))
  }

  async function handleLogout() {
    try {
      await authApi.logout()
    } finally {
      clearCsrfToken()
      dispatch(sessionEnded())
      navigate('/login', { replace: true })
    }
  }

  if (loadState === 'loading') {
    return (
      <DashboardLayout pageTitle="Account / Profile & settings">
        <ProfileSkeleton />
      </DashboardLayout>
    )
  }

  if (loadState === 'error') {
    return (
      <DashboardLayout pageTitle="Account / Profile & settings">
        <div className="profile-settings-state" role="alert">{loadError}</div>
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
            <ProfileCard user={user} onSave={handleSaveProfile} onPhotoSave={handleSaveProfile} />
            <PreferencesCard preferences={preferences} onToggle={handleToggle} />
          </div>
          <div className="profile-settings-side-column">
            <AccountSettingsCard onLogout={handleLogout} onChangePassword={handleChangePassword} />
            <PrivacyCard />
          </div>
        </div>
      </div>
    </DashboardLayout>
  )
}
