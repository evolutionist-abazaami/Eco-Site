import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Check, FlaskConical, Plus } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { Alert, Button, buttonClass, Card, CardHeader, DemoBadge, Empty, Loading, PageHeader, StatusBadge, useTitle } from '@/components/ui'
import { api } from '@/lib/api'
import { useSession, useWorkspace } from '@/lib/session'
import type { AnalysisSummary, Criterion, Workspace } from '@/lib/types'
import { cn, date, errorText, num } from '@/lib/utils'

export function DemoButton({ variant = 'outline' }: { variant?: 'outline' | 'primary' }) {
  const client = useQueryClient(), { setWorkspaceId } = useSession(), go = useNavigate()
  const m = useMutation({ mutationFn: () => api.post<Workspace>('/workspaces/demo'), onSuccess: async (w) => { await client.invalidateQueries(); setWorkspaceId(w.id); go('/app/dashboard') } })
  return <div><Button variant={variant} busy={m.isPending} onClick={() => m.mutate()}><FlaskConical />{m.isPending ? 'Preparing demonstration data' : 'Create demonstration'}</Button>{m.isError && <p role="alert" className="mt-1 text-xs text-danger">{errorText(m.error)}</p>}</div>
}

export default function Dashboard() {
  useTitle('Dashboard')
  const { user, workspaceId } = useSession(), ws = useWorkspace()
  const criteria = useQuery({ queryKey: ['criteria', workspaceId], queryFn: () => api.get<Criterion[]>(`/workspaces/${workspaceId}/criteria`), enabled: !!workspaceId })
  const analyses = useQuery({ queryKey: ['analyses', workspaceId], queryFn: () => api.get<AnalysisSummary[]>(`/analysis?workspace_id=${workspaceId}`), enabled: !!workspaceId, refetchInterval: (q) => (q.state.data?.some((a) => ['pending', 'preparing', 'processing'].includes(a.status)) ? 1500 : false) })
  if (!workspaceId) return <><PageHeader title={`Welcome, ${user!.full_name}`} /><Card><Empty title="Create your first workspace" action={user!.role === 'viewer' ? undefined : <><Link className={buttonClass()} to="/app/workspaces"><Plus />New workspace</Link><DemoButton /></>}>{user!.role === 'viewer' ? 'Workspaces that are published or shared with you will appear here.' : 'A workspace holds one study area with its datasets, criteria, weights and analyses. The demonstration uses synthetic data.'}</Empty></Card></>
  if (ws.isPending || criteria.isPending || analyses.isPending) return <Loading />
  if (ws.isError || !criteria.data || !analyses.data) return <Alert tone="error">{errorText(ws.error ?? criteria.error ?? analyses.error)}</Alert>
  const w = ws.data, active = criteria.data.filter((c) => c.is_active), linked = active.filter((c) => c.dataset_id).length
  const done = analyses.data.filter((a) => a.status === 'completed'), latest = done[0]
  const steps = [
    { label: 'Define the study area', detail: w.area_km2 ? `${num(w.area_km2, 0)} km², ${w.study_area_source}` : 'Choose a district, draw or upload a boundary', ok: w.has_study_area, to: '/app/workspaces' },
    { label: 'Add spatial datasets', detail: `${w.counts.datasets} uploaded`, ok: w.counts.datasets > 0, to: '/app/datasets' },
    { label: 'Configure criteria', detail: `${linked} of ${active.length} active criteria have a dataset`, ok: active.length > 0 && linked === active.length, to: '/app/criteria' },
    { label: 'Weigh the criteria', detail: `${w.counts.ahp_configurations} saved weighting configurations`, ok: w.counts.ahp_configurations > 0, to: '/app/mcda' },
    { label: 'Run an analysis', detail: `${done.length} completed`, ok: done.length > 0, to: '/app/analysis' },
  ]
  const next = steps.findIndex((s) => !s.ok), high = latest?.statistics?.classes[0]
  return (
    <>
      <PageHeader title={w.name} description={[w.municipality, w.region, w.country].filter(Boolean).join(', ')} actions={<Link to={latest ? `/app/results/${latest.id}` : '/app/analysis'} className={buttonClass()}>{latest ? 'Open latest results' : 'Run an analysis'}<ArrowRight /></Link>} />
      {w.is_demo && <Alert tone="warning" className="mb-6">Every dataset in this workspace is synthetic. Use it to learn the workflow. Do not cite its results.</Alert>}
      <div className="grid gap-6 xl:grid-cols-[1.15fr_1fr]">
        <Card><CardHeader title="Assessment progress" /><ol className="divide-y divide-line">{steps.map((s, i) => <li key={s.label}><Link to={s.to} className="flex items-center gap-4 px-5 py-3.5 hover:bg-tint"><span className={cn('grid size-7 shrink-0 place-items-center rounded-full border text-xs font-semibold', s.ok ? 'border-secondary bg-secondary text-white' : i === next ? 'border-primary text-primary' : 'border-line text-muted')}>{s.ok ? <Check className="size-4" aria-label="Done" /> : i + 1}</span><span className="min-w-0 flex-1"><span className="block font-medium">{s.label}</span><span className="block truncate text-[13px] text-muted">{s.detail}</span></span>{i === next && <span className="text-[13px] font-medium text-primary">Next</span>}</Link></li>)}</ol></Card>
        <Card><CardHeader title="Recent analyses" action={latest?.uses_synthetic && <DemoBadge />} />
          {high && <div className="border-b border-line px-5 py-4"><p className="text-[13px] text-muted">Highly suitable land in “{latest.name}”</p><p className="mt-1 text-3xl font-semibold">{num(high.km2, 1)} km² <span className="text-base font-normal text-muted">{num(high.percent)}% of the study area</span></p></div>}
          {analyses.data.length ? <ul className="divide-y divide-line">{analyses.data.slice(0, 6).map((a) => <li key={a.id}><Link to={`/app/results/${a.id}`} className="flex items-center justify-between gap-3 px-5 py-3 hover:bg-tint"><span className="min-w-0"><span className="block truncate font-medium">{a.name}</span><span className="text-[13px] text-muted">{date(a.created_at)}</span></span><StatusBadge status={a.status} /></Link></li>)}</ul> : <Empty title="No analyses yet">Complete the steps on the left, then run the weighted overlay.</Empty>}</Card>
      </div>
    </>
  )
}
