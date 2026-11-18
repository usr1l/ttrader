import axios from 'axios'
import { http } from './api'
import type { ChartView, JournalDraft, JournalEntry, ResearchBar, TrackedSecurity } from '../types/journal'

export const journalApi = {
  async candles(ticker: string, params: Pick<ChartView, 'period' | 'interval' | 'session' | 'start' | 'end' | 'as_of' | 'listing_id'>) {
    return (await http.get<{ticker: string; candles: ResearchBar[]; notes: string[]}>(
      `/research/${encodeURIComponent(ticker)}/candles`, { params, timeout: 60000 })).data
  },
  async timeline(ticker: string, asOf: string | null | undefined, offset: number, limit: number) {
    return (await http.get<JournalEntry[]>('/research/journal', {params: {ticker, as_of: asOf, offset, limit}})).data
  },
  async entry(id: number, asOf?: string | null) {
    return (await http.get<JournalEntry>(`/research/journal/${id}`, {params: {as_of: asOf}})).data
  },
  async save(draft: JournalDraft, id?: number) {
    return (id === undefined
      ? await http.post<JournalEntry>('/research/journal', draft)
      : await http.put<JournalEntry>(`/research/journal/${id}`, draft)).data
  },
  async tracked() {
    return (await http.get<TrackedSecurity[]>('/research/tracked')).data
  },
  async track(ticker: string, active: boolean) {
    await http.put(`/research/tracked/${encodeURIComponent(ticker)}`, {active})
  },
}

export function attachmentUrl(url: string) {
  const apiBase = new URL(http.defaults.baseURL ?? '/api', window.location.origin)
  return new URL(url, apiBase).href
}

export function journalError(error: unknown) {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) return detail.map(item => item.msg).join('. ')
  }
  return error instanceof Error ? error.message : 'Request failed'
}
