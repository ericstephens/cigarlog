import { useEffect, type ReactNode } from 'react'
import { useAuth } from './AuthProvider'

export function RequireAuth({ children }: { children: ReactNode }) {
  const { isAuthenticated, isLoading, isLoggingOut } = useAuth()

  useEffect(() => {
    if (!isLoading && !isLoggingOut && !isAuthenticated) {
      window.location.replace('/login')
    }
  }, [isLoading, isLoggingOut, isAuthenticated])

  if (isLoading || isLoggingOut) {
    return (
      <div className="flex h-screen items-center justify-center bg-zinc-950 text-zinc-400">
        {isLoggingOut ? 'Signing out…' : 'Loading…'}
      </div>
    )
  }
  if (!isAuthenticated) return null
  return <>{children}</>
}
