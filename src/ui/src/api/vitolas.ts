import { fetchAllPages, fetchWithAuth } from './client'

export interface Vitola {
  id: string
  name: string
  length_inches: string | null
  ring_gauge: number | null
  created_at: string
  updated_at: string
}

export interface VitolaWrite {
  name: string
  length_inches?: string | null
  ring_gauge?: number | null
}

export const getVitolas = (token: string): Promise<Vitola[]> =>
  fetchAllPages<Vitola>('/v1/vitolas', token)

export const createVitola = (token: string, data: VitolaWrite): Promise<Vitola> =>
  fetchWithAuth('/v1/vitolas', token, {
    method: 'POST',
    body: JSON.stringify(data),
  }) as Promise<Vitola>

export const updateVitola = (token: string, id: string, data: Partial<VitolaWrite>): Promise<Vitola> =>
  fetchWithAuth(`/v1/vitolas/${id}`, token, {
    method: 'PATCH',
    body: JSON.stringify(data),
  }) as Promise<Vitola>

export const deleteVitola = (token: string, id: string): Promise<void> =>
  fetchWithAuth(`/v1/vitolas/${id}`, token, { method: 'DELETE' }) as Promise<void>
