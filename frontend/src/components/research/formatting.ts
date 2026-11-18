import axios from 'axios'
import { formatNumber } from '../../lib/format'

export const actionClass = 'rounded border border-line px-2 py-1 text-[11px] text-ink-mute hover:border-brand/50 disabled:opacity-50'
export const selectClass = 'rounded border border-line bg-bg-elevated px-2 py-1 text-[11px]'

export function value(number: number | null | undefined, decimals = 0): string {
  return number === null || number === undefined ? 'Unavailable' : formatNumber(number, decimals)
}

export function errorText(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const detail: unknown = error.response?.data?.detail
    return typeof detail === 'string' ? detail : error.message
  }
  return error instanceof Error ? error.message : 'Request failed'
}
