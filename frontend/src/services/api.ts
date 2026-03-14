import axios from 'axios'
import type { Candle, Quote, Signal, TickerInfo } from '../types'

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000/api',
  timeout: 15000,
})

export const stockApi = {
  search: async (query: string): Promise<TickerInfo[]> => {
    const { data } = await api.get<TickerInfo[]>('/stocks/search', { params: { q: query } })
    return data
  },
  quote: async (ticker: string): Promise<Quote> => {
    const { data } = await api.get<Quote>(`/stocks/${ticker}/quote`)
    return data
  },
  history: async (ticker: string, period = '1mo', interval = '15m'): Promise<Candle[]> => {
    const { data } = await api.get<Candle[]>(`/stocks/${ticker}/history`, { params: { period, interval } })
    return data
  },
  signals: async (ticker: string): Promise<Signal[]> => {
    const { data } = await api.get<Signal[]>(`/signals/${ticker}`)
    return data
  },
}
