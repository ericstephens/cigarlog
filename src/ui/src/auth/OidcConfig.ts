import type { UserManagerSettings } from 'oidc-client-ts'

const authority: string = import.meta.env.VITE_OIDC_AUTHORITY ?? 'http://localhost:8081/realms/cigarlog'

export const oidcConfig: UserManagerSettings = {
  authority,
  client_id: import.meta.env.VITE_OIDC_CLIENT_ID ?? 'cigarlog',
  redirect_uri: `${window.location.origin}/callback`,
  response_type: 'code',
  scope: 'openid email profile',
  post_logout_redirect_uri: window.location.origin,
  // Fail fast, so logout can warn the user when the IdP does not answer
  requestTimeoutInSeconds: 10,
  // Disable all automatic background behavior
  automaticSilentRenew: false,
  monitorSession: false,
  checkSessionIntervalInSeconds: 0,
}

// Sign-up: Keycloak serves its registration form from a sibling of the auth
// endpoint (same params, same code + PKCE flow, same /callback). Cognito has no
// equivalent: set VITE_OIDC_SIGNUP_ENDPOINT= (empty) and users choose "Sign up"
// on the hosted login page.
export const signupEndpoint: string =
  import.meta.env.VITE_OIDC_SIGNUP_ENDPOINT ?? `${authority}/protocol/openid-connect/registrations`
