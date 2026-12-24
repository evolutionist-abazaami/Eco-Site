import { num } from '@/lib/utils'

/** Weights as labelled bars, largest first. The label and value carry the meaning. */
export function WeightBars({ items, compare }: { items: { name: string; weight: number; other?: number }[]; compare?: [string, string] }) {
  const max = Math.max(...items.flatMap((i) => [i.weight, i.other ?? 0]), 0.01)
  return <div>{compare && <p className="mb-3 flex gap-4 text-xs"><span className="flex items-center gap-1.5"><span className="size-2.5 rounded-[2px] bg-secondary" />{compare[0]}</span><span className="flex items-center gap-1.5"><span className="size-2.5 rounded-[2px] bg-slate-400" />{compare[1]}</span></p>}
    <ul className="space-y-2.5">{[...items].sort((a, b) => b.weight - a.weight).map((i) => <li key={i.name} className="text-[13px]" title={`${i.name}: ${num(i.weight * 100, 2)}%`}><div className="flex justify-between gap-3"><span className="truncate">{i.name}</span><span className="font-medium tabular-nums">{num(i.weight * 100)}%{i.other !== undefined && <span className="font-normal text-muted"> / {num(i.other * 100)}%</span>}</span></div>
      <div className="mt-1 h-2 rounded-r bg-tint"><div className="h-full rounded-r bg-secondary" style={{ width: `${(100 * i.weight) / max}%` }} /></div>{i.other !== undefined && <div className="mt-0.5 h-2 rounded-r bg-tint"><div className="h-full rounded-r bg-slate-400" style={{ width: `${(100 * i.other) / max}%` }} /></div>}</li>)}</ul></div>
}
