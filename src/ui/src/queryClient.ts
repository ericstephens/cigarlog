import { MutationCache, QueryCache, QueryClient } from '@tanstack/react-query'
import { UnauthorizedError } from './api/client'
import { userManager } from './auth/AuthProvider'

const MAX_RETRIES = 3 // the TanStack Query default

// removeUser raises userUnloaded, and RequireAuth then goes to /login. It does
// not start a new sign-in by itself: if the API rejects every token (for example
// a wrong audience), that would loop between the app and the identity provider.
function signOutIfUnauthorized(error: unknown) {
  if (error instanceof UnauthorizedError) void userManager.removeUser()
}

/** All API calls go through this client, so every 401 is handled here. */
export function createQueryClient(): QueryClient {
  return new QueryClient({
    queryCache: new QueryCache({ onError: signOutIfUnauthorized }),
    mutationCache: new MutationCache({ onError: signOutIfUnauthorized }),
    defaultOptions: {
      queries: {
        // The same token gets the same 401, so a retry only delays /login
        retry: (failures, error) =>
          !(error instanceof UnauthorizedError) && failures < MAX_RETRIES,
      },
    },
  })
}
