import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Alert, buttonClass, Card, DemoBadge, Empty, Loading, PageHeader, StatusBadge, useTitle } from '@/components/ui'
import { api } from '@/lib/api'
import { useSession } from '@/lib/session'
import type { AnalysisSummary, Statistics } from '@/lib/types'
import { date, errorText, num } from '@/lib/utils'

/** One bar showing the share of each class, with every value in its tooltip. */
export function ClassStrip({ s }: { s: Statistics }) {
  return <div className="flex h-3 gap-0.5 overflow-hidden rounded-sm" role="img" aria-label={s.classes.map((c) => `${c.label} ${num(c.percent)}%`).join(', ')}>{s.classes.filter((c) => c.cells).map((c) => <span key={c.key} title={`${c.label}: ${num(c.percent)}%`} style={{ width: `${c.percent}%`, background: c.color }} />)}</div>
}

export default function ResultsPage() {
  useTitle('Results')
  const { workspaceId } = useSession()
  const q = useQuery({ queryKey: ['analyses', workspaceId], queryFn: () => api.get<AnalysisSummary[]>(`/analysis?workspace_id=${workspaceId}`), enabled: !!workspaceId, refetchInterval: (x) => (x.state.data?.some((a) => ['pending', 'preparing', 'processing'].includes(a.status)) ? 1500 : false) })
  if (workspaceId && q.isPending) return <Loading />
  if (q.isError) return <Alert tone="error">{errorText(q.error)}</Alert>
  return (
    <><PageHeader title="Results" description="Every analysis keeps the configuration it was run with." actions={<Link className={buttonClass()} to="/app/analysis">New analysis</Link>} />
      <Card className="overflow-x-auto">{q.data?.length ? <table className="w-full min-w-[720px]"><thead><tr className="border-b border-line text-left text-[13px] text-muted"><th className="px-5 py-2.5 font-medium">Analysis</th><th className="w-[34%] px-5 py-2.5 font-medium">Class distribution</th><th className="px-5 py-2.5 text-right font-medium">Highly suitable</th><th className="px-5 py-2.5 font-medium">Status</th></tr></thead><tbody className="divide-y divide-line">{q.data.map((a) => <tr key={a.id} className="hover:bg-tint"><td className="px-5 py-3"><Link className="font-medium underline-offset-2 hover:underline" to={`/app/results/${a.id}`}>{a.name}</Link><span className="mt-0.5 flex items-center gap-2 text-xs text-muted">{date(a.created_at)}{a.uses_synthetic && <DemoBadge />}</span></td><td className="px-5 py-3">{a.statistics && <ClassStrip s={a.statistics} />}</td><td className="px-5 py-3 text-right">{a.statistics ? `${num(a.statistics.classes[0].km2)} km²` : '–'}</td><td className="px-5 py-3"><StatusBadge status={a.status} /></td></tr>)}</tbody></table> : <Empty title="No analyses yet" action={<Link className={buttonClass()} to="/app/analysis">Run an analysis</Link>} />}</Card></>
  )
}
