import { describe, it, expect, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { delay, http, HttpResponse } from 'msw'
import { server } from '../mocks/server'
import {
  mockAdminUser, mockBrands, mockCigars, mockFactories, mockVitolas, page,
} from '../mocks/handlers'
import BrandsPage from '../../routes/brands'
import CigarsPage from '../../routes/cigars'
import FactoriesPage from '../../routes/factories'
import LoungesPage from '../../routes/lounges'
import VitolasPage from '../../routes/vitolas'

vi.mock('../../auth/AuthProvider', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../auth/AuthProvider')>()
  return {
    ...actual,
    useAuth: vi.fn(() => ({
      user: { access_token: 'test-token', expired: false },
      isAuthenticated: true,
      isLoading: false,
      login: vi.fn(),
      logout: vi.fn(),
    })),
  }
})

vi.mock('../../auth/RequireAuth', () => ({
  RequireAuth: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}))

const lounge = {
  id: 'lounge-1', name: 'The Humidor', city: 'Chicago', state: 'IL', country: 'USA',
  address: '123 Smoke Blvd', postal_code: '60601', website: 'https://example.com/', notes: 'n',
  created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
}
const cigar = {
  ...mockCigars[0], factory_id: mockFactories[0].id, vitola_id: mockVitolas[0].id, wrapper: 'Connecticut',
}

// Opens the edit form for one record and returns the bodies it PATCHes.
async function openEdit(resource: string, record: object, Page: () => React.ReactElement) {
  const sent: Record<string, unknown>[] = []
  server.use(
    http.get('*/v1/me', () => HttpResponse.json(mockAdminUser)),
    http.get(`*/v1/${resource}`, () => HttpResponse.json(page([record]))),
    http.patch(`*/v1/${resource}/:id`, async ({ request }) => {
      sent.push((await request.json()) as Record<string, unknown>)
      return HttpResponse.json(record)
    }),
  )
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={qc}><Page /></QueryClientProvider>)
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: /^edit$/i }))
  return { user, sent }
}

const field = (name: string) => document.querySelector<HTMLInputElement>(`[name="${name}"]`)!
const save = () => screen.findByRole('button', { name: /save changes/i })

describe('clearing an optional field in an edit form', () => {
  it.each([
    ['brands', { ...mockBrands[0], website: 'https://example.com/' }, BrandsPage, 'website'],
    ['factories', mockFactories[0], FactoriesPage, 'city'],
    ['lounges', lounge, LoungesPage, 'website'],
    ['vitolas', mockVitolas[0], VitolasPage, 'length_inches'],
    ['vitolas', mockVitolas[0], VitolasPage, 'ring_gauge'],
    ['cigars', cigar, CigarsPage, 'wrapper'],
  ])('%s: sends null', async (resource, record, Page, key) => {
    const { user, sent } = await openEdit(resource, record, Page)
    await user.clear(field(key))
    await user.click(await save())
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]).toHaveProperty(key, null)
    expect(sent[0]).toHaveProperty('name', (record as { name: string }).name)
  })

  it('cigars: sends null for a deselected factory and keeps the vitola', async () => {
    const { user, sent } = await openEdit('cigars', cigar, CigarsPage)
    await user.selectOptions(field('factory_id'), '')
    await user.click(await save())
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]).toMatchObject({ factory_id: null, vitola_id: cigar.vitola_id })
  })
})

describe('selects in an edit form', () => {
  async function tabThroughAndSave({ user, sent }: Awaited<ReturnType<typeof openEdit>>) {
    const factory = field('factory_id')
    await user.click(factory)
    await user.tab()
    await user.tab()
    await user.click(await save())
    await waitFor(() => expect(sent).toHaveLength(1))
    return sent[0]
  }

  it('keep their values when the options load slowly', async () => {
    server.use(
      http.get('*/v1/factories', async () => { await delay(100); return HttpResponse.json(page(mockFactories)) }),
      http.get('*/v1/vitolas', async () => { await delay(100); return HttpResponse.json(page(mockVitolas)) }),
    )
    const body = await tabThroughAndSave(await openEdit('cigars', cigar, CigarsPage))
    expect(body).toMatchObject({ factory_id: cigar.factory_id, vitola_id: cigar.vitola_id })
  })

  it('keep a value that is no longer in the options', async () => {
    const record = { ...cigar, factory_id: 'deleted-factory', strength: 'Unlisted' }
    const body = await tabThroughAndSave(await openEdit('cigars', record, CigarsPage))
    expect(body).toMatchObject({ factory_id: 'deleted-factory', strength: 'Unlisted' })
  })

  it('keep a lounge state that is not a listed code', async () => {
    const { user, sent } = await openEdit('lounges', { ...lounge, state: 'Ontario' }, LoungesPage)
    await user.click(field('state'))
    await user.tab()
    await user.click(await save())
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]).toMatchObject({ state: 'Ontario' })
  })
})
