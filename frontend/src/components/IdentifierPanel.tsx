import { useState } from 'react'
import { useIdentifiers } from '../hooks/useTickerData'
import { IconCheck, IconCopy, IconExternal } from './icons'

type Props = {
  ticker: string
}

type IdentifierRow = {
  label: string
  value: string | null | undefined
  href?: string
}

export function IdentifierPanel({ ticker }: Props) {
  const [copied, setCopied] = useState<string | null>(null)
  const { data: ids, isLoading, isError } = useIdentifiers(ticker)

  const rows: IdentifierRow[] = [
    { label: 'Symbol', value: ticker },
    { label: 'Company', value: ids?.name },
    { label: 'Exchange', value: ids?.exchange },
    { label: 'Currency', value: ids?.currency },
    { label: 'Country', value: ids?.country },
    {
      label: 'CIK',
      value: ids?.cik,
      href: ids?.cik
        ? `https://www.sec.gov/edgar/browse/?CIK=${ids.cik}&owner=exclude`
        : undefined,
    },
    { label: 'ISIN', value: ids?.isin },
    { label: 'FIGI', value: ids?.figi },
    { label: 'Sector', value: ids?.sector },
    { label: 'Class', value: ids?.security_type },
  ]

  async function copy(label: string, value: string) {
    try {
      await navigator.clipboard.writeText(value)
      setCopied(label)
      setTimeout(() => setCopied(null), 1200)
    } catch {
      // Clipboard access can be unavailable outside a secure browser context.
    }
  }

  if (isLoading) {
    return (
      <div className="space-y-2 p-3">
        {[0, 1, 2].map((i) => <div key={i} className="skeleton h-7 rounded-md" />)}
      </div>
    )
  }

  if (isError) {
    return (
      <div className="px-3 py-8 text-center text-[11.5px] text-bear">
        Reference data is unavailable.
      </div>
    )
  }

  return (
    <>
      <ul>
        {rows.map((row) => (
          <li
            key={row.label}
            className="group flex items-center justify-between gap-2 border-t border-line/70 px-2.5 py-1.5 first:border-t-0 hover:bg-bg-hover/40"
          >
            <span className="text-[11.5px] text-ink-mute">{row.label}</span>
            <div className="flex min-w-0 items-center gap-1.5">
              <span className="truncate font-mono text-[12px] tabular text-ink-bright">
                {row.value ?? 'Unavailable'}
              </span>
              {row.href && row.value ? (
                <a
                  href={row.href}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="rounded p-1 text-ink-faint opacity-0 transition-opacity hover:bg-bg-elevated hover:text-ink group-hover:opacity-100 focus:opacity-100"
                  title="Open SEC reference"
                  aria-label={`Open ${row.label} reference`}
                >
                  <IconExternal className="h-3.5 w-3.5" />
                </a>
              ) : row.value ? (
                <button
                  type="button"
                  onClick={() => copy(row.label, row.value as string)}
                  className="rounded p-1 text-ink-faint opacity-0 transition-opacity hover:bg-bg-elevated hover:text-ink group-hover:opacity-100 focus:opacity-100"
                  title={`Copy ${row.label}`}
                  aria-label={`Copy ${row.label}`}
                >
                  {copied === row.label ? (
                    <IconCheck className="h-3.5 w-3.5 text-bull" />
                  ) : (
                    <IconCopy className="h-3.5 w-3.5" />
                  )}
                </button>
              ) : null}
            </div>
          </li>
        ))}
      </ul>
      <div className="border-t border-line/70 px-2.5 py-1.5 text-[10px] text-ink-faint">
        Sources: {ids?.sources.length ? ids.sources.join(', ') : 'Unavailable'}
      </div>
    </>
  )
}
