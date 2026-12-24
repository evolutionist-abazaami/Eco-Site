import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Save } from 'lucide-react'
import { useMemo, useState, type FormEvent } from 'react'
import { Alert, Badge, Button, Card, CardHeader, Check, ConfirmButton, Empty, Field, Input, Loading, PageHeader, Select, Textarea, useTitle } from '@/components/ui'
import { WeightBars } from '@/components/Weights'
import { identity, MEANING, remap, SAATY, setComparison, fromLabel, toLabel } from '@/lib/ahp'
import { api } from '@/lib/api'
import { useSession, useWorkspace } from '@/lib/session'
import type { AHPConfig, AHPResult, Criterion } from '@/lib/types'
import { date, errorText, num, pct } from '@/lib/utils'
import { useCriteria } from './Criteria'

export function useConfigurations() {
  const { workspaceId } = useSession()
  return useQuery({ queryKey: ['ahp', workspaceId], queryFn: () => api.get<AHPConfig[]>(`/ahp/configurations?workspace_id=${workspaceId}`), enabled: !!workspaceId })
}

export default function Mcda() {
  useTitle('AHP weighting')
  const { workspaceId } = useSession(), criteria = useCriteria(), configs = useConfigurations(), ws = useWorkspace()
  if (!workspaceId) return <Card><Empty title="Create a workspace to weigh criteria" /></Card>
  if (criteria.isPending || configs.isPending || ws.isPending) return <Loading />
  if (!criteria.data || !configs.data || !ws.data) return <Alert tone="error">{errorText(criteria.error ?? configs.error ?? ws.error)}</Alert>
  return <Editor key={workspaceId} criteria={criteria.data.filter((c) => c.criterion_type !== 'constraint' && c.is_active)} configs={configs.data} canEdit={ws.data.can_edit} />
}

