import { useQuery } from '@tanstack/react-query'
import { getMe } from '../api/me'
import { useAuth } from './AuthProvider'

/**
 * Whether to show the catalog create, edit and delete controls. Mirrors
 * require_curator_or_admin in src/api/app/auth/rbac.py, which enforces it.
 */
export function useCanEditCatalog(): boolean {
  const { user } = useAuth()
  const token = user?.access_token ?? ''
  const { data: me } = useQuery({
    queryKey: ['me'],
    queryFn: () => getMe(token),
    enabled: !!token,
  })
  return me?.role === 'curator' || me?.role === 'admin'
}
