import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ArrowRight, Check, FlaskConical, Plus } from 'lucide-react'
import { useMemo, useState, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ClassList, ClassStrip } from '@/components/Classes'
import { Contours } from '@/components/Terrain'
import { Alert, Button, buttonClass, Card, CardHeader, Empty, Loading, StatusBadge, useTitle } from '@/components/ui'
import { WeightBars } from '@/components/Weights'
import { api } from '@/lib/api'
import { useSession, useWorkspace } from '@/lib/session'
import type { AnalysisSummary, RasterImage, Results, Workspace, WorkspaceDetail } from '@/lib/types'
import { cn, count, date, errorText, num, pct } from '@/lib/utils'
import { useCriteria, useDatasets } from './Criteria'

export function DemoButton({ variant = 'outline' }: { variant?: 'outline' | 'primary' }) {
  const client = useQueryClient(), { setWorkspaceId } = useSession(), go = useNavigate()
  const m = useMutation({ mutationFn: () => api.post<Workspace>('/workspaces/demo'), onSuccess: async (w) => { await client.invalidateQueries(); setWorkspaceId(w.id); go('/app/dashboard') } })
  return <div><Button variant={variant} busy={m.isPending} onClick={() => m.mutate()}><FlaskConical />{m.isPending ? 'Preparing demonstration data' : 'Create demonstration'}</Button>{m.isError && <p role="alert" className="mt-1 text-xs text-danger">{errorText(m.error)}</p>}</div>
}

/** Web Mercator, so the outline lines up with the server's map images. */
const project = (lon: number, lat: number) => [(lon * Math.PI) / 180, -Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360))]

const degrees = (v: number, digits: number, plus: string, minus: string) => `${Math.abs(v).toFixed(digits)}° ${v < 0 ? minus : plus}`

function StudyMap({ area, image, areas = [], active, onActive }: { area: WorkspaceDetail['study_area']; image?: RasterImage; areas?: Results['candidates']['features']; active?: number; onActive?: (rank?: number) => void }) {
  const m = useMemo(() => {
    if (!area) return null
    const rings = area.coordinates.flat().map((r) => r.map(([x, y]) => project(x, y))), all = rings.flat()
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity
    for (const [x, y] of all) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y) }
    const k = 960 / Math.max(x1 - x0, (y1 - y0) * 1.05), at = (x: number, y: number) => [20 + (x - x0) * k, 20 + (y - y0) * k], place = (lon: number, lat: number) => { const [x, y] = project(lon, lat); return at(x, y) }
    const [west, east] = [x0, x1].map((x) => (x * 180) / Math.PI), [north, south] = [y0, y1].map((y) => (Math.atan(Math.sinh(-y)) * 180) / Math.PI)
    const step = [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2].find((s) => (east - west) / s <= 6) ?? 5, from = (v: number) => Array.from({ length: 31 }, (_, i) => (Math.floor(v / step) - 12 + i) * step)
    const grid = { lon: from(west).map((v) => ({ v, at: place(v, north)[0] })), lat: from(south).map((v) => ({ v, at: place(west, v)[1] })), digits: step < 0.1 ? 2 : step < 1 ? 1 : 0 }
    return { place, grid, w: 40 + (x1 - x0) * k, h: 40 + (y1 - y0) * k, d: rings.map((r) => `M${r.map(([x, y]) => at(x, y).map((v) => v.toFixed(1)).join(' ')).join('L')}Z`).join('') }
  }, [area])
  if (!m) return null
  const box = image && [m.place(...image.coordinates[0]), m.place(...image.coordinates[2])]
  return (
    <svg viewBox={`0 0 ${m.w} ${m.h}`} className="size-full max-h-[480px] overflow-visible" role="img" aria-label={image ? 'Suitability map of the study area' : 'Outline of the study area'}>
      <g stroke="var(--color-ink)" strokeOpacity=".13" strokeWidth="1.5">{m.grid.lon.map((g) => <line key={g.v} x1={g.at} x2={g.at} y1={-3000} y2={4000} />)}{m.grid.lat.map((g) => <line key={g.v} x1={-3000} x2={4000} y1={g.at} y2={g.at} />)}</g>
      <g className="max-lg:hidden" fontSize="17" fill="var(--color-muted)">{m.grid.lon.filter((g) => g.at > 0 && g.at < m.w - 60).map((g) => <text key={g.v} x={g.at + 6} y={m.h + 8}>{degrees(g.v, m.grid.digits, 'E', 'W')}</text>)}{m.grid.lat.filter((g) => g.at > 20 && g.at < m.h - 20).map((g) => <text key={g.v} x={-20} y={g.at - 7}>{degrees(g.v, m.grid.digits, 'N', 'S')}</text>)}</g>
      <path d={m.d} fill="#fff" />
      {box && <image href={image!.image} x={box[0][0]} y={box[0][1]} width={box[1][0] - box[0][0]} height={box[1][1] - box[0][1]} preserveAspectRatio="none" />}
      <path d={m.d} fill="none" stroke="var(--color-ink)" strokeWidth="2.5" strokeLinejoin="round" />
      {[...areas].reverse().map(({ properties: p }) => { const [x, y] = m.place(...p.location), on = active === p.rank; return <g key={p.label} onPointerEnter={() => onActive?.(p.rank)} onPointerLeave={() => onActive?.()}><title>{`${p.label}: ${num(p.area_ha)} ha, mean score ${num(p.mean_score, 2)}`}</title><circle cx={x} cy={y} r={on ? 27 : 20} fill={on ? 'var(--color-accent)' : 'var(--color-ink)'} stroke="#fff" strokeWidth="3" /><text x={x} y={y + 7} textAnchor="middle" fontSize="20" fontWeight="700" fill={on ? 'var(--color-ink)' : '#fff'}>{p.rank}</text></g> })}
    </svg>
  )
}

