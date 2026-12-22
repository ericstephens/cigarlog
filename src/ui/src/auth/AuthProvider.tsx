import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { UserManager, type User } from 'oidc-client-ts'
import { oidcConfig } from './OidcConfig'

export const userManager = new UserManager(oidcConfig)

interface AuthContextValue {
  user: User | null
  isLoading: boolean
  isAuthenticated: boolean
  login: () => Promise<void>
  logout: () => Promise<void>
  handleApiError: (error: unknown) => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [isLoading, setIsLoading] = useState(true)

  const handleApiError = (error: unknown) => {
    // If we get a 401 from the API, clear the user and trigger re-auth
    if (error instanceof Response && error.status === 401) {
      setUser(null)
      userManager.clearStaleState()
      userManager.signinRedirect()
    }
  }

  const logout = async () => {
    await userManager.signoutRedirect({
      // End the IdP session as well (not just the local session)
      id_token_hint: user?.id_token,
      post_logout_redirect_uri: oidcConfig.post_logout_redirect_uri,
    })
    setUser(null)
  }

  useEffect(() => {
    // getUser() reads from sessionStorage — no network call, no redirect
    userManager.getUser().then((u) => {
      // Treat expired users as logged out
      setUser(u && !u.expired ? u : null)
      setIsLoading(false)
    }).catch(() => {
      setUser(null)
      setIsLoading(false)
    })
    const loadedCb = (u: User) => setUser(u)
    const unloadedCb = () => setUser(null)
    userManager.events.addUserLoaded(loadedCb)
    userManager.events.addUserUnloaded(unloadedCb)
    return () => {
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
