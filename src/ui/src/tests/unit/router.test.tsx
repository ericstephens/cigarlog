import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { RouterProvider } from '@tanstack/react-router'
import { router } from '../../router'

vi.mock('../../auth/AuthProvider', () => ({
  useAuth: () => ({ user: null, isLoading: false, isAuthenticated: false, logout: vi.fn() }),
  userManager: {},
}))
vi.mock('../../routes/lounges', () => ({ default: () => <p>Lounges page</p> }))

describe('router', () => {
  it('redirects / to the lounges page', async () => {
    render(<RouterProvider router={router} />)
    expect(await screen.findByText('Lounges page')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/lounges')
  })
})
