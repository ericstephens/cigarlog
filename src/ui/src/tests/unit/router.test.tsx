import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { RouterProvider } from '@tanstack/react-router'
import { router } from '../../router'

vi.mock('../../auth/AuthProvider', () => ({
  useAuth: () => ({
    user: { access_token: 'test-token', expired: false, profile: {} },
    isLoading: false,
    isAuthenticated: true,
    logout: vi.fn(),
  }),
  userManager: {},
}))

describe('router', () => {
  it('redirects / to the lounges page, with one menu and one logout button', async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    )
    expect(await screen.findByRole('heading', { name: 'Lounges' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/lounges')
    expect(screen.getAllByRole('navigation')).toHaveLength(1)
    expect(screen.getAllByRole('button', { name: /log ?out/i })).toHaveLength(1)
  })
})
