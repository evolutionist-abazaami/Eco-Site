import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Pencil, Plus } from 'lucide-react'
import { useState } from 'react'
import { Navigate } from 'react-router-dom'
import { CriterionEditor } from '@/components/CriterionEditor'
import { Alert, Button, Card, CardHeader, Field, Input, Loading, PageHeader, Select, useTitle } from '@/components/ui'
import { api } from '@/lib/api'
import { useSession } from '@/lib/session'
import type { Criterion, User } from '@/lib/types'
import { date, errorText } from '@/lib/utils'
import { TypeBadge } from './Criteria'

interface Audit { id: number; action: string; entity_type: string; entity_id: string | null; actor: string | null; created_at: string }

export default function Admin() {
  useTitle('Administration')
  const { user } = useSession(), client = useQueryClient(), on = user!.role === 'admin', [editing, setEditing] = useState<Criterion | null | undefined>(undefined)
  const overview = useQuery({ queryKey: ['overview'], queryFn: () => api.get<Record<string, number>>('/admin/overview'), enabled: on }), users = useQuery({ queryKey: ['users'], queryFn: () => api.get<User[]>('/admin/users'), enabled: on })
  const criteria = useQuery({ queryKey: ['criteria', 'global'], queryFn: () => api.get<Criterion[]>('/criteria'), enabled: on }), audit = useQuery({ queryKey: ['audit'], queryFn: () => api.get<Audit[]>('/admin/audit'), enabled: on }), settings = useQuery({ queryKey: ['settings'], queryFn: () => api.get<{ notice: string }>('/settings') })
  const change = useMutation({ mutationFn: ({ id, ...b }: { id: string; role?: string; is_active?: boolean }) => api.patch(`/admin/users/${id}`, b), onSuccess: () => client.invalidateQueries({ queryKey: ['users'] }) }), notice = useMutation({ mutationFn: (b: object) => api.put('/admin/settings', b), onSuccess: () => client.invalidateQueries({ queryKey: ['settings'] }) })
  if (!on) return <Navigate to="/app/dashboard" replace />
  if (users.isPending || criteria.isPending || settings.isPending) return <Loading />
  const error = users.error ?? criteria.error ?? change.error
  return (
    <><PageHeader title="Administration" description={overview.data && Object.entries(overview.data).map(([k, v]) => `${v} ${k}`).join(', ')} />{error && <Alert tone="error" className="mb-5">{errorText(error)}</Alert>}<div className="space-y-6">
      <Card className="overflow-x-auto"><CardHeader title="Users" /><table className="w-full min-w-[640px]"><tbody className="divide-y divide-line">{users.data?.map((u) => <tr key={u.id} className={u.is_active ? '' : 'opacity-60'}><td className="px-5 py-3"><p className="font-medium">{u.full_name}</p><p className="text-[13px] text-muted">{u.email}</p></td><td className="px-5 text-[13px] text-muted">Joined {date(u.created_at)}</td><td className="w-44 px-5"><Select aria-label={`Role of ${u.full_name}`} value={u.role} disabled={u.id === user!.id} onChange={(e) => change.mutate({ id: u.id, role: e.target.value })}><option value="admin">Administrator</option><option value="analyst">Analyst</option><option value="viewer">Viewer</option></Select></td><td className="px-5 text-right"><Button variant="outline" size="sm" disabled={u.id === user!.id} onClick={() => change.mutate({ id: u.id, is_active: !u.is_active })}>{u.is_active ? 'Disable' : 'Enable'}</Button></td></tr>)}</tbody></table></Card>
      <Card><CardHeader title="Default criteria" description="Copied into each new workspace. Existing workspaces are not changed." action={<Button size="sm" onClick={() => setEditing(null)}><Plus />Add</Button>} /><ul className="divide-y divide-line">{criteria.data?.map((c) => <li key={c.id} className="flex items-center gap-3 px-5 py-2.5"><span className="flex-1">{c.name}{!c.is_active && <span className="text-muted"> (inactive)</span>}</span><TypeBadge type={c.criterion_type} /><Button variant="ghost" size="icon" aria-label={`Edit ${c.name}`} onClick={() => setEditing(c)}><Pencil /></Button></li>)}</ul></Card>
      <Card><CardHeader title="Application notice" description="Shown at the top of every page. Leave it empty to hide it." /><form className="flex items-end gap-3 p-5" onSubmit={(e) => { e.preventDefault(); notice.mutate({ notice: new FormData(e.currentTarget).get('notice') }) }}><Field label="Notice" className="flex-1"><Input name="notice" maxLength={300} defaultValue={settings.data?.notice} /></Field><Button type="submit" busy={notice.isPending}>Save</Button></form></Card>
      <Card className="overflow-x-auto"><CardHeader title="Recent activity" /><table className="w-full min-w-[560px] text-[13px]"><tbody className="divide-y divide-line">{audit.data?.slice(0, 50).map((a) => <tr key={a.id}><td className="px-5 py-2 whitespace-nowrap text-muted">{new Date(a.created_at).toLocaleString('en-GB')}</td><td className="px-5">{a.action.replace('.', ' ').replaceAll('_', ' ')}</td><td className="px-5 text-muted">{a.actor ?? 'System'}</td></tr>)}</tbody></table></Card></div>
      {editing !== undefined && <CriterionEditor criterion={editing} base="/criteria" onClose={() => setEditing(undefined)} />}</>
  )
}
