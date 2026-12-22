const API_BASE = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000'

export async function fetchWithAuth(
  path: string,
  token: string,
  options: RequestInit = {},
): Promise<unknown> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
      ...(options.headers ?? {}),
    },
  })
  if (!res.ok) {
    // 401: token expired - let the auth provider handle redirect
    if (res.status === 401) {
      throw new Response(null, { status: 401, statusText: 'Unauthorized' })
    }
    const body = await res.text()
    throw new Error(`${res.status}: ${body}`)
  }
  // 204 No Content has no body
  if (res.status === 204) {
    return undefined
  }
  return res.json()
}
