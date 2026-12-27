import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, waitFor, act } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClientProvider } from '@tanstack/react-query'
import { http, HttpResponse } from 'msw'
import { server } from '../mocks/server'
import { mockAdminUser } from '../mocks/handlers'

// Real AuthProvider and RequireAuth; only the OIDC library is mocked.
const mockManager = vi.hoisted(() => ({
  getUser: vi.fn(),
  signinRedirect: vi.fn(),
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

import { AuthProvider } from '../../auth/AuthProvider'
import { createQueryClient } from '../../queryClient'
import BrandsPage from '../../routes/brands'

const expired = () => HttpResponse.json({ detail: 'Token has expired' }, { status: 401 })

describe('API answers 401', () => {
  const replace = vi.fn()

  function renderBrands() {
    render(
      <QueryClientProvider client={createQueryClient()}>
        <AuthProvider>
          <BrandsPage />
        </AuthProvider>
      </QueryClientProvider>,
    )
  }

  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    sessionStorage.clear()
    vi.stubGlobal('location', { ...window.location, pathname: '/brands', search: '', replace })
    mockManager.getUser.mockResolvedValue({ access_token: 'token', expired: false, profile: {} })
    // oidc-client-ts raises userUnloaded when it removes the user
    mockManager.removeUser.mockImplementation(async () => {
      act(() => mockManager.events.addUserUnloaded.mock.calls.forEach(([cb]) => cb()))
    })
  })

  afterEach(() => vi.unstubAllGlobals())

  it('goes to /login when a list request is rejected, without a new sign-in', async () => {
    server.use(http.get('*/v1/brands', expired))
    renderBrands()
    await waitFor(() => expect(replace).toHaveBeenCalledWith('/login'))
    expect(mockManager.removeUser).toHaveBeenCalled()
    expect(mockManager.signinRedirect).not.toHaveBeenCalled()
    expect(screen.queryByText(/No brands yet/)).not.toBeInTheDocument()
  })

  it('goes to /login when a save is rejected', async () => {
    server.use(
      http.get('*/v1/me', () => HttpResponse.json(mockAdminUser)),
      http.post('*/v1/brands', expired),
    )
    const user = userEvent.setup()
    renderBrands()
    await user.click(await screen.findByRole('button', { name: /new brand/i }))
    await user.type(screen.getAllByRole('textbox')[0], 'Padron')
    await user.click(screen.getByRole('button', { name: /create brand/i }))
    await waitFor(() => expect(replace).toHaveBeenCalledWith('/login'))
  })

  it('stays signed in on other errors', async () => {
    server.use(
      http.get('*/v1/me', () => HttpResponse.json(mockAdminUser)),
      http.post('*/v1/brands', () => HttpResponse.json({ detail: 'no' }, { status: 403 })),
    )
    const user = userEvent.setup()
    renderBrands()
    await user.click(await screen.findByRole('button', { name: /new brand/i }))
    await user.type(screen.getAllByRole('textbox')[0], 'Padron')
    await user.click(screen.getByRole('button', { name: /create brand/i }))
    expect(await screen.findByText(/403/)).toBeInTheDocument()
    expect(mockManager.removeUser).not.toHaveBeenCalled()
    expect(replace).not.toHaveBeenCalled()
  })
})
