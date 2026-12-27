import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { UserManager, type User } from 'oidc-client-ts'
import { oidcConfig } from './OidcConfig'
import { announceLogout, loggedOutElsewhere, markSignedIn, onLogoutElsewhere } from './logoutSignal'

export const userManager = new UserManager(oidcConfig)

interface AuthContextValue {
  user: User | null
  isLoading: boolean
  isAuthenticated: boolean
  isLoggingOut: boolean
  login: () => Promise<void>
  logout: () => Promise<void>
  handleApiError: (error: unknown) => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isLoggingOut, setIsLoggingOut] = useState(false)

  const handleApiError = (error: unknown) => {
    // If we get a 401 from the API, clear the user and trigger re-auth
    if (error instanceof Response && error.status === 401) {
      setUser(null)
      userManager.clearStaleState()
      userManager.signinRedirect()
    }
  }

  const logout = async () => {
    // signoutRedirect clears the local user before it navigates to the IdP.
    // Without this flag RequireAuth sees "no user", goes to /login first and
    // cancels that navigation, so the IdP session survives.
    setIsLoggingOut(true)
    announceLogout()
    try {
      await userManager.signoutRedirect({
        id_token_hint: user?.id_token,
        post_logout_redirect_uri: oidcConfig.post_logout_redirect_uri,
        // Cognito's /logout needs client_id + logout_uri instead of the standard
        // OIDC parameters. Other providers ignore logout_uri.
        extraQueryParams: {
          client_id: oidcConfig.client_id,
          logout_uri: oidcConfig.post_logout_redirect_uri ?? '',
        },
      })
    } catch (err) {
      // IdP unreachable or misconfigured: still sign out locally, and tell the
      // user the IdP session may be alive (matters on shared machines).
      console.error('IdP sign-out failed', err)
      await userManager.removeUser()
      window.location.replace('/login?signout=incomplete')
    }
  }

  useEffect(() => {
    // Back/forward cache restores a page with its old in-memory user and token,
    // even after logout. Reload so auth state comes from sessionStorage again.
    const onPageShow = (e: PageTransitionEvent) => {
      if (e.persisted) window.location.reload()
    }
    window.addEventListener('pageshow', onPageShow)
    return () => window.removeEventListener('pageshow', onPageShow)
  }, [])

  useEffect(() => {
    // getUser() reads from sessionStorage — no network call, no redirect
    userManager.getUser().then(async (u) => {
      if (u && loggedOutElsewhere()) {
        await userManager.removeUser()
        u = null
      }
      // Treat expired users as logged out
      setUser(u && !u.expired ? u : null)
      setIsLoading(false)
    }).catch(() => {
      setUser(null)
      setIsLoading(false)
    })
    const loadedCb = (u: User) => {
      markSignedIn()
      setUser(u)
    }
    const unloadedCb = () => setUser(null)
    userManager.events.addUserLoaded(loadedCb)
    userManager.events.addUserUnloaded(unloadedCb)
    // removeUser raises userUnloaded, and RequireAuth then goes to /login
    const stopListening = onLogoutElsewhere(() => void userManager.removeUser())
    return () => {
      stopListening()
      userManager.events.removeUserLoaded(loadedCb)
      userManager.events.removeUserUnloaded(unloadedCb)
    }
  }, [])

  return (
    <AuthContext.Provider
      value={{
        user,
        isLoading,
        isAuthenticated: !!user && !user.expired,
        isLoggingOut,
        login: () => userManager.signinRedirect(),
        logout,
        handleApiError,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
