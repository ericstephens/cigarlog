const API_BASE = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000'

/** The API rejected the access token (expired, revoked or invalid). */
export class UnauthorizedError extends Error {}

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
    const body = await res.text()
    // queryClient.ts signs the user out on this error
    if (res.status === 401) throw new UnauthorizedError(`401: ${body}`)
    throw new Error(`${res.status}: ${body}`)
  }
  // 204 No Content has no body
  if (res.status === 204) {
    return undefined
  }
  return res.json()
}

interface Page<T> {
  items: T[]
  next_cursor: string | null
}

// List endpoints are cursor-paginated. The list pages and the cigar form's
// dropdowns show every record, so follow the cursor to the end.
export async function fetchAllPages<T>(path: string, token: string): Promise<T[]> {
  const items: T[] = []
  let cursor: string | null = null
  do {
    const params = new URLSearchParams({ limit: '100' })
    if (cursor) params.set('cursor', cursor)
    const page = (await fetchWithAuth(`${path}?${params}`, token)) as Page<T>
    items.push(...page.items)
    cursor = page.next_cursor
  } while (cursor)
  return items
}
