import { http } from './api'
import type { FailEventStudy, Fails, OptionsActivity, RefreshResult, SessionHistory, ShortActivity } from '../types/research'

const tickerPath = (ticker: string) => `/research/${encodeURIComponent(ticker)}`

export const researchApi = {
  sessions: async (ticker: string, interval: string) =>
    (await http.get<SessionHistory>(`/stocks/${encodeURIComponent(ticker)}/sessions`, { params: { period: '5d', interval } })).data,
  shortActivity: async (ticker: string, publicBy?: string | null) =>
    (await http.get<ShortActivity>(`${tickerPath(ticker)}/short-activity`, { params: { public_by: publicBy } })).data,
  fails: async (ticker: string, cusip?: string, publicBy?: string | null) =>
    (await http.get<Fails>(`${tickerPath(ticker)}/fails`, { params: { cusip, public_by: publicBy } })).data,
  refresh: async (ticker: string, datasets: string[]) =>
    (await http.post<RefreshResult>(`${tickerPath(ticker)}/refresh`, { datasets }, { timeout: 180_000 })).data,
  importFails: async (ticker: string, file: File) =>
    (await http.post<RefreshResult>(`${tickerPath(ticker)}/fails/import`, file, {
      params: { filename: file.name }, headers: { 'Content-Type': 'application/octet-stream' }, timeout: 90_000,
    })).data,
  options: async (ticker: string, expiration: string) =>
    (await http.get<OptionsActivity>(`/options/${encodeURIComponent(ticker)}/activity`, { params: { expiration } })).data,
  analyze: async (ticker: string, cusip: string | null, counting: 'calendar' | 'sessions', offset: number) =>
    (await http.get<FailEventStudy>(`${tickerPath(ticker)}/fail-events`, {
      params: { cusip: cusip ?? undefined, counting, offset }, timeout: 90_000,
    })).data,
}