function Editor({ criteria, configs, canEdit }: { criteria: Criterion[]; configs: AHPConfig[]; canEdit: boolean }) {
  const client = useQueryClient(), { workspaceId } = useSession(), names = Object.fromEntries(criteria.map((c) => [c.code, c.name]))
  const first = configs.find((c) => c.criteria_codes.every((k) => k in names))
  const [codes, setCodes] = useState<string[]>(first?.criteria_codes ?? criteria.map((c) => c.code)), [matrix, setMatrix] = useState<number[][]>(first?.matrix ?? identity(criteria.length))
  const [method, setMethod] = useState('eigenvector'), [active, setActive] = useState<[number, number]>([0, 1]), [normal, setNormal] = useState(false)
  const result = useQuery({ queryKey: ['ahp-calc', matrix, method], queryFn: () => api.post<AHPResult>('/ahp/calculate', { matrix, method }), enabled: codes.length > 0, placeholderData: keepPreviousData, staleTime: Infinity })
  const save = useMutation({ mutationFn: (b: object) => api.post<AHPConfig>('/ahp/configurations', b), onSuccess: () => Promise.all([client.invalidateQueries({ queryKey: ['ahp'] }), client.invalidateQueries({ queryKey: ['criteria'] }), client.invalidateQueries({ queryKey: ['workspace'] })]) })
  const r = result.data?.n === codes.length ? result.data : undefined
  const toggle = (code: string) => { const next = criteria.map((c) => c.code).filter((k) => (k === code ? !codes.includes(k) : codes.includes(k))); setMatrix(remap(matrix, codes, next)); setCodes(next); setActive([0, 1]) }
  const bars = useMemo(() => (r ? codes.map((c, i) => ({ name: names[c] ?? c, weight: r.weights[i] })) : []), [r, codes]) // eslint-disable-line react-hooks/exhaustive-deps
  const [ai, aj] = active, a = matrix[ai]?.[aj]
  const submit = (e: FormEvent<HTMLFormElement>) => { e.preventDefault(); save.mutate({ ...Object.fromEntries(new FormData(e.currentTarget)), workspace_id: workspaceId, criteria_codes: codes, matrix, method }) }
  return (
    <>
      <PageHeader title="AHP weighting" description="Compare the criteria in pairs on the Saaty scale. The server recalculates weights and consistency after every change." />
      <div className="grid gap-6 xl:grid-cols-[1fr_320px]">
        <div className="min-w-0 space-y-6">
          <Card><CardHeader title="Criteria to compare" description="Constraints are not weighted. They exclude land directly." /><div className="grid gap-x-6 gap-y-2.5 p-5 sm:grid-cols-2 lg:grid-cols-3">{criteria.map((c) => <Check key={c.code} checked={codes.includes(c.code)} onChange={() => toggle(c.code)} label={c.name} />)}</div></Card>
          {codes.length > 0 && <Card><CardHeader title="Pairwise comparison matrix" description="Each value says how much more important the row is than the column. Reciprocals fill in automatically." action={<Button variant="outline" size="sm" onClick={() => setNormal(!normal)}>{normal ? 'Show comparisons' : 'Show normalised matrix'}</Button>} />
            {a !== undefined && ai !== aj && !normal && <p className="border-b border-line bg-tint px-5 py-2.5" aria-live="polite"><strong>{names[codes[a >= 1 ? ai : aj]]}</strong> is {MEANING[Math.round(a >= 1 ? a : 1 / a)]} <strong>{names[codes[a >= 1 ? aj : ai]]}</strong>.</p>}
            <div className="overflow-x-auto p-3"><table className="text-[13px]"><thead><tr><th /><>{codes.map((c, j) => <th key={c} scope="col" title={names[c]} className="px-1 pb-2 text-center font-medium text-muted">{j + 1}</th>)}</></tr></thead><tbody>{codes.map((row, i) => <tr key={row}><th scope="row" className="max-w-44 min-w-36 truncate py-0.5 pr-3 text-left font-medium"><span className="mr-2 text-muted">{i + 1}</span>{names[row]}</th>{codes.map((col, j) => <td key={col} className="p-0.5">{normal ? <span className="block w-13 py-1.5 text-center">{r ? num(r.normalised_matrix[i][j], 3) : ''}</span> : i === j ? <span className="block w-13 rounded bg-tint py-1.5 text-center text-muted">1</span> : i > j ? <span className="block w-13 py-1.5 text-center text-muted">{toLabel(matrix[i][j])}</span>
              : <select aria-label={`${names[row]} compared with ${names[col]}`} className="bare h-8 w-13 rounded-md border border-ink/20 bg-surface font-semibold transition-colors hover:border-ink/50 hover:bg-tint" value={toLabel(matrix[i][j])} onFocus={() => setActive([i, j])} onChange={(e) => { setMatrix(setComparison(matrix, i, j, fromLabel(e.target.value))); setActive([i, j]) }}>{SAATY.map((s) => <option key={s.label}>{s.label}</option>)}</select>}</td>)}</tr>)}</tbody></table></div></Card>}
          {canEdit && codes.length > 0 && <Card><CardHeader title="Save this configuration" description="Saved configurations can be reused in any analysis in this workspace." /><form onSubmit={submit} className="grid gap-4 p-5 sm:grid-cols-2"><Field label="Name"><Input name="name" required /></Field><Field label="Source of judgments" hint="Who made these comparisons, and when?"><Input name="expert_source" required minLength={3} placeholder="Panel of 5 planners, June 2026" /></Field><Field label="Notes" className="sm:col-span-2"><Textarea name="notes" className="min-h-16" /></Field>
            {save.isError && <Alert tone="error" className="sm:col-span-2">{errorText(save.error)}</Alert>}{save.isSuccess && <Alert tone="success" className="sm:col-span-2">Configuration saved. Its weights now appear on the criteria page.</Alert>}<div><Button type="submit" busy={save.isPending}><Save />Save configuration</Button></div></form></Card>}
        </div>
        <div className="space-y-6">
          <Card><CardHeader title="Consistency" action={<Select aria-label="Weighting method" className="w-auto" value={method} onChange={(e) => setMethod(e.target.value)}><option value="eigenvector">Principal eigenvector</option><option value="geometric_mean">Geometric mean</option></Select>} /><div className="p-5">
            {result.isError ? <Alert tone="error">{errorText(result.error)}</Alert> : !r ? <p className="text-muted">Select at least one criterion.</p> : <><p className="flex items-baseline gap-3"><span className="text-4xl font-semibold">{num(r.consistency_ratio, 3)}</span><span className="text-muted">consistency ratio</span></p>
              <Alert className="mt-3" tone={r.is_consistent ? 'success' : 'warning'}>{r.n < 3 ? 'With fewer than three criteria, comparisons are always consistent.' : r.is_consistent ? 'Below 0.10, so the judgments are acceptably consistent.' : 'At or above 0.10. Revise the comparisons that contradict each other before using these weights.'}</Alert>
              <dl className="mt-4 grid grid-cols-2 gap-y-1.5 text-[13px]">{[['Criteria (n)', r.n], ['λmax', num(r.lambda_max, 4)], ['Consistency index', num(r.consistency_index, 4)], ['Random index', num(r.random_index, 2)]].map(([k, v]) => <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd className="text-right">{v}</dd></div>)}</dl><p className="mt-3 text-xs text-muted">Random index values: Saaty (1980).</p></>}</div></Card>
          <Card><CardHeader title="Weights" description="Always sum to 100%" /><div className="p-5"><WeightBars items={bars} /></div></Card>
          <Card><CardHeader title="Saved configurations" />{configs.length ? <ul className="divide-y divide-line">{configs.map((c) => { const usable = c.criteria_codes.every((k) => k in names); return <li key={c.id} className="px-5 py-3"><div className="flex items-start justify-between gap-2"><span className="font-medium">{c.name}</span><Badge tone={c.results.is_consistent ? 'green' : 'amber'}>CR {num(c.results.consistency_ratio, 3)}</Badge></div><p className="text-xs text-muted">{c.criteria_codes.length} criteria, {date(c.created_at)}. {c.expert_source}</p><p className="text-xs text-muted">Largest weight: {names[c.criteria_codes[c.results.weights.indexOf(Math.max(...c.results.weights))]] ?? 'unavailable'}, {pct(100 * Math.max(...c.results.weights))}</p><div className="mt-2 flex gap-2"><Button variant="outline" size="sm" disabled={!usable} onClick={() => { setCodes(c.criteria_codes); setMatrix(c.matrix); setMethod(c.method); setActive([0, 1]) }}>Load</Button>{canEdit && <ConfirmButton title="Delete configuration?" message="Analyses that already used it keep their own copy." onConfirm={async () => { await api.delete(`/ahp/configurations/${c.id}`); await client.invalidateQueries({ queryKey: ['ahp'] }) }}>Delete</ConfirmButton>}</div></li> })}</ul> : <Empty title="None saved yet" />}</Card>
        </div></div>
    </>
  )
}
