import { useState } from 'react'
import { IconCheck, IconCopy, IconExternal } from './icons'

type Props = {
  ticker: string
}

// Construct deterministic pseudo-IDs for tickers so we show a complete
// identifier card. These are stable per-ticker but illustrative only.
function makeIds(ticker: string) {
  const seed = ticker
    .split('')
    .reduce((acc, c) => (acc * 31 + c.charCodeAt(0)) >>> 0, 7)
  const cik = String(seed % 10_000_000).padStart(10, '0')
  const isin = `US${ticker.padEnd(9, 'X').slice(0, 9)}${seed % 10}`
  const figi = `BBG00${(seed % 0xffffff).toString(16).toUpperCase().padStart(7, '0')}`
  return { cik, isin, figi }
}

export function IdentifierPanel({ ticker }: Props) {
  const [copied, setCopied] = useState<string | null>(null)
  const ids = makeIds(ticker)

  const rows: { label: string; value: string; href?: string }[] = [
    { label: 'Symbol', value: ticker },
    { label: 'Exchange', value: 'NASDAQ' },
    { label: 'Currency', value: 'USD' },
    { label: 'Country', value: 'United States' },
    { label: 'CIK', value: ids.cik, href: `https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=${ids.cik}` },
    { label: 'ISIN', value: ids.isin },
    { label: 'FIGI', value: ids.figi },
    { label: 'Sector', value: 'Technology' },
    { label: 'Class', value: 'Common Stock' },
  ]

  async function copy(label: string, value: string) {
    try {
      await navigator.clipboard.writeText(value)
      setCopied(label)
      setTimeout(() => setCopied(null), 1200)
    } catch {
      /* ignore */
    }
  }

  return (
    <div className="rounded-lg border border-line bg-bg-raised/60">
      <div className="flex items-center justify-between border-b border-line px-3 py-2">
        <h3 className="text-[11.5px] font-semibold uppercase tracking-wider text-ink">
          Identifiers
        </h3>
        <span className="text-[10px] font-medium uppercase tracking-wider text-ink-faint">
          Reference
        </span>
      </div>
      <ul>
        {rows.map((r) => (
          <li
            key={r.label}
            className="group flex items-center justify-between gap-2 border-t border-line/70 px-3 py-2 first:border-t-0 hover:bg-bg-hover/40"
          >
            <span className="text-[11.5px] text-ink-mute">{r.label}</span>
            <div className="flex items-center gap-1.5">
              <span className="tabular font-mono text-[12px] text-ink-bright">
                {r.value}
              </span>
              {r.href ? (
                <a
                  href={r.href}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="rounded p-1 text-ink-faint opacity-0 transition-opacity hover:bg-bg-elevated hover:text-ink group-hover:opacity-100"
                  title="Open reference"
                >
                  <IconExternal className="h-3.5 w-3.5" />
                </a>
              ) : (
                <button
                  onClick={() => copy(r.label, r.value)}
                  className="rounded p-1 text-ink-faint opacity-0 transition-opacity hover:bg-bg-elevated hover:text-ink group-hover:opacity-100"
                  title={`Copy ${r.label}`}
                >
                  {copied === r.label ? (
                    <IconCheck className="h-3.5 w-3.5 text-bull" />
                  ) : (
                    <IconCopy className="h-3.5 w-3.5" />
                  )}
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}
