import { createRouter, createRootRoute, createRoute, redirect } from '@tanstack/react-router'
import LoginPage from './routes/login'
import RegisterPage from './routes/register'
import CallbackPage from './routes/callback'
import LoungesPage from './routes/lounges'
import BrandsPage from './routes/brands'
import FactoriesPage from './routes/factories'
import VitolasPage from './routes/vitolas'
import CigarsPage from './routes/cigars'
import SettingsPage from './routes/settings'
import App from './App'

// Route tree
// Signed-in pages get their menu from AppLayout (sidebar)
const rootRoute = createRootRoute({
  component: App,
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
    throw redirect({ to: '/lounges' })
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