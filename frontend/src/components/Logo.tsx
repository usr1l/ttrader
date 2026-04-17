export function Logo({ className = '' }: { className?: string }) {
  return (
    <div className={`flex items-center gap-2 ${className}`}>
      <div className="relative h-7 w-7 rounded-md bg-gradient-to-br from-brand to-bull/80 shadow-inset">
        <div className="absolute inset-[6px] rounded-sm bg-bg" />
        <div className="absolute inset-x-[9px] bottom-[9px] top-[13px] rounded-sm bg-bull" />
        <div className="absolute inset-x-[13px] bottom-[9px] top-[9px] rounded-sm bg-ink-bright/80" />
      </div>
      <span className="text-[15px] font-semibold tracking-tight text-ink-bright">
        ttrader<span className="text-brand">.</span>
      </span>
    </div>
  )
}
