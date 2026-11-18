import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react'
import styles from './ResizableSplit.module.css'
import { clampPanel, panelBounds } from '../lib/panelSizing'

type Props = {
  direction: 'row' | 'column'
  storageKey: string
  label: string
  initial: number
  minFirst: number
  minSecond: number
  children: [ReactNode, ReactNode]
}

export function ResizableSplit({ direction, storageKey, label, initial, minFirst, minSecond, children }: Props) {
  const root = useRef<HTMLDivElement>(null)
  const [extent, setExtent] = useState(0)
  const [fraction, setFraction] = useState(() => {
    try {
      const saved = window.localStorage.getItem(storageKey)
      const number = saved === null ? initial : Number(saved)
      return Number.isFinite(number) && number >= 0.1 && number <= 0.9 ? number : initial
    } catch { return initial }
  })
  useEffect(() => {
    const element = root.current
    if (!element) return
    const observer = new ResizeObserver(entries => {
      const rect = entries[0].contentRect
      setExtent(direction === 'row' ? rect.width : rect.height)
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [direction])
  const bounds = extent ? panelBounds(extent, minFirst, minSecond) : [0.1, 0.9] as [number, number]
  const effective = clampPanel(fraction, bounds)

  function update(proposed: number) {
    const rect = root.current?.getBoundingClientRect()
    if (!rect) return
    const measured = direction === 'row' ? rect.width : rect.height
    const next = clampPanel(proposed, panelBounds(measured, minFirst, minSecond))
    setFraction(next)
    try { window.localStorage.setItem(storageKey, String(next)) } catch { /* Private storage can be disabled. */ }
  }

  function move(event: PointerEvent<HTMLDivElement>) {
    if (!event.currentTarget.hasPointerCapture(event.pointerId)) return
    const rect = root.current?.getBoundingClientRect()
    if (!rect) return
    update(direction === 'row' ? (event.clientX - rect.left) / rect.width : (event.clientY - rect.top) / rect.height)
  }

  function keyboard(event: KeyboardEvent<HTMLDivElement>) {
    const previous = direction === 'row' ? 'ArrowLeft' : 'ArrowUp'
    const next = direction === 'row' ? 'ArrowRight' : 'ArrowDown'
    if (![previous, next, 'Home', 'End', 'Enter'].includes(event.key)) return
    event.preventDefault()
    update(event.key === 'Home' ? 0 : event.key === 'End' ? 1 : event.key === 'Enter' ? initial : effective + (event.key === next ? 0.02 : -0.02))
  }

  const track = `minmax(0, ${effective}fr) 8px minmax(0, ${1 - effective}fr)`
  const style: CSSProperties = direction === 'row' ? { gridTemplateColumns: track } : { gridTemplateRows: track }
  return <div ref={root} className={styles.split} data-direction={direction} style={style}>
    <div className={styles.pane}>{children[0]}</div>
    <div role="separator" aria-label={label} aria-orientation={direction === 'row' ? 'vertical' : 'horizontal'}
      aria-valuemin={Math.round(bounds[0] * 100)} aria-valuemax={Math.round(bounds[1] * 100)} aria-valuenow={Math.round(effective * 100)} tabIndex={0}
      title={`${label}. Drag or use arrow keys. Double-click or press Enter to reset.`} className={styles.divider}
      onPointerDown={event => { event.preventDefault(); event.currentTarget.setPointerCapture(event.pointerId) }}
      onPointerMove={move} onPointerUp={event => { if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId) }}
      onDoubleClick={() => update(initial)} onKeyDown={keyboard} />
    <div className={styles.pane}>{children[1]}</div>
  </div>
}
