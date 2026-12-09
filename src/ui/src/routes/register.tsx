import { useState } from 'react'
import { UserManager } from 'oidc-client-ts'
import { userManager } from '../auth/AuthProvider'
import { oidcConfig, signupEndpoint } from '../auth/OidcConfig'
import { Button } from '../components/ui/Button'

// Same client and storage as userManager, so /callback completes the flow;
// only the authorization endpoint points at the provider's sign-up form.
function signupManager(): UserManager {
  if (!signupEndpoint) return userManager
  return new UserManager({ ...oidcConfig, metadataSeed: { authorization_endpoint: signupEndpoint } })
}

export default function RegisterPage() {
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  async function signUp() {
    setError(null)
    setLoading(true)
    try {
      await signupManager().signinRedirect()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Registration failed.')
      setLoading(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-zinc-950 px-4">
      <div className="w-full max-w-sm">
        <div className="mb-8 text-center">
          <h1 className="text-3xl font-bold text-white">Cigar Log</h1>
          <p className="mt-2 text-sm text-zinc-400">Create your account</p>
        </div>

        {error && <p className="mb-4 text-xs text-red-400">{error}</p>}

        <Button onClick={() => void signUp()} disabled={loading} className="w-full py-2.5">
          {loading ? 'Redirecting…' : 'Create account'}
        </Button>

        <p className="mt-6 text-center text-sm text-zinc-500">
          Already have an account?{' '}
          <a href="/login" className="text-amber-500 hover:underline">
            Sign in
          </a>
        </p>
      </div>
    </div>
  )
}
