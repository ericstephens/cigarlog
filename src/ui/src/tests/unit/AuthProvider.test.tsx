import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'

// userManager is created at module load, so the mock must exist before import
// and must be constructible (vitest 4+ rejects arrow functions with `new`).
const mockManager = vi.hoisted(() => ({
  getUser: vi.fn(),
  signinRedirect: vi.fn(),
  signoutRedirect: vi.fn(),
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

import { AuthProvider, useAuth } from '../../auth/AuthProvider'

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
