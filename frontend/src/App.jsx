import { AppRoutes } from './routes/AppRoutes'
import { useEffect } from 'react'
import { useDispatch, useSelector } from 'react-redux'
import { authApi, getApiError, setSessionExpiredHandler } from './services/api'
import {
  authenticationFailed,
  authenticationInitialized,
  authenticationStarted,
  sessionEnded,
} from './store/authSlice'

function App() {
  const dispatch = useDispatch()
  const isInitialized = useSelector((state) => state.auth.isInitialized)

  useEffect(() => {
    dispatch(authenticationStarted())
    const unregisterSessionHandler = setSessionExpiredHandler(() => {
      dispatch(sessionEnded())
    })
    let isActive = true

    authApi.verify()
      .then((user) => {
        if (isActive) dispatch(authenticationInitialized({ user }))
      })
      .catch((error) => {
        if (!isActive) return
        const apiError = getApiError(error, 'Your session could not be restored.')
        if (error.response?.status === 401) {
          dispatch(authenticationInitialized({ user: null }))
        } else {
          dispatch(authenticationFailed(apiError.message))
        }
      })

    return () => {
      isActive = false
      unregisterSessionHandler()
    }
  }, [dispatch])

  if (!isInitialized) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-cream px-6 text-center text-sm text-muted">
        Restoring your Foody session…
      </main>
    )
  }

  return <AppRoutes />
}

export default App
