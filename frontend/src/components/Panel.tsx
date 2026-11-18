import { useState, type ReactNode } from 'react'
import { useLocalFlag } from '../hooks/useLocalFlag'
import { IconChevronDown } from './icons'

// The single card shell for every surface outside the chart. Previously each
// panel hand-rolled this, which is why the app read as six variations on one
// box — and why density could only be changed six times over.

type PanelProps = {
  title: string
  icon?: ReactNode
  meta?: ReactNode
  /** Adds a disclosure toggle; persisted when `storageKey` is set. */
  collapsible?: boolean
  storageKey?: string
  className?: string
  bodyClassName?: string
  /** Body scrolls internally instead of growing the page. */
  scroll?: boolean
  children: ReactNode
}

export function Panel({
  title,
  icon,
  meta,
  collapsible = false,
  storageKey,
  className = '',
  bodyClassName = '',
  scroll = false,
  children,
}: PanelProps) {
  const [open, toggle] = useLocalFlag(storageKey ?? `panel.${title}`, true)
  const isOpen = collapsible ? open : true

  return (
    <section
      className={`flex min-h-0 flex-col overflow-hidden rounded-md border border-line bg-bg-raised/60 shadow-inset ${className}`}
    >
      <PanelHeader
        title={title}
        icon={icon}
        meta={meta}
        collapsible={collapsible}
        open={isOpen}
        onToggle={toggle}
      />
      {isOpen && (
        <div className={`min-h-0 ${scroll ? 'overflow-y-auto' : ''} ${bodyClassName}`}>
          {children}
        </div>
      )}
    </section>
  )
}

type Tab = {
  key: string
  label: string
  meta?: ReactNode
  content: ReactNode
}

// Consolidated variant: one shell, several bodies behind a segmented control.
export function TabbedPanel({
  tabs,
  storageKey,
  className = '',
  bodyClassName = '',
  scroll = true,
}: {
  tabs: Tab[]
  storageKey?: string
  className?: string
  bodyClassName?: string
  scroll?: boolean
}) {
  const [activeKey, setActiveKey] = useState(tabs[0]?.key)
  const active = tabs.find((t) => t.key === activeKey) ?? tabs[0]

  return (
    <section
      className={`flex min-h-0 flex-col overflow-hidden rounded-md border border-line bg-bg-raised/60 shadow-inset ${className}`}
      data-storage-key={storageKey}
    >
      <div className="flex h-8 shrink-0 items-center justify-between gap-2 border-b border-line px-1.5">
        <div className="flex min-w-0 items-center gap-0.5">
          {tabs.map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => setActiveKey(tab.key)}
              className={`rounded px-2 py-1 text-[10px] font-semibold uppercase tracking-[0.12em] transition-colors ${
                tab.key === active?.key
                  ? 'bg-brand/15 text-brand'
                  : 'text-ink-faint hover:bg-bg-hover hover:text-ink'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
        {active?.meta && <div className="shrink-0 pr-1.5">{active.meta}</div>}
      </div>
      <div className={`min-h-0 ${scroll ? 'overflow-y-auto' : ''} ${bodyClassName}`}>
        {active?.content}
      </div>
    </section>
  )
}

function PanelHeader({
  title,
  icon,
  meta,
  collapsible,
  open,
  onToggle,
}: {
  title: string
  icon?: ReactNode
  meta?: ReactNode
  collapsible: boolean
  open: boolean
  onToggle: () => void
}) {
  const content = (
    <>
      <span className="flex min-w-0 items-center gap-1.5">
        {collapsible && (
          <IconChevronDown
            className={`h-3 w-3 shrink-0 text-ink-faint transition-transform duration-150 ${
              open ? '' : '-rotate-90'
            }`}
          />
        )}
        {icon}
        <span className="truncate text-[10px] font-semibold uppercase tracking-[0.14em] text-ink-mute">
          {title}
        </span>
      </span>
      {meta && <span className="shrink-0">{meta}</span>}
    </>
  )

  const base =
    'flex h-8 shrink-0 items-center justify-between gap-2 border-b border-line px-2.5'

  return collapsible ? (
    <button
      type="button"
      onClick={onToggle}
      aria-expanded={open}
      className={`${base} w-full text-left transition-colors hover:bg-bg-hover/50`}
    >
      {content}
    </button>
  ) : (
    <div className={base}>{content}</div>
  )
}

/** Small right-aligned header tag, used for counts and status words. */
export function PanelTag({
  children,
  tone = 'text-ink-faint',
}: {
  children: ReactNode
  tone?: string
}) {
  return (
    <span className={`text-[9.5px] font-semibold uppercase tracking-[0.12em] ${tone}`}>
      {children}
    </span>
  )
}
