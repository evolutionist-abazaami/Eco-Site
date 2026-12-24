import { useQueries, useQuery } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, Eye, EyeOff } from 'lucide-react'
import { useMemo, useState } from 'react'
import MapView, { boundsOf, type LegendItem, type MapLayer } from '@/components/MapView'
import { Alert, Button, Card, Empty, Loading, Select, useTitle } from '@/components/ui'
import { api } from '@/lib/api'
import { useSession, useWorkspace } from '@/lib/session'
import type { AnalysisSummary, Dataset, Inspection, Preview, RasterImage, Results } from '@/lib/types'
import { CATEGORIES, categoryLabel, classColor, cn, compact, errorText, num } from '@/lib/utils'

interface Entry { id: string; name: string; group: string; dataset?: Dataset }
interface Setting { visible: boolean; opacity: number }

export default function Explorer() {
  useTitle('GIS explorer')
  const { workspaceId } = useSession(), ws = useWorkspace()
  const datasets = useQuery({ queryKey: ['datasets', workspaceId], queryFn: () => api.get<Dataset[]>(`/datasets?workspace_id=${workspaceId}`), enabled: !!workspaceId })
  const analyses = useQuery({ queryKey: ['analyses', workspaceId], queryFn: () => api.get<AnalysisSummary[]>(`/analysis?workspace_id=${workspaceId}`), enabled: !!workspaceId })
  const completed = analyses.data?.filter((a) => a.status === 'completed') ?? []
  const [picked, setPicked] = useState<string | null>(null), analysis = picked ?? completed[0]?.id ?? ''
  const results = useQuery({ queryKey: ['results', analysis], queryFn: () => api.get<Results>(`/analysis/${analysis}/results`), enabled: !!analysis })
  const [settings, setSettings] = useState<Record<string, Setting>>({}), [order, setOrder] = useState<string[]>([])
  const [pick, setPick] = useState<{ lon: number; lat: number; features: { layer: string; properties: Record<string, unknown> }[] } | null>(null)
  const inspection = useQuery({ queryKey: ['inspect', analysis, pick?.lon, pick?.lat], queryFn: () => api.get<Inspection>(`/analysis/${analysis}/inspect?lon=${pick!.lon}&lat=${pick!.lat}`), enabled: !!analysis && !!pick })

  const entries = useMemo<Entry[]>(() => [
    { id: 'study', name: 'Study area boundary', group: 'Study area' },
    ...(analysis ? [{ id: 'candidates', name: 'Candidate areas', group: 'Analysis results' }, { id: 'classes', name: 'Suitability classes', group: 'Analysis results' }] : []),
    ...(datasets.data ?? []).filter((d) => d.status === 'ready').sort((a, b) => Number(a.kind === 'raster') - Number(b.kind === 'raster')).map((d) => ({ id: d.id, name: d.name, group: categoryLabel(d.category), dataset: d })),
  ], [analysis, datasets.data])
  const sorted = useMemo(() => { const at = (e: Entry) => { const i = order.indexOf(e.id); return i < 0 ? order.length + entries.indexOf(e) : i }; return [...entries].sort((a, b) => at(a) - at(b)) }, [entries, order])
  const setting = (id: string): Setting => settings[id] ?? { visible: ['study', 'candidates', 'classes'].includes(id), opacity: id === 'classes' ? 0.75 : 1 }
  const change = (id: string, p: Partial<Setting>) => setSettings((s) => ({ ...s, [id]: { ...setting(id), ...p } }))
  const move = (i: number, d: number) => { const ids = sorted.map((e) => e.id); [ids[i], ids[i + d]] = [ids[i + d], ids[i]]; setOrder(ids) }

  // Only layers that have been switched on are downloaded.
  const shown = entries.filter((e) => e.dataset && setting(e.id).visible)
  const previews = useQueries({ queries: shown.map((e) => ({ queryKey: ['preview', e.id], queryFn: () => api.get<Preview>(`/datasets/${e.id}/preview`), staleTime: Infinity })) })
  const classes = useQuery({ queryKey: ['layer', analysis, 'classes'], queryFn: () => api.get<RasterImage>(`/analysis/${analysis}/layers/classes`), enabled: !!analysis, staleTime: Infinity })
  const byId = Object.fromEntries(shown.map((e, i) => [e.id, previews[i].data]))
  const layers: MapLayer[] = sorted.flatMap((e): MapLayer[] => {
    const base = { id: e.id, name: e.name, ...setting(e.id) }
    if (e.id === 'study') return ws.data?.study_area ? [{ ...base, kind: 'vector', data: ws.data.study_area, color: '#10201A', outlineOnly: true }] : []
    if (e.id === 'candidates') return results.data ? [{ ...base, kind: 'vector', data: results.data.candidates, color: '#111827', outlineOnly: true }] : []
    if (e.id === 'classes') return classes.data ? [{ ...base, kind: 'raster', ...classes.data }] : []
    const p = byId[e.id]
    if (!p) return []
    return p.type === 'vector' ? [{ ...base, kind: 'vector', data: p.geojson, color: CATEGORIES[e.dataset!.category].color }] : [{ ...base, kind: 'raster', image: p.image, coordinates: p.coordinates }]
  })
  const legend: LegendItem[] = [
    ...(setting('classes').visible && results.data ? results.data.statistics.classes.map((c) => ({ label: c.label, color: classColor(c.code) })) : []),
    ...shown.filter((e) => e.dataset!.kind === 'vector').map((e) => ({ label: e.name, color: CATEGORIES[e.dataset!.category].color })),
  ]
  const fit = useMemo(() => boundsOf(ws.data?.study_area), [ws.data?.study_area])
  if (!workspaceId) return <Card><Empty title="Choose or create a workspace to open the map" /></Card>
  if (ws.isPending || datasets.isPending) return <Loading />
  const failed = previews.find((p) => p.isError), synthetic = !!ws.data?.is_demo || shown.some((e) => e.dataset!.is_synthetic) || (setting('classes').visible && !!results.data?.uses_synthetic)
  return (
    <div className="grid gap-4 lg:h-[calc(100vh-8rem)] lg:min-h-[560px] lg:grid-cols-[290px_1fr_300px]">
      <Card className="flex min-h-0 flex-col"><div className="border-b border-line px-4 py-3"><h1 className="font-semibold">Layers</h1>{completed.length > 0 && <Select aria-label="Analysis shown" className="mt-2" value={analysis} onChange={(e) => setPicked(e.target.value)}>{completed.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</Select>}</div>
        <ul className="flex-1 divide-y divide-line overflow-y-auto">{sorted.map((e, i) => { const s = setting(e.id), p = byId[e.id]; return (
          <li key={e.id} className="px-3 py-2.5"><div className="flex items-start gap-1.5">
            <Button variant="ghost" size="icon" className="-ml-1" aria-pressed={s.visible} aria-label={`${s.visible ? 'Hide' : 'Show'} ${e.name}`} onClick={() => change(e.id, { visible: !s.visible })}>{s.visible ? <Eye className="text-secondary" /> : <EyeOff className="text-muted" />}</Button>
            <div className="min-w-0 flex-1 pt-0.5"><p className={cn('truncate text-[13px] font-medium', !s.visible && 'text-muted')} title={e.name}>{e.name}</p><p className="truncate text-xs text-muted">{e.group}</p></div>
            <div className="flex"><button className="p-1 text-muted hover:text-ink disabled:opacity-30" aria-label={`Move ${e.name} up`} disabled={!i} onClick={() => move(i, -1)}><ArrowUp className="size-3.5" /></button><button className="p-1 text-muted hover:text-ink disabled:opacity-30" aria-label={`Move ${e.name} down`} disabled={i === sorted.length - 1} onClick={() => move(i, 1)}><ArrowDown className="size-3.5" /></button></div></div>
            {s.visible && <div className="mt-1 flex items-center gap-2 pl-8 text-xs text-muted"><input type="range" min={0} max={1} step={0.05} value={s.opacity} aria-label={`Opacity of ${e.name}`} className="flex-1 accent-primary" onChange={(x) => change(e.id, { opacity: Number(x.target.value) })} /><span className="w-9 text-right">{Math.round(s.opacity * 100)}%</span></div>}
            {s.visible && p?.type === 'raster' && !p.classes && <div data-testid="raster-range" className="mt-1 pl-8 text-xs text-muted"><div className="h-2 rounded-sm" style={{ background: 'linear-gradient(90deg,#440154,#3b528b,#21918c,#5ec962,#fde725)' }} /><div className="flex justify-between"><span>{compact(p.min)}</span><span>{compact(p.max)}</span></div></div>}
            {s.visible && p?.type === 'vector' && p.truncated && <p className="mt-1 pl-8 text-xs text-amber-800">Preview shows the first 4,000 features. Analyses use them all.</p>}</li>) })}</ul></Card>
      <div className="flex min-h-[420px] flex-col gap-2">{failed && <Alert tone="error">{errorText(failed.error)}</Alert>}<MapView className="min-h-0 flex-1" layers={layers} fit={fit} legend={legend} title={ws.data?.name} demo={synthetic} onPick={setPick} /></div>
      <Card className="min-h-0 overflow-y-auto"><h2 className="border-b border-line px-4 py-3 font-semibold">Inspect</h2>
        {!pick ? <p className="px-4 py-5 text-muted">Click the map to see feature attributes and, where an analysis covers the location, why it received its score.</p> : <div className="space-y-5 px-4 py-4">
          <p className="text-xs text-muted">{num(pick.lat, 5)}, {num(pick.lon, 5)}</p>
          {analysis && (inspection.isPending ? <p className="text-muted">Reading the rasters</p> : inspection.data && <Explain data={inspection.data} />)}
          {pick.features.map((f, i) => <div key={i}><h3 className="mb-1 text-[13px] font-semibold">{f.layer}</h3><dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-[13px]">{Object.entries(f.properties).filter(([, v]) => typeof v !== 'string' || v.length < 200).map(([k, v]) => <div key={k} className="contents"><dt className="text-muted">{k.replaceAll('_', ' ')}</dt><dd className="break-words">{typeof v === 'number' ? compact(v) : String(v ?? '')}</dd></div>)}</dl></div>)}
          {!pick.features.length && !analysis && <p className="text-muted">No feature here.</p>}</div>}</Card>
    </div>
  )
}

/** Why a location has its score: each criterion's value, score and contribution. */
export function Explain({ data }: { data: Inspection }) {
  if (!data.inside) return <p className="text-muted">This location is outside the study area.</p>
  const excluding = data.criteria!.filter((c) => c.excludes), scored = data.criteria!.filter((c) => c.weight !== null).sort((a, b) => (b.contribution ?? 0) - (a.contribution ?? 0))
  return (
    <div><p className="flex items-center gap-2 text-base font-semibold"><span className="size-3.5 rounded-[3px]" style={{ background: data.class_code == null ? '#fff' : classColor(data.class_code) }} />{data.class_label}{data.score != null && <span className="ml-auto">{num(data.score, 2)} / 5</span>}</p>
      {excluding.length > 0 && <Alert tone="error" className="mt-2">Excluded by {excluding.map((c) => c.name.toLowerCase()).join(', ')}. An exclusion overrides the weighted score.</Alert>}
      {data.class_code === 255 && <p className="mt-1 text-muted">At least one criterion has no usable value here.</p>}
      <table className="mt-3 w-full text-xs"><thead><tr className="border-b border-line text-left text-muted"><th className="py-1 font-medium">Criterion</th><th className="py-1 text-right font-medium">Score</th><th className="py-1 text-right font-medium">Weight</th><th className="py-1 text-right font-medium">Adds</th></tr></thead>
        <tbody>{scored.map((c) => <tr key={c.code} className="border-b border-line/60 align-top"><td className="py-1.5 pr-2">{c.name}<span className="block text-muted">{c.label ?? (c.value === null ? 'No data' : `${compact(c.value)} ${c.unit === 'class' ? '' : c.unit}`)}</span></td><td className="py-1.5 text-right">{c.score === null ? '–' : num(c.score, 1)}</td><td className="py-1.5 text-right">{num(c.weight! * 100, 0)}%</td><td className="py-1.5 text-right font-medium">{c.contribution === null ? '–' : num(c.contribution, 2)}</td></tr>)}</tbody></table></div>
  )
}
