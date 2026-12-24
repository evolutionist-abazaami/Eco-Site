import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight, Pencil, Play } from 'lucide-react'
import { useMemo, useState, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { CriterionEditor, DatasetSelect } from '@/components/CriterionEditor'
import MapView, { boundsOf, type MapLayer } from '@/components/MapView'
import { Alert, Badge, Button, buttonClass, Card, Check, Empty, Field, Input, Loading, PageHeader, Select, Textarea, useTitle } from '@/components/ui'
import { WeightBars } from '@/components/Weights'
import { api } from '@/lib/api'
import { useSession, useWorkspace } from '@/lib/session'
import type { AHPConfig, AnalysisSummary, Criterion, Dataset, Processing, Standardisation, WorkspaceDetail } from '@/lib/types'
import { cn, compact, criterionBody, describeExclusion, errorText, num } from '@/lib/utils'
import { TypeBadge, useCriteria, useDatasets } from './Criteria'
import { useConfigurations } from './Mcda'

const STEPS = ['Workspace', 'Study area', 'Criteria', 'Datasets', 'Standardisation', 'AHP weights', 'Exclusions', 'Processing', 'Review and run']

export default function Analysis() {
  useTitle('Run analysis')
  const { workspaceId } = useSession(), ws = useWorkspace(), criteria = useCriteria(), datasets = useDatasets(), configs = useConfigurations()
  if (!workspaceId) return <Card><Empty title="Create a workspace before running an analysis" /></Card>
  if (ws.isPending || criteria.isPending || datasets.isPending || configs.isPending) return <Loading />
  if (!ws.data || !criteria.data || !datasets.data || !configs.data) return <Alert tone="error">{errorText(ws.error ?? criteria.error ?? datasets.error ?? configs.error)}</Alert>
  if (!ws.data.can_edit) return <Card><Empty title="You can view this workspace but not run analyses in it" /></Card>
  return <Wizard key={workspaceId} ws={ws.data} criteria={criteria.data.filter((c) => c.is_active)} datasets={datasets.data} configs={configs.data} />
}

export function describeRule(s: Standardisation | null, unit: string): string {
  if (!s) return 'Not scored'
  if (s.method === 'linear') return `Linear, ${compact(s.min)} to ${compact(s.max)} ${unit}`
  if (s.method === 'categorical') return Object.entries(s.scores).map(([k, v]) => `${k}: ${v}`).join(', ')
  return s.classes.map((c) => `${c.min === null ? `below ${compact(c.max!)}` : c.max === null ? `from ${compact(c.min)}` : `${compact(c.min)} to ${compact(c.max)}`}: ${c.score}`).join(', ')
}

function Wizard({ ws, criteria, datasets, configs }: { ws: WorkspaceDetail; criteria: Criterion[]; datasets: Dataset[]; configs: AHPConfig[] }) {
  const { workspaces, setWorkspaceId } = useSession(), client = useQueryClient(), go = useNavigate()
  const weighted = criteria.filter((c) => c.criterion_type !== 'constraint'), constraints = criteria.filter((c) => c.criterion_type === 'constraint')
  const [step, setStep] = useState(0), [codes, setCodes] = useState<string[]>(() => configs[0]?.criteria_codes.filter((k) => weighted.some((c) => c.code === k)) ?? weighted.map((c) => c.code))
  const [excluding, setExcluding] = useState<string[]>(() => constraints.filter((c) => c.dataset_id).map((c) => c.code)), [configId, setConfigId] = useState<string | null>(null), [editing, setEditing] = useState<Criterion | null>(null), [accept, setAccept] = useState(false)
  const [p, setP] = useState<Processing>({ resolution_m: 30, buffer_m: 3000, breaks: [2, 3, 4], candidate_min_area_ha: 10, candidate_min_class: 4 }), [name, setName] = useState(''), [objective, setObjective] = useState('')
  const matching = configs.filter((c) => c.criteria_codes.length === codes.length && c.criteria_codes.every((k) => codes.includes(k))), config = matching.find((c) => c.id === configId) ?? matching[0]
  const used = criteria.filter((c) => codes.includes(c.code) || excluding.includes(c.code)), missing = used.filter((c) => datasets.find((d) => d.id === c.dataset_id)?.status !== 'ready')
  const assign = useMutation({ mutationFn: ([c, dataset_id]: [Criterion, string | null]) => api.put(`/workspaces/${ws.id}/criteria/${c.id}`, { ...criterionBody(c), dataset_id }), onSuccess: () => client.invalidateQueries({ queryKey: ['criteria'] }) })
  const run = useMutation({
    mutationFn: async () => {
      const a = await api.post<AnalysisSummary>('/analysis', { workspace_id: ws.id, name, objective, ahp_configuration_id: config!.id, constraint_codes: excluding, processing: p, accept_inconsistent: accept })
      // Some hosts answer only when the analysis is done. The results page follows its progress.
      await Promise.race([api.post(`/analysis/${a.id}/run`), new Promise((r) => setTimeout(r, 2000))]); return a
    }, onSuccess: async (a) => { await client.invalidateQueries({ queryKey: ['analyses'] }); go(`/app/results/${a.id}`) },
  })
  const cells = ws.area_km2 ? (ws.area_km2 * 1e6) / p.resolution_m ** 2 : 0
  const breaksOk = 1 < p.breaks[0] && p.breaks[0] < p.breaks[1] && p.breaks[1] < p.breaks[2] && p.breaks[2] < 5
  const problems: (string | null)[] = [null, ws.has_study_area ? null : 'Define the study area first.', codes.length ? null : 'Select at least one weighted criterion.', missing.length ? `Assign a valid dataset to: ${missing.map((c) => c.name).join(', ')}.` : null, null, !config ? 'Choose a weighting configuration.' : !config.results.is_consistent && !accept ? 'Revise the inconsistent comparisons, or accept them explicitly.' : null, null, breaksOk && p.resolution_m >= 5 && p.candidate_min_area_ha > 0 ? null : 'Check the processing values.', name.trim() ? null : 'Give the analysis a name.']
  const blocked = problems[step], firstBad = problems.findIndex((x) => x)
  const layers = useMemo<MapLayer[]>(() => (ws.study_area ? [{ id: 'area', name: 'Study area', kind: 'vector', data: ws.study_area, color: '#14532D', visible: true, opacity: 0.8 }] : []), [ws.study_area]), fit = useMemo(() => boundsOf(ws.study_area), [ws.study_area])
  const list = (rows: Criterion[], cell: (c: Criterion) => ReactNode, edit = false) => <ul className="divide-y divide-line rounded-md border border-line">{rows.map((c) => <li key={c.id} className="flex items-start gap-4 px-4 py-3"><div className="min-w-0 flex-1"><p className="flex items-center gap-2 font-medium">{c.name}<TypeBadge type={c.criterion_type} />{edit && c.justification_status === 'illustrative' && <Badge tone="amber">Illustrative</Badge>}</p><div className="mt-1 text-[13px] text-muted">{cell(c)}</div></div>{edit && <Button variant="ghost" size="sm" onClick={() => setEditing(c)}><Pencil />Edit</Button>}</li>)}</ul>
  const numberField = (label: string, k: 'resolution_m' | 'buffer_m' | 'candidate_min_area_ha', hint: string, min: number) => <Field label={label} hint={hint}><Input type="number" min={min} step="any" value={p[k]} onChange={(e) => setP({ ...p, [k]: Number(e.target.value) })} /></Field>
  const toggle = (l: string[], k: string) => (l.includes(k) ? l.filter((x) => x !== k) : [...l, k])

  const body = [
    <Field key="0" label="Workspace" className="max-w-lg"><Select value={ws.id} onChange={(e) => setWorkspaceId(e.target.value)}>{workspaces.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</Select></Field>,
    <div key="1" className="space-y-3"><p>{ws.area_km2 ? <>{num(ws.area_km2)} km². {ws.study_area_source}</> : 'This workspace has no study area.'} <Link className="font-medium underline" to="/app/workspaces">Change the study area</Link></p><MapView className="h-96" layers={layers} fit={fit} tools={false} /></div>,
    <div key="2" className="grid gap-8 md:grid-cols-2"><div><h3 className="mb-3 font-semibold">Weighted criteria</h3><div className="space-y-2.5">{weighted.map((c) => <Check key={c.code} label={c.name} checked={codes.includes(c.code)} onChange={() => setCodes(toggle(codes, c.code))} />)}</div></div><div><h3 className="mb-3 font-semibold">Constraints</h3><div className="space-y-2.5">{constraints.map((c) => <Check key={c.code} label={c.name} hint={c.description} checked={excluding.includes(c.code)} onChange={() => setExcluding(toggle(excluding, c.code))} />)}</div></div></div>,
    <div key="3" className="space-y-3">{assign.isError && <Alert tone="error">{errorText(assign.error)}</Alert>}{list(used, (c) => <DatasetSelect criterion={c} datasets={datasets} disabled={assign.isPending} onChange={(id) => assign.mutate([c, id])} />)}</div>,
    <div key="4">{list(used.filter((c) => c.criterion_type !== 'constraint'), (c) => <>{describeRule(c.standardisation, c.unit)}</>, true)}</div>,
    <div key="5" className="space-y-4">{!matching.length ? <Alert tone="warning">No saved configuration compares exactly these {codes.length} criteria. <Link className="font-semibold underline" to="/app/mcda">Create one in AHP weighting</Link>, or change the selection in step 3.</Alert> : <><Field label="Configuration" className="max-w-lg"><Select value={config?.id} onChange={(e) => { setConfigId(e.target.value); setAccept(false) }}>{matching.map((c) => <option key={c.id} value={c.id}>{c.name} (CR {num(c.results.consistency_ratio, 3)})</option>)}</Select></Field>{config && !config.results.is_consistent && <Alert tone="warning"><p className="mb-2">The consistency ratio is {num(config.results.consistency_ratio, 3)}. Values of 0.10 or more mean the comparisons contradict each other.</p><Check checked={accept} onChange={(e) => setAccept(e.target.checked)} label="Use these weights anyway. The report will show the warning." /></Alert>}
      {config && <div className="max-w-lg"><WeightBars items={config.criteria_codes.map((k, i) => ({ name: criteria.find((c) => c.code === k)?.name ?? k, weight: config.results.weights[i] }))} /></div>}</>}</div>,
    <div key="6" className="space-y-3"><p className="text-muted">Land that meets any of these rules is excluded, whatever its score.</p>{used.some((c) => c.exclusion) ? list(used.filter((c) => c.exclusion), (c) => describeExclusion(c.exclusion, c.unit), true) : <Alert tone="warning">No exclusion rules are active.</Alert>}</div>,
    <div key="7" className="grid max-w-3xl gap-5 sm:grid-cols-2">{numberField('Cell size (m)', 'resolution_m', `About ${Math.round(cells).toLocaleString()} cells in the study area. A cell size finer than the source data adds no detail.`, 5)}{numberField('Surrounding buffer (m)', 'buffer_m', 'Features this far outside the boundary still count towards distances.', 0)}
      <fieldset className="sm:col-span-2"><legend className="mb-1.5 text-[13px] font-medium">Class breaks on the 1 to 5 score</legend><div className="grid grid-cols-3 gap-3">{(['Marginal from', 'Moderate from', 'High from'] as const).map((l, i) => <Field key={l} label={l}><Input type="number" min={1} max={5} step={0.1} value={p.breaks[i]} onChange={(e) => setP({ ...p, breaks: p.breaks.map((b, k) => (k === i ? Number(e.target.value) : b)) as Processing['breaks'] })} /></Field>)}</div></fieldset>
      {numberField('Minimum candidate area (ha)', 'candidate_min_area_ha', 'Smaller connected patches are ignored.', 0.1)}<Field label="Candidate areas include"><Select value={p.candidate_min_class} onChange={(e) => setP({ ...p, candidate_min_class: Number(e.target.value) })}><option value={4}>Highly suitable land only</option><option value={3}>Moderately suitable and better</option><option value={2}>Marginally suitable and better</option></Select></Field></div>,
    <div key="8" className="grid gap-8 lg:grid-cols-2"><div className="space-y-4"><Field label="Analysis name"><Input value={name} onChange={(e) => setName(e.target.value)} maxLength={200} placeholder="Baseline assessment" /></Field><Field label="Objective" hint="Printed at the start of the report."><Textarea value={objective} onChange={(e) => setObjective(e.target.value)} /></Field></div>
      <dl className="grid grid-cols-[140px_1fr] content-start gap-y-2 text-[13px]">{[['Study area', `${num(ws.area_km2 ?? 0)} km²`], ['Weighted criteria', codes.length], ['Exclusion rules', used.filter((c) => c.exclusion).length], ['Weights', config?.name ?? 'None'], ['Consistency ratio', config ? num(config.results.consistency_ratio, 3) : '–'], ['Cell size', `${p.resolution_m} m`], ['Buffer', `${p.buffer_m} m`], ['Class breaks', p.breaks.join(', ')]].map(([k, v]) => <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd>{v}</dd></div>)}</dl>
      {used.some((c) => datasets.find((d) => d.id === c.dataset_id)?.is_synthetic) && <Alert tone="warning" className="lg:col-span-2">Synthetic datasets are included, so the results will be labelled as demonstration data.</Alert>}{run.isError && <Alert tone="error" className="lg:col-span-2">{errorText(run.error)}</Alert>}</div>,
  ]
  return (
    <>
      <PageHeader title="Run analysis" description="The full configuration is stored with the analysis, so the result can be reproduced." actions={<Link className={buttonClass({ variant: 'outline' })} to="/app/results">Past analyses</Link>} />
      <div className="grid gap-6 lg:grid-cols-[220px_1fr]">
        <ol className="flex gap-1 overflow-x-auto lg:block lg:space-y-0.5">{STEPS.map((s, i) => { const locked = firstBad >= 0 && i > firstBad; return <li key={s}><button disabled={locked} aria-current={i === step ? 'step' : undefined} onClick={() => setStep(i)} className={cn('flex w-full items-center gap-3 rounded-md px-3 py-2 text-left whitespace-nowrap disabled:cursor-not-allowed disabled:text-muted/60', i === step ? 'bg-primary font-medium text-white' : !locked && 'hover:bg-tint')}><span className="w-4 text-right tabular-nums">{i + 1}</span>{s}</button></li> })}</ol>
        <Card className="min-w-0"><div className="p-6"><h2 className="mb-5 text-lg font-semibold">{STEPS[step]}</h2>{body[step]}</div>
          <footer className="flex flex-wrap items-center gap-3 border-t border-line px-6 py-4"><Button variant="outline" disabled={!step} onClick={() => setStep(step - 1)}><ArrowLeft />Back</Button><p className="flex-1 text-[13px] text-amber-800" aria-live="polite">{blocked}</p>{step < STEPS.length - 1 ? <Button disabled={!!blocked} onClick={() => setStep(step + 1)}>Continue<ArrowRight /></Button> : <Button disabled={firstBad >= 0} busy={run.isPending} onClick={() => run.mutate()}><Play />Run analysis</Button>}</footer></Card>
      </div>
      {editing && <CriterionEditor criterion={editing} datasets={datasets} base={`/workspaces/${ws.id}/criteria`} onClose={() => setEditing(null)} />}
    </>
  )
}
