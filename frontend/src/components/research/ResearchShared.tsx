import type { ReactNode } from 'react'
import type { SourceStatus } from '../../types/research'
import { researchTime } from '../../lib/research'
import { errorText, value } from './formatting'

export function ResearchError({ error }: { error: unknown }) {
  return error ? <p role="alert" className="text-[11px] text-bear">{errorText(error)}</p> : null
}

export function Metric({ label, children }: { label: string; children: ReactNode }) {
  return <div><div className="text-[10px] text-ink-faint">{label}</div><div className="font-mono text-[13px] text-ink-bright">{children}</div></div>
}

export function Sources({ sources, notes }: { sources: SourceStatus[]; notes: string[] }) {
  return <details className="mt-2 text-[10px] text-ink-faint">
    <summary className="cursor-pointer">Sources, coverage and interpretation ({sources.length})</summary>
    {notes.map(note => <p className="mt-1" key={note}>{note}</p>)}
    {sources.map(source => <div key={`${source.dataset}-${source.source_url}`} className="mt-2 border-t border-line pt-1">
      <div>{source.dataset.replaceAll('_', ' ')}: {source.status}. Coverage {source.coverage_start ?? 'unknown'} to {source.coverage_end ?? 'unknown'}.</div>
      <div>Retrieved {researchTime(source.retrieved_at)}. Published {researchTime(source.published_at)}. First seen {researchTime(source.first_seen_at)}.</div>
      {source.source_url.startsWith('https://') ? <a className="text-brand" href={source.source_url} target="_blank" rel="noreferrer">Source</a> : <span>{source.source_url}</span>}
      {source.error && <p className="break-words text-bear">{source.error}</p>}
    </div>)}
  </details>
}

export function HistoryBars({ points, label, percent = false }: {
  points: Array<{ date: string; value: number }>; label: string; percent?: boolean
}) {
  if (!points.length) return null
  const max = Math.max(...points.map(p => p.value), 1)
  const width = 640, height = 70, step = width / points.length
  return <figure className="my-2">
    <figcaption className="mb-1 text-[10px] text-ink-faint">{label}</figcaption>
    <svg role="img" aria-label={label} viewBox={`0 0 ${width} ${height}`} className="h-[70px] w-full" preserveAspectRatio="none">
      {points.map((p, i) => <rect key={`${p.date}-${i}`} x={i * step} y={height - p.value / max * height} width={Math.max(step - 1, 0.2)} height={p.value / max * height} fill="currentColor" className="text-brand/70">
        <title>{`${p.date}: ${value(p.value, percent ? 1 : 0)}${percent ? '%' : ''}`}</title>
      </rect>)}
    </svg>
    <div className="flex justify-between text-[9px] text-ink-faint"><span>{points[0].date}</span><span>{points[points.length - 1].date}</span></div>
  </figure>
}
