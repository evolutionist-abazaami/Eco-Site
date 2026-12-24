import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, FileText, RotateCcw } from 'lucide-react'
import { Tabs } from 'radix-ui'
import { useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Cell, LabelList, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import MapView, { boundsOf, type MapLayer } from '@/components/MapView'
import { Alert, Button, Card, CardHeader, ConfirmButton, DemoBadge, Empty, Field, Input, Loading, PageHeader, Progress, Select, StatusBadge, useTitle } from '@/components/ui'
import { WeightBars } from '@/components/Weights'
import { api, download } from '@/lib/api'
import type { AnalysisDetail, AnalysisSummary, Inspection, RasterImage, Report, Results, SensitivityRun, Statistics } from '@/lib/types'
import { compact, date, describeExclusion, errorText, num, pct } from '@/lib/utils'
import { describeRule } from './Analysis'
import { Explain } from './Explorer'

export default function ResultDetail() {
  const { id } = useParams(), client = useQueryClient(), go = useNavigate()
  const status = useQuery({ queryKey: ['status', id], queryFn: () => api.get<Pick<AnalysisSummary, 'status' | 'progress' | 'stage' | 'error'>>(`/analysis/${id}/status`), refetchInterval: (q) => (['pending', 'preparing', 'processing'].includes(q.state.data?.status ?? '') ? 900 : false) })
  const detail = useQuery({ queryKey: ['analysis', id], queryFn: () => api.get<AnalysisDetail>(`/analysis/${id}`) })
  const results = useQuery({ queryKey: ['results', id], queryFn: () => api.get<Results>(`/analysis/${id}/results`), enabled: status.data?.status === 'completed', staleTime: Infinity })
  const rerun = useMutation({ mutationFn: () => api.post(`/analysis/${id}/run`), onSuccess: () => client.invalidateQueries({ queryKey: ['status', id] }) })
  useTitle(detail.data?.name ?? 'Results')
  if (status.isError || detail.isError) return <Alert tone="error">{errorText(status.error ?? detail.error)}</Alert>
  if (!status.data || !detail.data) return <Loading />
  const s = status.data, a = detail.data
  const remove = a.can_edit && <ConfirmButton size="md" title="Delete analysis?" message="Its maps, candidate areas, sensitivity runs and reports will be deleted." onConfirm={async () => { await api.delete(`/analysis/${id}`); go('/app/results'); await client.invalidateQueries({ queryKey: ['analyses'] }) }}>Delete</ConfirmButton>
  if (s.status !== 'completed') return <><PageHeader title={a.name} actions={remove} /><Card className="max-w-2xl p-6"><div className="mb-4 flex items-center justify-between"><p className="font-medium">{s.stage || 'Not started'}</p><StatusBadge status={s.status} /></div>
    {s.status === 'failed' ? <Alert tone="error">{s.error}</Alert> : s.status !== 'draft' && <><Progress value={s.progress} /><p className="mt-2 text-[13px] text-muted tabular-nums">{s.progress}% complete. You can leave this page while it runs.</p></>}
    {['failed', 'draft'].includes(s.status) && a.can_edit && <Button className="mt-4" busy={rerun.isPending} onClick={() => rerun.mutate()}><RotateCcw />{s.status === 'draft' ? 'Start analysis' : 'Try again'}</Button>}</Card></>
  if (results.isError) return <Alert tone="error">{errorText(results.error)}</Alert>
  if (!results.data) return <Loading label="Loading results" />
  return <Completed r={results.data} canEdit={a.can_edit} remove={remove} />
}

const TAB = 'border-b-2 border-transparent px-1 py-2.5 font-medium text-muted hover:text-ink data-[state=active]:border-secondary data-[state=active]:text-ink'
function Completed({ r, canEdit, remove }: { r: Results; canEdit: boolean; remove: React.ReactNode }) {
  return (
    <>
      <PageHeader title={<span className="flex flex-wrap items-center gap-3">{r.name}{r.uses_synthetic && <DemoBadge />}</span>} description={`Completed ${date(r.completed_at)}. ${r.grid.resolution_m} m cells in ${r.grid.crs_name} (${r.grid.crs}), processed in ${num(r.processing_seconds)} s.`} actions={<><Exports id={r.id} />{canEdit && <ReportButton r={r} />}{remove}</>} />
      {r.uses_synthetic && <Alert tone="warning" className="mb-5">This analysis uses synthetic data. It demonstrates the method and says nothing about real conditions.</Alert>}
      <Tabs.Root defaultValue="map"><Tabs.List className="mb-6 flex gap-6 overflow-x-auto border-b border-line" aria-label="Result sections">{[['map', 'Map and areas'], ['candidates', `Candidate areas (${r.candidates.features.length})`], ['method', 'Weights and method'], ['sensitivity', 'Sensitivity']].map(([v, l]) => <Tabs.Trigger key={v} value={v} className={`${TAB} whitespace-nowrap`}>{l}</Tabs.Trigger>)}</Tabs.List>
        <Tabs.Content value="map"><Overview r={r} /></Tabs.Content><Tabs.Content value="candidates"><Candidates r={r} /></Tabs.Content><Tabs.Content value="method"><Method r={r} /></Tabs.Content><Tabs.Content value="sensitivity"><Sensitivity r={r} canEdit={canEdit} /></Tabs.Content></Tabs.Root>
    </>
  )
}

function Exports({ id }: { id: string }) {
  const [error, setError] = useState('')
  const get = async (name: string) => { setError(''); try { await download(`/analysis/${id}/export/${name}`, name) } catch (e) { setError(errorText(e)) } }
  return <div className="relative"><Download className="pointer-events-none absolute top-2.5 left-3 size-4" /><Select aria-label="Export results" className="w-36 pl-9 font-medium" value="" onChange={(e) => get(e.target.value)}><option value="" disabled>Export</option><option value="classes.tif">Classified raster (GeoTIFF)</option><option value="suitability.tif">Suitability scores (GeoTIFF)</option><option value="scores.tif">Criterion scores (GeoTIFF)</option><option value="candidates.geojson">Candidate areas (GeoJSON)</option><option value="candidates.csv">Candidate areas (CSV)</option><option value="statistics.csv">Area statistics (CSV)</option><option value="configuration.json">Configuration (JSON)</option></Select>{error && <p role="alert" className="absolute mt-1 text-xs text-danger">{error}</p>}</div>
}

function ReportButton({ r }: { r: Results }) {
  const client = useQueryClient()
  const m = useMutation({ mutationFn: async () => { const x = await api.post<Report>('/reports/generate', { analysis_id: r.id, title: `Suitability assessment: ${r.name}`.slice(0, 200) }); await download(`/reports/${x.id}`, 'report.pdf') }, onSuccess: () => client.invalidateQueries({ queryKey: ['reports'] }) })
  return <div><Button busy={m.isPending} onClick={() => m.mutate()}><FileText />PDF report</Button>{m.isError && <p role="alert" className="text-xs text-danger">{errorText(m.error)}</p>}</div>
}

const RAMP = 'linear-gradient(90deg,#DC2626,#F59E0B,#FDE68A,#84CC16,#14532D)'
function useLayer(url: string | null) { return useQuery({ queryKey: ['layer', url], queryFn: () => api.get<RasterImage>(url!), enabled: !!url, staleTime: Infinity }) }

function useResultMap(r: Results, raster: RasterImage | undefined, opacity: number, selected?: string) {
  const fit = useMemo(() => boundsOf(r.configuration.study_area), [r])
  const layers = useMemo<MapLayer[]>(() => [
    { id: 'candidates', name: 'Candidate area', kind: 'vector', data: r.candidates, color: '#111827', outlineOnly: true, visible: true, opacity: 1, selected },
    { id: 'area', name: 'Study area', kind: 'vector', data: r.configuration.study_area, color: '#17251D', outlineOnly: true, visible: true, opacity: 0.8 },
    ...(raster ? [{ id: 'raster', name: 'Result', kind: 'raster' as const, image: raster.image, coordinates: raster.coordinates, visible: true, opacity }] : []),
  ], [r, raster, opacity, selected])
  return { fit, layers }
}
const legendOf = (s: Statistics) => s.classes.map((c) => ({ label: c.label, color: c.color }))
const Ramp = ({ low, high, background = RAMP }: { low: string; high: string; background?: string }) => <div className="flex items-center gap-2 text-xs text-muted"><span>{low}</span><span className="h-2.5 w-40 rounded-sm" style={{ background }} /><span>{high}</span></div>

function Overview({ r }: { r: Results }) {
  const [layer, setLayer] = useState('classes'), [opacity, setOpacity] = useState(0.8), [pick, setPick] = useState<{ lon: number; lat: number } | null>(null)
  const image = useLayer(`/analysis/${r.id}/layers/${layer}`), { fit, layers } = useResultMap(r, image.data, opacity)
  const inspection = useQuery({ queryKey: ['inspect', r.id, pick?.lon, pick?.lat], queryFn: () => api.get<Inspection>(`/analysis/${r.id}/inspect?lon=${pick!.lon}&lat=${pick!.lat}`), enabled: !!pick })
  const names = Object.fromEntries(r.configuration.criteria.map((c) => [c.code, c.name]))
  return (
    <div className="space-y-6">
      <div className="grid gap-4 xl:grid-cols-[1fr_340px]">
        <Card className="overflow-hidden"><div className="flex flex-wrap items-center gap-4 border-b border-line px-4 py-2.5"><Select aria-label="Map layer" className="w-auto" value={layer} onChange={(e) => setLayer(e.target.value)}><option value="classes">Suitability classes</option><option value="suitability">Suitability score</option><optgroup label="Criterion scores">{Object.keys(r.weights).map((k) => <option key={k} value={k}>{names[k]}</option>)}</optgroup></Select><label className="flex items-center gap-2 text-[13px] text-muted">Opacity<input type="range" min={0} max={1} step={0.05} value={opacity} onChange={(e) => setOpacity(Number(e.target.value))} className="accent-primary" /></label>{layer !== 'classes' && <Ramp low="1, worst" high="5, best" />}</div>
          <MapView className="h-[560px] rounded-none border-0" layers={layers} fit={fit} legend={layer === 'classes' ? legendOf(r.statistics) : undefined} title={r.name} demo={r.uses_synthetic} onPick={setPick} /></Card>
        <Card className="max-h-[614px] overflow-y-auto"><CardHeader title="Why this score?" /><div className="p-5">{!pick ? <p className="text-muted">Click anywhere in the study area to see each criterion’s value, score and contribution, and any rule that excludes the location.</p> : inspection.isPending ? <p className="text-muted">Reading the rasters</p> : inspection.isError ? <Alert tone="error">{errorText(inspection.error)}</Alert> : <><p className="mb-2 text-xs text-muted tabular-nums">{num(pick.lat, 5)}, {num(pick.lon, 5)}</p><Explain data={inspection.data} /></>}</div></Card>
      </div>
      {r.warnings.map((w) => <Alert key={w} tone="warning">{w}</Alert>)}
      <AreaSummary s={r.statistics} />
      <Card><CardHeader title="What excluded the land" description="Rules overlap, so these areas add up to more than the excluded total." /><div className="p-5"><ExclusionBars r={r} /></div></Card>
    </div>
  )
}

function ExclusionBars({ r }: { r: Results }) {
  const rows = [...r.statistics.exclusions].sort((a, b) => b.km2 - a.km2), max = Math.max(...rows.map((x) => x.km2), 0.001)
  if (!rows.length) return <p className="text-muted">No exclusion rules were applied.</p>
  return <ul className="grid gap-x-10 gap-y-3 md:grid-cols-2">{rows.map((x) => { const c = r.configuration.criteria.find((k) => k.code === x.key)!; return <li key={x.key} title={`${x.name}: ${num(x.km2, 2)} km²`}><div className="flex justify-between gap-3"><span>{x.name} <span className="text-[13px] text-muted">{describeExclusion(c.exclusion, c.unit)}</span></span><span className="tabular-nums">{num(x.km2)} km²</span></div><div className="mt-1 h-2 rounded-r bg-tint"><div className="h-full rounded-r bg-[#5B1212]" style={{ width: `${(100 * x.km2) / max}%` }} /></div></li> })}</ul>
}

const tooltip = { contentStyle: { borderRadius: 6, border: '1px solid #dfe7e1', fontSize: 12 }, itemStyle: { color: '#17251d' } }
function AreaSummary({ s }: { s: Statistics }) {
  const shown = s.classes.filter((c) => c.cells)
  return (
    <Card><CardHeader title="Area by suitability class" description={`${num(s.total.km2)} km² analysed`} /><div className="grid items-center gap-6 p-5 lg:grid-cols-[220px_1fr_1.25fr]">
      <div className="relative h-52" aria-hidden><ResponsiveContainer><PieChart><Pie data={shown} dataKey="km2" nameKey="label" innerRadius={62} outerRadius={92} stroke="#fff" strokeWidth={2} startAngle={90} endAngle={-270} isAnimationActive={false}>{shown.map((c) => <Cell key={c.key} fill={c.color} />)}</Pie><Tooltip {...tooltip} formatter={(v) => `${num(Number(v), 2)} km²`} /></PieChart></ResponsiveContainer><div className="pointer-events-none absolute inset-0 grid place-content-center text-center"><span className="text-2xl font-semibold">{pct(s.classes[0].percent)}</span><span className="text-xs text-muted">highly suitable</span></div></div>
      <div className="h-52" aria-hidden><ResponsiveContainer><BarChart data={s.classes} layout="vertical" margin={{ left: 0, right: 44 }}><CartesianGrid horizontal={false} stroke="#edf1ee" /><XAxis type="number" tick={{ fontSize: 11, fill: '#64748b' }} axisLine={false} tickLine={false} unit=" km²" /><YAxis type="category" dataKey="label" width={128} tick={{ fontSize: 12, fill: '#17251d' }} axisLine={false} tickLine={false} /><Tooltip {...tooltip} cursor={{ fill: '#edf4ef' }} formatter={(v) => [`${num(Number(v), 2)} km²`, 'Area']} /><Bar dataKey="km2" barSize={16} radius={[0, 4, 4, 0]} isAnimationActive={false}>{s.classes.map((c) => <Cell key={c.key} fill={c.color} />)}<LabelList dataKey="km2" position="right" formatter={(v) => num(Number(v))} style={{ fontSize: 11, fill: '#17251d' }} /></Bar></BarChart></ResponsiveContainer></div>
      <table className="w-full text-[13px]"><thead><tr className="border-b border-line text-right text-muted"><th className="py-1.5 text-left font-medium">Class</th><th className="font-medium">km²</th><th className="font-medium">Hectares</th><th className="font-medium">Share</th></tr></thead><tbody>{s.classes.map((c) => <tr key={c.key} className="border-b border-line/60 text-right"><td className="py-1.5 text-left"><span className="mr-2 inline-block size-2.5 rounded-[2px]" style={{ background: c.color }} />{c.label}</td><td>{num(c.km2, 2)}</td><td>{num(c.hectares, 0)}</td><td>{pct(c.percent)}</td></tr>)}<tr className="border-b border-line/60 text-right"><td className="py-1.5 text-left"><span className="mr-2 inline-block size-2.5 rounded-[2px] border border-muted" />No data</td><td>{num(s.nodata.km2, 2)}</td><td>{num(s.nodata.hectares, 0)}</td><td>{pct(s.nodata.percent)}</td></tr><tr className="text-right font-semibold"><td className="py-1.5 text-left">Total</td><td>{num(s.total.km2, 2)}</td><td>{num(s.total.hectares, 0)}</td><td>100%</td></tr></tbody></table></div></Card>
  )
}

function Candidates({ r }: { r: Results }) {
  const all = r.candidates.features, [sel, setSel] = useState(all[0]?.properties.label), image = useLayer(`/analysis/${r.id}/layers/classes`), current = all.find((f) => f.properties.label === sel)
  const { layers, fit } = useResultMap(r, image.data, 0.6, sel), p = current?.properties, criteria = r.configuration.criteria, cfg = r.configuration.processing
  const zoom = useMemo(() => { const b = boundsOf(current?.geometry); return b ? ([b[0] - 0.02, b[1] - 0.02, b[2] + 0.02, b[3] + 0.02] as typeof b) : fit }, [current, fit])
  if (!p) return <Card><Empty title="No candidate areas">No connected area of at least {compact(cfg.candidate_min_area_ha)} ha reached the required class. This is a finding, not an error. Review the constraints and thresholds before relaxing them.</Empty></Card>
  return (
    <div className="space-y-6"><Alert>Candidate areas are connected patches of at least {compact(cfg.candidate_min_area_ha)} ha, ranked by mean score. They are starting points for field assessment, not approved sites.</Alert>
      <div className="grid gap-6 xl:grid-cols-2"><MapView className="h-[430px]" layers={layers} fit={zoom} legend={legendOf(r.statistics)} title={r.name} demo={r.uses_synthetic} onPick={(x) => { const f = x.features.find((y) => y.layer === 'Candidate area'); if (f) setSel(String(f.properties.label)) }} />
        <Card className="max-h-[430px] overflow-auto"><table className="w-full"><thead className="sticky top-0 bg-surface"><tr className="border-b border-line text-right text-[13px] text-muted"><th className="px-4 py-2.5 text-left font-medium">Area</th><th className="px-4 font-medium">Hectares</th><th className="px-4 font-medium">Mean score</th><th className="px-4 text-left font-medium">Class</th></tr></thead><tbody className="divide-y divide-line">{all.map(({ properties: c }) => <tr key={c.label} className={c.label === sel ? 'bg-tint' : 'hover:bg-tint'}><td className="px-4 py-2.5"><button aria-pressed={c.label === sel} className="font-medium underline-offset-2 hover:underline" onClick={() => setSel(c.label)}>{c.label}</button></td><td className="px-4 text-right">{num(c.area_ha)}</td><td className="px-4 text-right">{num(c.mean_score, 2)}</td><td className="px-4">{c.suitability_class}</td></tr>)}</tbody></table></Card></div>
      <div className="grid gap-6 xl:grid-cols-2">
        <Card><CardHeader title={`${p.label} in detail`} description={`Centre ${num(p.location[1], 5)}, ${num(p.location[0], 5)}. Score ${num(p.min_score, 2)} to ${num(p.max_score, 2)}. Compactness ${num(p.compactness, 2)}, where 1 is a circle.`} /><table className="w-full text-[13px]"><thead><tr className="border-b border-line text-left text-muted"><th className="px-5 py-2 font-medium">Criterion</th><th className="font-medium">Value inside the area</th><th className="font-medium">Exclusion rule</th></tr></thead><tbody className="divide-y divide-line">{criteria.map((c) => { const v = p.criterion_values[c.code], coded = c.code in r.labels || c.derivation === 'categorical'; return <tr key={c.code}><td className="px-5 py-2">{c.name}</td><td>{c.derivation === 'presence' ? 'Outside the mapped area' : !v ? 'No data' : coded ? (v.min === v.max ? (r.labels[c.code]?.[v.min] ?? compact(v.min)) : 'More than one class') : `${compact(v.mean)} ${c.unit} (${compact(v.min)} to ${compact(v.max)})`}</td><td>{c.exclusion ? `${describeExclusion(c.exclusion, c.unit)}: not triggered` : 'None'}</td></tr> })}</tbody></table></Card>
        <Card><CardHeader title="Compare the ten highest-ranked areas" description="Size in hectares" /><div className="h-80 p-4"><ResponsiveContainer><BarChart data={all.slice(0, 10).map((f) => f.properties)} margin={{ top: 18, right: 8, left: -12 }} onClick={(e) => e.activeLabel && setSel(String(e.activeLabel))}><CartesianGrid vertical={false} stroke="#edf1ee" /><XAxis dataKey="label" tick={{ fontSize: 11, fill: '#64748b' }} axisLine={false} tickLine={false} /><YAxis tick={{ fontSize: 11, fill: '#64748b' }} axisLine={false} tickLine={false} /><Tooltip {...tooltip} cursor={{ fill: '#edf4ef' }} formatter={(v, _n, i) => [`${num(Number(v))} ha, mean score ${num((i.payload as { mean_score: number }).mean_score, 2)}`, 'Size']} /><Bar dataKey="area_ha" fill="#16A34A" maxBarSize={36} radius={[4, 4, 0, 0]} isAnimationActive={false}><LabelList dataKey="area_ha" position="top" formatter={(v) => num(Number(v), 0)} style={{ fontSize: 11, fill: '#17251d' }} /></Bar></BarChart></ResponsiveContainer></div></Card></div></div>
  )
}

function Method({ r }: { r: Results }) {
  const { ahp, criteria } = r.configuration, x = ahp.results
  return (
    <div className="grid gap-6 xl:grid-cols-[360px_1fr]"><div className="space-y-6"><Card><CardHeader title="Criterion weights" description={ahp.name} /><div className="p-5"><WeightBars items={criteria.filter((c) => c.weight !== null).map((c) => ({ name: c.name, weight: c.weight! }))} /></div></Card>
      <Card><CardHeader title="Consistency" /><div className="space-y-3 p-5"><p>CR = {num(x.consistency_ratio, 4)}, λmax = {num(x.lambda_max, 4)}, CI = {num(x.consistency_index, 4)}, RI = {num(x.random_index, 2)}</p>{!x.is_consistent && <Alert tone="warning">The consistency ratio is 0.10 or greater. The judgments should be revised.</Alert>}<p className="text-[13px] text-muted">Judgments: {ahp.expert_source}</p></div></Card></div>
      <Card className="overflow-x-auto"><CardHeader title="How each criterion was used" description="Stored with the analysis when it was created. Later edits do not change it." /><table className="w-full min-w-[720px] text-[13px]"><thead><tr className="border-b border-line text-left text-muted">{['Criterion', 'Dataset and source', 'Scoring rule', 'Exclusion', 'Basis'].map((h) => <th key={h} className="px-4 py-2 font-medium">{h}</th>)}</tr></thead><tbody className="divide-y divide-line">{criteria.map((c) => <tr key={c.code} className="align-top"><td className="px-4 py-2.5 font-medium">{c.name}</td><td className="px-4 py-2.5">{c.dataset.name}<span className="block text-muted">{c.dataset.data_source || 'Source not stated'}, {date(c.dataset.acquisition_date)}</span></td><td className="px-4 py-2.5">{describeRule(c.standardisation, c.unit)}</td><td className="px-4 py-2.5">{describeExclusion(c.exclusion, c.unit)}</td><td className="px-4 py-2.5 capitalize" title={c.justification}>{c.justification_status}</td></tr>)}</tbody></table></Card></div>
  )
}

function Sensitivity({ r, canEdit }: { r: Results; canEdit: boolean }) {
  const client = useQueryClient(), base = `/analysis/${r.id}/sensitivity`, names = Object.fromEntries(r.configuration.criteria.map((c) => [c.code, c.name]))
  const runs = useQuery({ queryKey: ['sensitivity', r.id], queryFn: () => api.get<SensitivityRun[]>(base) }), [open, setOpen] = useState<string | null>(null)
  const [w, setW] = useState<Record<string, number>>(() => Object.fromEntries(Object.entries(r.weights).map(([k, v]) => [k, Math.round(v * 1000) / 10]))), [name, setName] = useState(''), [change, setChange] = useState(20)
  const done = async (x: SensitivityRun) => { await client.invalidateQueries({ queryKey: ['sensitivity', r.id] }); setOpen(x.id) }
  const scenario = useMutation({ mutationFn: () => api.post<SensitivityRun>(`${base}/scenario`, { name, weights: w }), onSuccess: done }), oat = useMutation({ mutationFn: () => api.post<SensitivityRun>(`${base}/one-at-a-time`, { change: change / 100 }), onSuccess: done })
  const total = Object.values(w).reduce((a, b) => a + b, 0), run = runs.data?.find((x) => x.id === open) ?? runs.data?.[0]
  return (
    <div className="grid gap-6 xl:grid-cols-[360px_1fr]"><div className="space-y-6">
      {canEdit && <><Card><CardHeader title="Test every weight" description="Raises and lowers each weight in turn and rescales the others. Shows where the class is unstable." /><form className="flex items-end gap-3 p-5" onSubmit={(e) => { e.preventDefault(); oat.mutate() }}><Field label="Change (%)" className="flex-1"><Input type="number" min={1} max={90} value={change} onChange={(e) => setChange(Number(e.target.value))} /></Field><Button type="submit" busy={oat.isPending}>Run test</Button></form>{oat.isError && <Alert tone="error" className="mx-5 mb-5">{errorText(oat.error)}</Alert>}</Card>
        <Card><CardHeader title="Try other weights" description="Values are rescaled to 100%. The original analysis is not changed." /><form className="space-y-3 p-5" onSubmit={(e) => { e.preventDefault(); scenario.mutate() }}>{Object.keys(w).map((k) => <label key={k} className="block text-[13px]"><span className="flex justify-between"><span>{names[k]}</span><span className="tabular-nums">{total ? num((100 * w[k]) / total) : 0}%</span></span><input type="range" min={0} max={60} step={0.5} value={w[k]} onChange={(e) => setW({ ...w, [k]: Number(e.target.value) })} className="w-full accent-primary" /></label>)}<Field label="Scenario name"><Input required value={name} onChange={(e) => setName(e.target.value)} placeholder="Water given priority" /></Field>{scenario.isError && <Alert tone="error">{errorText(scenario.error)}</Alert>}<Button type="submit" busy={scenario.isPending} disabled={!total}>Recalculate</Button></form></Card></>}
      {!!runs.data?.length && <Card><CardHeader title="Saved runs" /><ul className="divide-y divide-line">{runs.data.map((x) => <li key={x.id}><button aria-pressed={x.id === run?.id} onClick={() => setOpen(x.id)} className={`w-full px-5 py-3 text-left hover:bg-tint ${x.id === run?.id ? 'bg-tint' : ''}`}><span className="block font-medium">{x.name}</span><span className="text-[13px] text-muted">{x.kind === 'scenario' ? `${pct(x.results.changed_percent!)} of scored land changes class` : `${pct(x.results.stable_percent!)} of scored land is stable`}</span></button></li>)}</ul></Card>}</div>
      <div className="min-w-0">{runs.isPending ? <Loading /> : run ? (run.kind === 'scenario' ? <Scenario key={run.id} r={r} run={run} names={names} /> : <OneAtATime key={run.id} r={r} run={run} names={names} />) : <Card><Empty title="No sensitivity runs yet">Test whether the result depends heavily on any single weight.</Empty></Card>}</div></div>
  )
}

function Scenario({ r, run, names }: { r: Results; run: SensitivityRun; names: Record<string, string> }) {
  const [layer, setLayer] = useState('difference'), x = run.results, url = layer === 'baseline' ? `/analysis/${r.id}/layers/classes` : `/analysis/${r.id}/sensitivity/${run.id}/layers/${layer}`
  const image = useLayer(url), { layers, fit } = useResultMap(r, image.data, 0.85), alt = x.statistics!.classes
  return (
    <div className="space-y-6"><Card className="overflow-hidden"><div className="flex flex-wrap items-center gap-4 border-b border-line px-4 py-2.5"><Select aria-label="Comparison layer" className="w-auto" value={layer} onChange={(e) => setLayer(e.target.value)}><option value="difference">Difference in score</option><option value="classes">Alternative classes</option><option value="baseline">Baseline classes</option></Select>{layer === 'difference' && image.data && <Ramp low={`${num(image.data.min, 2)} lower`} high={`+${num(image.data.max, 2)} higher`} background="linear-gradient(90deg,#67001f,#f4a582,#f7f7f7,#92c5de,#053061)" />}</div>{image.isError && <Alert tone="error" className="m-3">{errorText(image.error)}</Alert>}<MapView className="h-[430px] rounded-none border-0" layers={layers} fit={fit} legend={layer === 'difference' ? undefined : legendOf(r.statistics)} title={`${r.name}: ${run.name}`} demo={r.uses_synthetic} /></Card>
      <div className="grid gap-6 lg:grid-cols-2"><Card><CardHeader title={run.name} description={`${pct(x.changed_percent!)} of scored land changes class.`} /><table className="w-full text-[13px]"><thead><tr className="border-b border-line text-right text-muted"><th className="px-5 py-2 text-left font-medium">Class (km²)</th><th className="font-medium">Baseline</th><th className="font-medium">Alternative</th><th className="px-5 font-medium">Change</th></tr></thead><tbody>{r.statistics.classes.map((c, i) => { const d = alt[i].km2 - c.km2; return <tr key={c.key} className="border-b border-line/60 text-right"><td className="px-5 py-2 text-left"><span className="mr-2 inline-block size-2.5 rounded-[2px]" style={{ background: c.color }} />{c.label}</td><td>{num(c.km2, 2)}</td><td>{num(alt[i].km2, 2)}</td><td className="px-5">{d > 0 ? '+' : ''}{num(d, 2)}</td></tr> })}</tbody></table></Card>
        <Card><CardHeader title="Weights" /><div className="p-5"><WeightBars compare={['Alternative', 'Baseline']} items={Object.entries(x.weights!).map(([k, v]) => ({ name: names[k], weight: v, other: r.weights[k] }))} /></div></Card></div></div>
  )
}

function OneAtATime({ r, run, names }: { r: Results; run: SensitivityRun; names: Record<string, string> }) {
  const image = useLayer(`/analysis/${r.id}/sensitivity/${run.id}/layers/instability`), { layers, fit } = useResultMap(r, image.data, 0.9), x = run.results, change = Math.round(100 * run.parameters.change!)
  const rows = [...new Set(x.runs!.map((i) => i.code))].map((code) => ({ code, down: x.runs!.find((i) => i.code === code && i.change < 0)!.changed_percent, up: x.runs!.find((i) => i.code === code && i.change > 0)!.changed_percent })).sort((a, b) => Math.max(b.up, b.down) - Math.max(a.up, a.down)), max = Math.max(...rows.flatMap((i) => [i.up, i.down]), 0.01)
  return (
    <div className="space-y-6"><Card className="overflow-hidden"><div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-3"><p><strong>{pct(x.stable_percent!)}</strong> of scored land keeps its class in every test.</p>{image.data && <Ramp low="Stable" high={`Changes in ${pct(image.data.max * 100, 0)} of tests`} background="linear-gradient(90deg,#fcfbfd,#9e9ac8,#3f007d)" />}</div>{image.isError && <Alert tone="error" className="m-3">{errorText(image.error)}</Alert>}<MapView className="h-[430px] rounded-none border-0" layers={layers} fit={fit} title={`${r.name}: class stability`} demo={r.uses_synthetic} /></Card>
      <Card><CardHeader title="Which weights matter most" description={`Share of scored land that changes class when one weight moves by ${change}%`} /><table className="w-full text-[13px]"><thead><tr className="border-b border-line text-left text-muted"><th className="px-5 py-2 font-medium">Criterion</th><th className="w-[34%] font-medium">Weight {change}% lower</th><th className="w-[34%] pr-5 font-medium">Weight {change}% higher</th></tr></thead><tbody>{rows.map((i) => <tr key={i.code} className="border-b border-line/60"><td className="px-5 py-2">{names[i.code]}</td>{[i.down, i.up].map((v, k) => <td key={k} className="pr-5"><span className="flex items-center gap-2"><span className="h-2 min-w-px rounded-r bg-[#6A51A3]" style={{ width: `${(75 * v) / max}%` }} /><span className="tabular-nums">{pct(v)}</span></span></td>)}</tr>)}</tbody></table></Card></div>
  )
}
