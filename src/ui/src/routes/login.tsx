import { useState } from 'react'
import { userManager } from '../auth/AuthProvider'
import { Button } from '../components/ui/Button'

// Credentials are entered on the identity provider's page (Keycloak / Cognito
// hosted UI), never in this app. Authorization code + PKCE via redirect.
export default function LoginPage() {
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  const signoutIncomplete =
    new URLSearchParams(window.location.search).get('signout') === 'incomplete'

  async function signIn() {
    setError(null)
    setLoading(true)
    try {
      await userManager.signinRedirect()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      setLoading(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-zinc-950 px-4">
      <div className="w-full max-w-sm">
        <div className="mb-8 text-center">
          <h1 className="text-3xl font-bold text-white">Cigar Log</h1>
          <p className="mt-2 text-sm text-zinc-400">Sign in to your account</p>
        </div>

        {signoutIncomplete && (
          <p role="alert" className="mb-4 text-xs text-red-400">
            You are signed out of Cigar Log, but we could not confirm that your session with the
            sign-in service ended. On a shared computer, sign in again, then log out.
          </p>
        )}

        {error && <p className="mb-4 text-xs text-red-400">{error}</p>}

        <Button onClick={() => void signIn()} disabled={loading} className="w-full py-2.5">
          {loading ? 'Redirecting…' : 'Sign in'}
        </Button>

        <p className="mt-6 text-center text-sm text-zinc-500">
          New here?{' '}
          <a href="/register" className="text-amber-500 hover:underline">
            Create an account
          </a>
        </p>
      </div>
    </div>
  )
}
