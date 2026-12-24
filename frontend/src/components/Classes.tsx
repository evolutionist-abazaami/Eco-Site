import type { ClassRow, Statistics } from '@/lib/types'
import { classColor, CLASS_LABELS, cn, num, pct } from '@/lib/utils'

/** One bar showing the share of each class. The aria-label and tooltips hold every value. */
export function ClassStrip({ s, className }: { s: { classes: Pick<ClassRow, 'code' | 'percent'>[] }; className?: string }) {
  return <div className={cn('flex h-3 gap-0.5 overflow-hidden rounded-full', className)} role="img" aria-label={s.classes.map((c) => `${CLASS_LABELS[c.code]} ${pct(c.percent)}`).join(', ')}>{s.classes.filter((c) => c.percent > 0).map((c) => <span key={c.code} title={`${CLASS_LABELS[c.code]}: ${pct(c.percent)}`} className="min-w-0.5" style={{ width: `${c.percent}%`, background: classColor(c.code) }} />)}</div>
}

export function ClassList({ s }: { s: Statistics }) {
  return <ul className="divide-y divide-line/80">{s.classes.map((c) => <li key={c.code} className="flex items-center gap-3 py-2"><span className="size-3 rounded-[3px]" style={{ background: classColor(c.code) }} /><span className="flex-1">{c.label}</span><span className="">{num(c.km2)} km²</span><span className="w-14 text-right text-muted">{pct(c.percent)}</span></li>)}</ul>
}