const more = 'text-[13px] font-semibold text-primary underline-offset-4 hover:underline'

export default function Dashboard() {
  useTitle('Dashboard')
  const { user, workspaceId } = useSession(), ws = useWorkspace(), criteria = useCriteria(), datasets = useDatasets(), [active, setActive] = useState<number>()
  const analyses = useQuery({ queryKey: ['analyses', workspaceId], queryFn: () => api.get<AnalysisSummary[]>(`/analysis?workspace_id=${workspaceId}`), enabled: !!workspaceId, refetchInterval: (q) => (q.state.data?.some((a) => ['pending', 'preparing', 'processing'].includes(a.status)) ? 1500 : false) })
  const latest = analyses.data?.find((a) => a.status === 'completed'), url = `/analysis/${latest?.id}/layers/classes`
  const results = useQuery({ queryKey: ['results', latest?.id], queryFn: () => api.get<Results>(`/analysis/${latest!.id}/results`), enabled: !!latest, staleTime: Infinity })
  const image = useQuery({ queryKey: ['layer', url], queryFn: () => api.get<RasterImage>(url), enabled: !!latest, staleTime: Infinity })

  if (!workspaceId) return (
    <Card className="relative overflow-hidden bg-primary text-white"><Contours className="absolute inset-0 size-full text-accent/35 [mask-image:linear-gradient(100deg,transparent_25%,#000_80%)]" />
      <div className="relative max-w-2xl px-6 py-16 sm:px-12 sm:py-24"><p className="text-white/80">Welcome, {user!.full_name}</p><h1 className="mt-3 text-4xl display sm:text-5xl">{user!.role === 'viewer' ? 'Nothing has been shared with you yet' : 'Start with a study area'}</h1>
        <p className="mt-5 max-w-lg text-[15px] leading-6 text-white/85">{user!.role === 'viewer' ? 'Workspaces that are published or shared with you will appear here.' : 'A workspace holds one study area with its datasets, criteria, weights and analyses. The demonstration uses synthetic data, so you can try every step first.'}</p>
        {user!.role !== 'viewer' && <div className="mt-8 flex flex-wrap gap-3"><Link className={buttonClass({ variant: 'accent' })} to="/app/workspaces"><Plus />New workspace</Link><DemoButton /></div>}</div></Card>
  )
  if (ws.isPending || criteria.isPending || analyses.isPending || datasets.isPending) return <Loading />
  if (!ws.data || !criteria.data || !analyses.data || !datasets.data) return <Alert tone="error">{errorText(ws.error ?? criteria.error ?? analyses.error ?? datasets.error)}</Alert>

  const w = ws.data, used = criteria.data.filter((c) => c.is_active), unlinked = used.filter((c) => !c.dataset_id).length, illustrative = used.filter((c) => c.justification_status === 'illustrative').length
  const invalid = datasets.data.filter((d) => d.status === 'invalid').length, r = results.data, s = latest?.statistics, high = s?.classes[0], top = r?.candidates.features.slice(0, 5) ?? []
  const steps = [
    { label: 'Define the study area', detail: w.area_km2 ? `${num(w.area_km2, 0)} km², ${w.study_area_source}` : 'Choose a district, draw or upload a boundary', ok: w.has_study_area, to: '/app/workspaces' },
    { label: 'Add spatial datasets', detail: `${w.counts.datasets} uploaded`, ok: w.counts.datasets > 0, to: '/app/datasets' },
    { label: 'Configure criteria', detail: `${used.length - unlinked} of ${used.length} active criteria have a dataset`, ok: used.length > 0 && !unlinked, to: '/app/criteria' },
    { label: 'Weigh the criteria', detail: `${count(w.counts.ahp_configurations, 'saved weighting configuration')}`, ok: w.counts.ahp_configurations > 0, to: '/app/mcda' },
    { label: 'Run an analysis', detail: 'Overlay the weighted layers', ok: !!latest, to: '/app/analysis' },
  ]
  const next = steps.findIndex((x) => !x.ok)
  const todo = ([
    unlinked && [`${unlinked} active ${unlinked === 1 ? 'criterion has' : 'criteria have'} no dataset`, 'Link a dataset or turn the criterion off.', '/app/criteria'],
    invalid && [`${invalid} ${invalid === 1 ? 'dataset' : 'datasets'} failed validation`, 'Open the dataset to see what to fix.', '/app/datasets'],
    r && !r.configuration.ahp.results.is_consistent && ['The latest weights are inconsistent', `Consistency ratio ${num(r.configuration.ahp.results.consistency_ratio, 2)}. Revise at 0.10 or above.`, '/app/mcda'],
    illustrative && [`${illustrative} ${illustrative === 1 ? 'criterion uses' : 'criteria use'} illustrative thresholds`, 'Record a regulation, publication or expert as the basis.', '/app/criteria'],
  ] as (false | 0 | undefined | [string, string, string])[]).filter((x) => !!x)
  const place = [w.municipality, w.region, w.country].filter(Boolean).join(', ')

  const header = <div className="mb-6 flex flex-wrap items-end justify-between gap-4"><div className="min-w-0 flex-1 basis-80"><h1 className="text-3xl leading-tight font-bold tracking-tight">{w.name}</h1>{place && <p className="mt-1 text-[15px] text-muted">{place}</p>}</div>
    {latest && <div className="flex flex-wrap gap-2">{w.can_edit && <Link to="/app/analysis" className={buttonClass({ variant: 'outline' })}>New analysis</Link>}<Link to={`/app/results/${latest.id}`} className={buttonClass()}>Open latest results<ArrowRight /></Link></div>}</div>
  const frame = (left: ReactNode, map: ReactNode) => <Card className="grid overflow-hidden lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]"><div className="flex flex-col p-6 lg:p-8">{left}</div><div className="relative grid min-h-72 place-items-center overflow-hidden bg-tint p-5"><div className="relative size-full">{map}</div></div></Card>
  const attention = <Card><CardHeader title="Needs attention" />{todo.length ? <ul className="divide-y divide-line/80 pb-2">{todo.map(([t, d, to]) => <li key={t}><Link to={to} className="flex gap-3 px-5 py-3 hover:bg-tint"><AlertTriangle className="mt-0.5 size-4 shrink-0 text-[#a86b00]" /><span><span className="block font-semibold">{t}</span><span className="text-[13px] text-muted">{d}</span></span></Link></li>)}</ul> : <p className="px-5 pb-5 text-muted">Every active criterion has a valid dataset and a recorded basis.</p>}</Card>
  const recent = analyses.data.length > 0 && <Card><CardHeader title="Recent analyses" action={<Link to="/app/results" className={more}>See all</Link>} /><ul className="divide-y divide-line/80 pb-2">{analyses.data.slice(0, 5).map((a) => <li key={a.id}><Link to={`/app/results/${a.id}`} className="block px-5 py-3 hover:bg-tint"><span className="flex items-center justify-between gap-3"><span className="truncate font-semibold">{a.name}</span>{a.status === 'completed' ? <span className="text-[13px] whitespace-nowrap text-muted">{date(a.created_at)}</span> : <StatusBadge status={a.status} />}</span>{a.statistics && <ClassStrip s={a.statistics} className="mt-2 h-2" />}</Link></li>)}</ul></Card>
  const demo = w.is_demo && <Alert tone="warning" className="mb-5">Every dataset in this workspace is synthetic. Use it to learn the workflow. Do not cite its results.</Alert>

  if (!latest || !s || !high) return <>{header}{demo}
    {frame(<><h2 className="text-2xl font-bold tracking-tight">{next < 0 ? 'Ready to run' : `Next: ${steps[next].label.toLowerCase()}`}</h2>
      <ol className="mt-5 -ml-3">{steps.map((x, i) => <li key={x.label}><Link to={x.to} className="flex items-center gap-4 rounded-xl px-3 py-2.5 hover:bg-tint"><span className={cn('grid size-8 shrink-0 place-items-center rounded-full border-2 text-[13px] font-bold', x.ok ? 'border-primary bg-primary text-white' : i === next ? 'border-primary text-primary' : 'border-line text-muted')}>{x.ok ? <Check className="size-4" aria-label="Done" /> : i + 1}</span><span className="min-w-0"><span className="block font-semibold">{x.label}</span><span className="block text-[13px] text-muted">{x.detail}</span></span></Link></li>)}</ol>
      {next >= 0 && <div className="mt-6"><Link to={steps[next].to} className={buttonClass()}>Continue<ArrowRight /></Link></div>}</>, <StudyMap area={w.study_area} />)}
    <div className="mt-5 grid items-start gap-5 lg:grid-cols-2">{attention}{recent}</div></>

  return <>{header}{demo}
    {frame(<><h2 className="text-[15px] font-semibold text-muted">Highly suitable land</h2>
      <p className="mt-2 text-6xl display text-primary xl:text-7xl">{num(high.km2)}<span className="ml-2 text-2xl tracking-tight text-ink">km²</span></p>
      <p className="mt-3 text-[15px]">{pct(high.percent)} of the {num(s.total.km2, 0)} km² analysed in <Link className="font-semibold underline decoration-ink/30 underline-offset-4 hover:decoration-ink" to={`/app/results/${latest.id}`}>{latest.name}</Link>, {date(latest.created_at)}.</p>
      <div className="mt-auto pt-8"><ClassStrip s={s} className="mb-3 h-4" /><ClassList s={s} /></div></>,
      image.isError ? <Alert tone="error">{errorText(image.error)}</Alert> : <StudyMap area={w.study_area} image={image.data} areas={top} active={active} onActive={setActive} />)}
    <div className="mt-5 grid gap-5 lg:grid-cols-2">
      <div className="flex min-w-0 flex-col gap-5"><Card><CardHeader title="Highest-ranked areas" description="Numbered on the map. Starting points for a site visit, not approved sites." action={<Link to={`/app/results/${latest.id}`} className={more}>Compare</Link>} />
        {results.isPending ? <Loading /> : results.isError ? <Alert tone="error" className="m-5 mt-0">{errorText(results.error)}</Alert> : top.length ? <table className="mb-2 w-full"><thead><tr className="border-b border-line text-right text-[13px] text-muted"><th className="py-2 pl-5 text-left font-medium">Area</th><th className="font-medium">Hectares</th><th className="pr-5 font-medium">Mean score</th></tr></thead><tbody className="divide-y divide-line/80">{top.map(({ properties: p }) => <tr key={p.label} className={cn('text-right', active === p.rank && 'bg-tint')} onPointerEnter={() => setActive(p.rank)} onPointerLeave={() => setActive(undefined)}><td className="py-2.5 pl-5 text-left"><span className="mr-3 inline-grid size-6 place-items-center rounded-full bg-ink text-xs font-bold text-white">{p.rank}</span><span className="font-semibold">{p.label}</span></td><td>{num(p.area_ha)}</td><td className="pr-5">{num(p.mean_score, 2)}</td></tr>)}</tbody></table> : <Empty title="No candidate areas">No connected area met the size and class you set.</Empty>}</Card>
        {attention}</div>
      <div className="flex min-w-0 flex-col gap-5"><Card><CardHeader title="What drives the score" description={r?.configuration.ahp.name} action={<Link to="/app/mcda" className={more}>Weights</Link>} /><div className="p-5">{r ? <WeightBars items={r.configuration.criteria.filter((c) => c.weight !== null).map((c) => ({ name: c.name, weight: c.weight! }))} /> : <Loading />}</div></Card>
        {recent}</div>
    </div></>
}
