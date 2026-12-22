import { createRouter, createRootRoute, Outlet, Link } from '@tanstack/react-router'
import { LoginPage } from './routes/login'
import { RegisterPage } from './routes/register'
import { CallbackPage } from './routes/callback'
import { SettingsPage } from './routes/settings'
import { LoungesPage } from './routes/lounges'
import { BrandsPage } from './routes/brands'
import { FactoriesPage } from './routes/factories'
import { VitolasPage } from './routes/vitolas'
import { CigarsPage } from './routes/cigars'
import { SettingsPage } from './routes/settings'
import { AuthProvider, useAuth } from './auth/AuthProvider'

// Root layout with navigation
function RootLayout() {
  const { user, isAuthenticated, logout } = useAuth()
  return (
    <div className="min-h-screen bg-zinc-950 text-white">
      <header className="border-b border-zinc-800 bg-zinc-900/50 backdrop-blur-sm sticky top-0 z-50">
        <nav className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8" aria-label="Main navigation">
          <div className="flex h-16 items-center justify-between">
            <div className="flex items-center gap-8">
              <Link to="/" className="text-xl font-bold text-amber-500">
                CigarLog
              </Link>
              {isAuthenticated && (
                <div className="hidden md:flex items-center gap-6">
                  <Link to="/lounges" className="text-zinc-300 hover:text-white transition-colors">
                    Lounges
                  </Link>
                  <Link to="/brands" className="text-zinc-300 hover:text-white transition-colors">
                    Brands
                  </Link>
                  <Link to="/cigars" className="text-zinc-300 hover:text-white transition-colors">
                    Cigars
                  </Link>
                  <Link to="/factories" className="text-zinc-300 hover:text-white transition-colors">
                    Factories
                  </Link>
                  <Link to="/vitolas" className="text-zinc-300 hover:text-white transition-colors">
                    Vitolas
                  </Link>
                </div>
              )}
            </div>
            <div className="flex items-center gap-4">
              {isAuthenticated ? (
                <>
                  <span className="text-sm text-zinc-400 hidden sm:block">
                    {user?.displayName || user?.email}
                  </span>
                  <button
                    onClick={logout}
                    className="text-sm text-zinc-300 hover:text-white transition-colors"
                  >
                    Logout
                  </button>
                </>
              ) : (
                <div className="flex items-center gap-3">
                  <Link to="/login" className="text-sm text-zinc-300 hover:text-white transition-colors">
                    Login
                  </Link>
                  <Link
                    to="/register"
                    className="rounded-md bg-amber-500 px-4 py-2 text-sm font-medium text-zinc-950 hover:bg-amber-400 transition-colors"
                  >
                    Sign up
                  </Link>
                </div>
              )}
            </div>
          </div>
        </nav>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
        <Outlet />
      </main>
    </div>
  )
}

// Route tree
const rootRoute = createRootRoute({
  component: RootLayout,
})

const loginRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/login',
  component: LoginPage,
})

const registerRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/register',
  component: RegisterPage,
})

const callbackRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/callback',
  component: CallbackPage,
})

const loungesRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/lounges',
  component: LoungesPage,
})

const brandsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/brands',
  component: BrandsPage,
})

const factoriesRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/factories',
  component: FactoriesPage,
})

const vitolasRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/vitolas',
  component: VitolasPage,
})

const cigarsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/cigars',
  component: CigarsPage,
})

const settingsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/settings',
  component: SettingsPage,
})

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  beforeLoad: () => {
    return { redirect: '/lounges' }
  },
})

const routeTree = rootRoute.addChildren([
  indexRoute,
  loginRoute,
  registerRoute,
  callbackRoute,
  loungesRoute,
  brandsRoute,
  factoriesRoute,
  vitolasRoute,
  cigarsRoute,
  settingsRoute,
])

export const router = createRouter({ routeTree })

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}