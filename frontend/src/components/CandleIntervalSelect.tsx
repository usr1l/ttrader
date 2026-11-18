import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { CANDLE_INTERVALS } from '../lib/candleIntervals'
import type { CandleIntervalKey, CandleIntervalSpec } from '../types'
import { IconCheck, IconChevronDown } from './icons'

type Props = {
  value: CandleIntervalKey
  onChange: (interval: CandleIntervalSpec) => void
}

const PANEL_GAP = 6
const PANEL_MARGIN = 16
// Below this much room underneath the trigger the panel flips above it.
const FLIP_THRESHOLD = 260

// Sub-daily buckets get a separator from the daily-and-up ones. '1mo' / '1wk'
// end in 'o' / 'k', so only genuine seconds/minutes/hours match here.
const isIntraday = (spec: CandleIntervalSpec) => /[smh]$/.test(spec.interval)

export function CandleIntervalSelect({ value, onChange }: Props) {
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const [anchor, setAnchor] = useState<DOMRect | null>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const panelRef = useRef<HTMLDivElement>(null)

  const selected = CANDLE_INTERVALS.find((i) => i.key === value)
  const selectedIndex = CANDLE_INTERVALS.findIndex((i) => i.key === value)

  // The panel is portalled out of the chart card, which is overflow-hidden and
  // would otherwise clip it, so it is positioned off the trigger's viewport
  // rect and re-measured while open.
  useLayoutEffect(() => {
    if (!open) return
    const measure = () => setAnchor(triggerRef.current?.getBoundingClientRect() ?? null)
    measure()
    window.addEventListener('resize', measure)
    window.addEventListener('scroll', measure, true)
    return () => {
      window.removeEventListener('resize', measure)
      window.removeEventListener('scroll', measure, true)
    }
  }, [open])

  useEffect(() => {
    if (!open) return
    const onPointerDown = (e: PointerEvent) => {
      const target = e.target as Node
      if (triggerRef.current?.contains(target) || panelRef.current?.contains(target)) return
      setOpen(false)
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [open])

  function openPanel() {
    setActive(selectedIndex < 0 ? 0 : selectedIndex)
    setOpen(true)
  }

  function pick(spec: CandleIntervalSpec) {
    if (!spec.available) return
    onChange(spec)
    setOpen(false)
    triggerRef.current?.focus()
  }

  // Arrow keys skip unavailable rows rather than parking the highlight on one.
  function step(from: number, delta: number) {
    for (let i = from + delta; i >= 0 && i < CANDLE_INTERVALS.length; i += delta) {
      if (CANDLE_INTERVALS[i].available) return i
    }
    return from
  }

  function handleKeyDown(e: React.KeyboardEvent) {
    if (!open) {
      if (e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' ') {
        e.preventDefault()
        openPanel()
      }
      return
    }
    if (e.key === 'Escape' || e.key === 'Tab') {
      setOpen(false)
      return
    }
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setActive((i) => step(i, 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActive((i) => step(i, -1))
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      pick(CANDLE_INTERVALS[active])
    }
  }

  const spaceBelow = anchor ? window.innerHeight - anchor.bottom : 0
  const flipUp = anchor !== null && spaceBelow < FLIP_THRESHOLD && anchor.top > spaceBelow

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label="Candle interval"
        onClick={() => (open ? setOpen(false) : openPanel())}
        onKeyDown={handleKeyDown}
        className={`flex min-w-[64px] items-center justify-between gap-1.5 rounded-md border px-2 py-1 text-[11.5px] font-semibold transition-colors ${
          open
            ? 'border-brand/40 bg-bg-hover text-ink-bright'
            : 'border-line bg-bg-elevated/60 text-ink hover:bg-bg-hover hover:text-ink-bright'
        }`}
      >
        {selected?.label ?? value}
        <IconChevronDown
          className={`h-3 w-3 text-ink-mute transition-transform duration-150 ${
            open ? 'rotate-180' : ''
          }`}
        />
      </button>

      {open &&
        anchor &&
        createPortal(
          <div
            ref={panelRef}
            role="listbox"
            aria-label="Candle interval"
            style={{
              position: 'fixed',
              right: Math.max(PANEL_MARGIN, window.innerWidth - anchor.right),
              ...(flipUp
                ? { bottom: window.innerHeight - anchor.top + PANEL_GAP }
                : { top: anchor.bottom + PANEL_GAP }),
              maxHeight: (flipUp ? anchor.top : spaceBelow) - PANEL_MARGIN,
            }}
            className="z-50 w-[188px] overflow-y-auto rounded-lg border border-line-strong bg-bg-elevated p-1 shadow-pop animate-fade-in"
          >
            {CANDLE_INTERVALS.map((interval, i) => {
              const isSelected = interval.key === value
              const showDivider = i > 0 && isIntraday(CANDLE_INTERVALS[i - 1]) && !isIntraday(interval)
              return (
                <div key={interval.key}>
                  {showDivider && <div className="my-1 border-t border-line" />}
                  <div
                    role="option"
                    aria-selected={isSelected}
                    aria-disabled={!interval.available}
                    onClick={() => pick(interval)}
                    onPointerEnter={() => interval.available && setActive(i)}
                    className={`flex cursor-pointer items-center justify-between gap-2 rounded px-2 py-1.5 text-[11.5px] font-semibold transition-colors ${
                      !interval.available
                        ? 'cursor-not-allowed text-ink-faint'
                        : isSelected
                          ? 'bg-brand/15 text-brand'
                          : active === i
                            ? 'bg-bg-hover text-ink-bright'
                            : 'text-ink-mute'
                    }`}
                  >
                    <span className="flex min-w-0 flex-col">
                      {interval.label}
                      {interval.unavailableReason && (
                        <span className="text-[10px] font-normal leading-tight text-ink-faint">
                          {interval.unavailableReason}
                        </span>
                      )}
                    </span>
                    {isSelected && <IconCheck className="h-3 w-3 shrink-0" />}
                  </div>
                </div>
              )
            })}
          </div>,
          document.body,
        )}
    </>
  )
}
