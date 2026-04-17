import axios from 'axios'
import type { OptionsChain, PriceCandle, Quote, Signal, TickerInfo } from '../types'

const baseURL = import.meta.env.VITE_API_BASE_URL ?? '/api'

export const http = axios.create({
  baseURL,
  timeout: 20_000,
})

export const api = {
  search: async (q: string): Promise<TickerInfo[]> => {
    if (!q.trim()) return []
    const { data } = await http.get<TickerInfo[]>('/stocks/search', { params: { q } })
    return data
  },
  quote: async (ticker: string): Promise<Quote> => {
    const { data } = await http.get<Quote>(`/stocks/${ticker}/quote`)
    return data
  },
  history: async (ticker: string, period: string, interval: string): Promise<PriceCandle[]> => {
    const { data } = await http.get<PriceCandle[]>(`/stocks/${ticker}/history`, {
      params: { period, interval },
    })
    return data
  },
  signals: async (ticker: string): Promise<Signal[]> => {
    const { data } = await http.get<Signal[]>(`/signals/${ticker}`)
    return data
  },
  optionExpirations: async (ticker: string): Promise<string[]> => {
    const { data } = await http.get<string[]>(`/options/${ticker}/expirations`)
    return data
  },
  optionsChain: async (ticker: string, expiration?: string): Promise<OptionsChain> => {
    const { data } = await http.get<OptionsChain>(`/options/${ticker}/chain`, {
      params: expiration ? { expiration } : undefined,
    })
    return data
  },
}
