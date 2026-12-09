import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'

const mockManager = vi.hoisted(() => ({
  getUser: vi.fn(),
  signinRedirect: vi.fn(),
  signinResourceOwnerCredentials: vi.fn(),
  signoutRedirect: vi.fn(),
  events: { addUserLoaded: vi.fn(), addUserUnloaded: vi.fn(), removeUserLoaded: vi.fn() },
}))

const ctorArgs = vi.hoisted(() => [] as unknown[])

vi.mock('oidc-client-ts', () => ({
  UserManager: vi.fn(function (settings: unknown) {
    ctorArgs.push(settings)
    return mockManager
  }),
}))

import LoginPage from '../../routes/login'
import RegisterPage from '../../routes/register'

describe('login / register use redirect sign-in only', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockManager.signinRedirect.mockResolvedValue(undefined)
  })

  it('login page has no password field and redirects to the provider', () => {
    const { container } = render(<LoginPage />)
    expect(container.querySelector('input[type="password"]')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(mockManager.signinRedirect).toHaveBeenCalledWith()
    expect(mockManager.signinResourceOwnerCredentials).not.toHaveBeenCalled()
  })

  it('register page has no password field and asks the provider for sign-up', () => {
    const { container } = render(<RegisterPage />)
    expect(container.querySelector('input[type="password"]')).toBeNull()
    ctorArgs.length = 0
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }))
    expect(ctorArgs).toHaveLength(1)
    expect(ctorArgs[0]).toMatchObject({
      client_id: 'cigarlog',
      metadataSeed: {
        authorization_endpoint: 'http://localhost:8081/realms/cigarlog/protocol/openid-connect/registrations',
      },
    })
    expect(mockManager.signinRedirect).toHaveBeenCalledWith()
    expect(mockManager.signinResourceOwnerCredentials).not.toHaveBeenCalled()
  })
})
