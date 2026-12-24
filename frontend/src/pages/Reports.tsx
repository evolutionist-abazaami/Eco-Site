import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, FileText } from 'lucide-react'
import { useState } from 'react'
import { Alert, Button, Card, CardHeader, ConfirmButton, DemoBadge, Empty, Field, Input, Loading, PageHeader, Select, useTitle } from '@/components/ui'
import { api, download } from '@/lib/api'
import { useSession, useWorkspace } from '@/lib/session'
import type { AnalysisSummary, Report } from '@/lib/types'
import { bytes, date, errorText } from '@/lib/utils'

export default function Reports() {
  useTitle('Reports')
  const { workspaceId } = useSession(), ws = useWorkspace(), client = useQueryClient(), [analysis, setAnalysis] = useState(''), [title, setTitle] = useState('Suitability assessment')
  const reports = useQuery({ queryKey: ['reports', workspaceId], queryFn: () => api.get<Report[]>(`/reports?workspace_id=${workspaceId}`), enabled: !!workspaceId })
  const analyses = useQuery({ queryKey: ['analyses', workspaceId], queryFn: () => api.get<AnalysisSummary[]>(`/analysis?workspace_id=${workspaceId}`), enabled: !!workspaceId })
  const refresh = () => client.invalidateQueries({ queryKey: ['reports'] }), ready = analyses.data?.filter((a) => a.status === 'completed') ?? []
  const m = useMutation({ mutationFn: () => api.post('/reports/generate', { analysis_id: analysis || ready[0].id, title }), onSuccess: refresh })
  const [error, setError] = useState('')
  if (!workspaceId) return <Card><Empty title="Create a workspace first" /></Card>
  if (reports.isPending || analyses.isPending) return <Loading />
  return (
    <><PageHeader title="Reports" description="PDF reports cover data sources, method, weights, results, sensitivity and limitations." />
      {ws.data?.can_edit && <Card className="mb-6"><CardHeader title="Generate a report" description="Run any sensitivity tests first, because the report includes those saved at the time." />{ready.length ? <form className="flex flex-wrap items-end gap-4 p-5" onSubmit={(e) => { e.preventDefault(); m.mutate() }}><Field label="Analysis" className="min-w-56 flex-1"><Select value={analysis || ready[0].id} onChange={(e) => setAnalysis(e.target.value)}>{ready.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</Select></Field><Field label="Report title" className="min-w-56 flex-1"><Input value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={200} /></Field><Button type="submit" busy={m.isPending}><FileText />Generate PDF</Button></form> : <p className="p-5 text-muted">Complete an analysis to generate a report.</p>}{m.isError && <Alert tone="error" className="mx-5 mb-5">{errorText(m.error)}</Alert>}</Card>}
      {(error || reports.isError) && <Alert tone="error" className="mb-4">{error || errorText(reports.error)}</Alert>}
      <Card>{reports.data?.length ? <ul className="divide-y divide-line">{reports.data.map((r) => <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5"><div><p className="flex items-center gap-2 font-medium">{r.title}{r.uses_synthetic && <DemoBadge />}</p><p className="text-[13px] text-muted">{r.analysis_name}, {date(r.created_at)}, {bytes(r.size_bytes)}</p></div><div className="flex gap-2"><Button variant="outline" size="sm" onClick={() => download(`/reports/${r.id}`, 'report.pdf').catch((e) => setError(errorText(e)))}><Download />Download</Button>{ws.data?.can_edit && <ConfirmButton title="Delete report?" message={`“${r.title}” will be deleted. You can generate it again from the analysis.`} onConfirm={async () => { await api.delete(`/reports/${r.id}`); await refresh() }}>Delete</ConfirmButton>}</div></li>)}</ul> : <Empty title="No reports yet" />}</Card></>
  )
}
