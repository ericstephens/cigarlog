import { describe, expect, it } from 'vitest'
import { http, HttpResponse } from 'msw'
import { server } from '../mocks/server'
import { mockBrands, page } from '../mocks/handlers'
import { getBrands } from '../../api/brands'

describe('fetchAllPages', () => {
  it('follows next_cursor until the last page', async () => {
    const second = { ...mockBrands[0], id: 'brand-uuid-002', name: 'Padron' }
    server.use(
      http.get('*/v1/brands', ({ request }) => {
        const cursor = new URL(request.url).searchParams.get('cursor')
        return HttpResponse.json(cursor === 'abc=' ? page([second]) : page(mockBrands, 'abc='))
      }),
    )
    const brands = await getBrands('test-token')
    expect(brands.map((b) => b.name)).toEqual(['Arturo Fuente', 'Padron'])
  })
})
