// Tokens live in sessionStorage, which is per tab, so logout in one tab must be
// announced to the others. localStorage holds an id that changes at each logout:
//  - open tabs get a `storage` event;
//  - a tab the browser unloaded (or that was closed and restored) compares the id
//    with the one it saved at sign-in.
const KEY = 'cigarlog.logout'

// A storage failure (quota, corrupt profile) must not stop sign-in or logout.
function attempt(write: () => void) {
  try {
    write()
  } catch (err) {
    console.error('Cannot share logout state between tabs', err)
  }
}

/** Call after sign-in: this tab's session is newer than any logout so far. */
export function markSignedIn() {
  attempt(() => sessionStorage.setItem(KEY, localStorage.getItem(KEY) ?? ''))
}

export function announceLogout() {
  attempt(() => localStorage.setItem(KEY, crypto.getRandomValues(new Uint32Array(4)).join('-')))
}

/** True if any tab logged out after this tab signed in. */
export function loggedOutElsewhere(): boolean {
  return (sessionStorage.getItem(KEY) ?? '') !== (localStorage.getItem(KEY) ?? '')
}

export function onLogoutElsewhere(callback: () => void): () => void {
  const listener = (e: StorageEvent) => {
    // key is null when all storage was cleared
    if (e.key === KEY || e.key === null) {
      if (loggedOutElsewhere()) callback()
    }
  }
  window.addEventListener('storage', listener)
  return () => window.removeEventListener('storage', listener)
}
