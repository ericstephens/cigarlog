import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, waitFor, act } from '@testing-library/react'

// userManager is created at module load, so the mock must exist before import
// and must be constructible (vitest 4+ rejects arrow functions with `new`).
const mockManager = vi.hoisted(() => ({
  getUser: vi.fn(),
  signinRedirect: vi.fn(),
  signoutRedirect: vi.fn(),
  removeUser: vi.fn(),
  events: {
    addUserLoaded: vi.fn(),
    addUserUnloaded: vi.fn(),
    removeUserLoaded: vi.fn(),
    removeUserUnloaded: vi.fn(),
  },
}))

vi.mock('oidc-client-ts', () => ({
  UserManager: vi.fn(function () {
    return mockManager
  }),
}))

import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AuthProvider, useAuth } from '../../auth/AuthProvider'
import { RequireAuth } from '../../auth/RequireAuth'
import { Sidebar } from '../../components/Sidebar'

function ShowAuth() {
  const { isAuthenticated } = useAuth()
  return <div>{isAuthenticated ? 'authenticated' : 'not-authenticated'}</div>
}

describe('AuthProvider', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockManager.getUser.mockResolvedValue(null)
  })

  it('reports not authenticated when no user', async () => {
    render(
      <AuthProvider>
        <ShowAuth />
      </AuthProvider>,
    )
    expect(await screen.findByText('not-authenticated')).toBeInTheDocument()
  })

  it('exposes login() that calls signinRedirect', () => {
    function TriggerLogin() {
      const { login } = useAuth()
      return <button onClick={() => void login()}>login</button>
    }
    render(
      <AuthProvider>
        <TriggerLogin />
      </AuthProvider>,
    )
    fireEvent.click(screen.getByRole('button'))
    expect(mockManager.signinRedirect).toHaveBeenCalled()
  })
})

describe('logout from the sidebar', () => {
  const replace = vi.fn()

  async function renderAndLogOut() {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <AuthProvider>
          <RequireAuth>
            <Sidebar />
          </RequireAuth>
        </AuthProvider>
      </QueryClientProvider>,
    )
    fireEvent.click(await screen.findByRole('button', { name: /log out/i }))
  }

  beforeEach(() => {
    vi.clearAllMocks()
    vi.stubGlobal('location', { ...window.location, pathname: '/lounges', replace })
    // No access_token, so the sidebar does not call the API.
    mockManager.getUser.mockResolvedValue({ id_token: 'id-token', expired: false, profile: {} })
  })

  afterEach(() => vi.unstubAllGlobals())

  it('ends the IdP session, with the parameters Keycloak and Cognito need', async () => {
    mockManager.signoutRedirect.mockResolvedValue(undefined)
    await renderAndLogOut()
    expect(mockManager.signoutRedirect).toHaveBeenCalledWith(
      expect.objectContaining({
        id_token_hint: 'id-token',
        post_logout_redirect_uri: expect.any(String),
        extraQueryParams: { client_id: 'cigarlog', logout_uri: expect.stringMatching(/^http/) },
      }),
    )
  })

  it('does not go to /login while the IdP redirect is pending', async () => {
    mockManager.signoutRedirect.mockReturnValue(new Promise(() => {}))
    await renderAndLogOut()
    // oidc-client-ts unloads the user before it navigates.
    act(() => mockManager.events.addUserUnloaded.mock.calls[0][0]())
    expect(await screen.findByText('Signing out…')).toBeInTheDocument()
    expect(replace).not.toHaveBeenCalled()
  })

  it('reloads a page restored from the back/forward cache', () => {
    const reload = vi.fn()
    vi.stubGlobal('location', { ...window.location, reload })
    render(<AuthProvider>x</AuthProvider>)
    window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: false }))
    expect(reload).not.toHaveBeenCalled()
    window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))
    expect(reload).toHaveBeenCalled()
  })

  it('signs out locally and warns when the IdP is unreachable', async () => {
    mockManager.signoutRedirect.mockRejectedValue(new Error('network'))
    vi.spyOn(console, 'error').mockImplementation(() => {})
    await renderAndLogOut()
    await waitFor(() => expect(replace).toHaveBeenCalledWith('/login?signout=incomplete'))
    expect(mockManager.removeUser).toHaveBeenCalled()
  })
})
