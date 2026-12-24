import { useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Pencil, Plus } from 'lucide-react'
import { useState } from 'react'
import { BASIS, CriterionEditor } from '@/components/CriterionEditor'
import { Alert, Badge, Button, Card, CardHeader, ConfirmButton, Empty, Loading, PageHeader, useTitle } from '@/components/ui'
import { api } from '@/lib/api'
import { useSession, useWorkspace } from '@/lib/session'
import type { Criterion, Dataset } from '@/lib/types'
import { CRITERION_GROUPS, describeExclusion, errorText, pct } from '@/lib/utils'

export function useCriteria() {
  const { workspaceId } = useSession()
  return useQuery({ queryKey: ['criteria', workspaceId], queryFn: () => api.get<Criterion[]>(`/workspaces/${workspaceId}/criteria`), enabled: !!workspaceId })
}
export function useDatasets() {
  const { workspaceId } = useSession()
  return useQuery({ queryKey: ['datasets', workspaceId], queryFn: () => api.get<Dataset[]>(`/datasets?workspace_id=${workspaceId}`), enabled: !!workspaceId })
}
export const TypeBadge = ({ type }: { type: Criterion['criterion_type'] }) => <Badge tone={type === 'benefit' ? 'green' : type === 'cost' ? 'blue' : 'red'} className="capitalize">{type}</Badge>

export default function Criteria() {
  useTitle('Criteria')
  const { workspaceId } = useSession(), ws = useWorkspace(), q = useCriteria(), data = useDatasets(), client = useQueryClient()
  const [editing, setEditing] = useState<Criterion | null | undefined>(undefined)
  if (!workspaceId) return <Card><Empty title="Create a workspace to configure criteria" /></Card>
  if (q.isPending || data.isPending || ws.isPending) return <Loading />
  if (!q.data || !data.data || !ws.data) return <Alert tone="error">{errorText(q.error ?? data.error ?? ws.error)}</Alert>
  const base = `/workspaces/${workspaceId}/criteria`, weak = q.data.filter((c) => c.is_active && c.justification_status === 'illustrative').length, edit = ws.data.can_edit
  return (
    <>
      <PageHeader title="Suitability criteria" description="Each criterion turns one dataset into a score, an exclusion, or both. Changes affect new analyses only." actions={edit && <Button onClick={() => setEditing(null)}><Plus />Add criterion</Button>} />
      {weak > 0 && <Alert tone="warning" className="mb-6">{weak} active criteria use illustrative thresholds. They are not regulatory values. Replace them and record a regulation, publication or expert source before relying on a result.</Alert>}
      <div className="space-y-6">{(Object.keys(CRITERION_GROUPS) as (keyof typeof CRITERION_GROUPS)[]).map((g) => <Card key={g} className="overflow-x-auto"><CardHeader title={CRITERION_GROUPS[g]} /><table className="w-full min-w-[900px] table-fixed"><thead><tr className="border-b border-line text-left text-[13px] text-muted">{[['Criterion', '27%'], ['Type', '10%'], ['Dataset', '21%'], ['Excludes land', '16%'], ['Basis', '13%'], ['Weight', '7%'], ['', '6%']].map(([h, w]) => <th key={h} style={{ width: w }} className="px-4 py-2.5 font-medium">{h}</th>)}</tr></thead>
        <tbody className="divide-y divide-line">{q.data.filter((c) => c.category === g).map((c) => { const d = data.data.find((x) => x.id === c.dataset_id); return <tr key={c.id} className={c.is_active ? '' : 'opacity-55'}><td className="px-4 py-3"><p className="font-medium">{c.name}{!c.is_active && ' (inactive)'}</p><p className="text-xs text-muted">{c.description}</p></td><td className="px-4 py-3"><TypeBadge type={c.criterion_type} /></td><td className="px-4 py-3 break-words">{d ? d.name : <span className="flex items-center gap-1.5 text-amber-800"><AlertTriangle className="size-3.5" />Not assigned</span>}</td><td className="px-4 py-3">{describeExclusion(c.exclusion, c.unit)}</td><td className="px-4 py-3">{c.justification_status === 'illustrative' ? <Badge tone="amber">Illustrative</Badge> : <span title={c.justification}>{BASIS[c.justification_status]}</span>}</td><td className="px-4 py-3">{c.weight == null ? '–' : pct(c.weight * 100)}</td>
          <td className="px-2 py-3">{edit && <Button variant="ghost" size="icon" aria-label={`Edit ${c.name}`} onClick={() => setEditing(c)}><Pencil /></Button>}</td></tr> })}</tbody></table></Card>)}</div>
      {editing !== undefined && <CriterionEditor criterion={editing} datasets={data.data} base={base} onClose={() => setEditing(undefined)} />}
      {edit && q.data.some((c) => c.sort_order >= 100) && <Card className="mt-6"><CardHeader title="Criteria you added" /><ul className="divide-y divide-line">{q.data.filter((c) => c.sort_order >= 100).map((c) => <li key={c.id} className="flex items-center justify-between px-5 py-3">{c.name}<ConfirmButton title="Delete criterion?" message={`“${c.name}” will be removed from this workspace.`} onConfirm={async () => { await api.delete(`${base}/${c.id}`); await client.invalidateQueries({ queryKey: ['criteria'] }) }}>Delete</ConfirmButton></li>)}</ul></Card>}
    </>
  )
}
