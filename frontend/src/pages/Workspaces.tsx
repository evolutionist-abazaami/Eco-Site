import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { Geometry } from 'geojson'
import { Globe, Lock, Plus, Upload, UserPlus } from 'lucide-react'
import { useMemo, useState, type FormEvent } from 'react'
import MapView, { boundsOf, type MapLayer } from '@/components/MapView'
import { Alert, Badge, Button, Card, CardHeader, Check, ConfirmButton, DemoBadge, Dialog, Empty, Field, Input, Loading, PageHeader, Select, Textarea, useTitle } from '@/components/ui'
import { api } from '@/lib/api'
import { useSession, useWorkspace } from '@/lib/session'
import type { AdminArea, Member, Workspace, WorkspaceDetail } from '@/lib/types'
import { cn, count, errorText, num } from '@/lib/utils'
import { DemoButton } from './Dashboard'

export default function Workspaces() {
  useTitle('Workspaces')
  const { user, workspaces, workspaceId, setWorkspaceId } = useSession(), [creating, setCreating] = useState(false)
  return (
    <>
      <PageHeader title="Workspaces" description="Each workspace holds one study area with its data, criteria, weights and results." actions={user!.role !== 'viewer' && <><DemoButton /><Button onClick={() => setCreating(true)}><Plus />New workspace</Button></>} />
      <div className="grid items-start gap-6 xl:grid-cols-[320px_1fr]">
        <Card>{workspaces.length ? <ul className="divide-y divide-line">{workspaces.map((w) => <li key={w.id}><button onClick={() => setWorkspaceId(w.id)} aria-current={w.id === workspaceId} className={cn('w-full px-4 py-3 text-left hover:bg-tint', w.id === workspaceId && 'bg-tint shadow-[inset_3px_0_0_var(--color-secondary)]')}><span className="block font-medium">{w.name}</span><span className="mt-0.5 block text-[13px] text-muted">{w.municipality || 'No study area'}, {count(w.counts.datasets, 'dataset')}, {count(w.counts.analyses, 'analysis', 'analyses')}</span><span className="mt-1.5 flex gap-1.5">{w.is_demo && <DemoBadge />}{w.is_published && <Badge tone="green">Published</Badge>}</span></button></li>)}</ul> : <Empty title="No workspaces yet" />}</Card>
        {workspaceId && <Detail key={workspaceId} />}
      </div>
      <CreateDialog open={creating} onClose={() => setCreating(false)} />
    </>
  )
}

function CreateDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const client = useQueryClient(), { setWorkspaceId } = useSession()
  const m = useMutation({ mutationFn: (body: unknown) => api.post<Workspace>('/workspaces', body), onSuccess: async (w) => { await client.invalidateQueries({ queryKey: ['workspaces'] }); setWorkspaceId(w.id); onClose() } })
  const submit = (e: FormEvent<HTMLFormElement>) => { e.preventDefault(); m.mutate(Object.fromEntries(new FormData(e.currentTarget))) }
  return <Dialog open={open} onClose={onClose} title="New workspace" footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" form="new-workspace" busy={m.isPending}>Create workspace</Button></>}>
    <form id="new-workspace" onSubmit={submit} className="space-y-4">{m.isError && <Alert tone="error">{errorText(m.error)}</Alert>}
      <Field label="Name"><Input name="name" required maxLength={200} placeholder="Landfill assessment, Sunyani" /></Field><Field label="Description"><Textarea name="description" /></Field>
      <Field label="Country" hint="Region and municipality are filled in when you choose the study area."><Input name="country" defaultValue="Ghana" required /></Field></form></Dialog>
}

function Detail() {
  const { data: w, isPending, error } = useWorkspace(), client = useQueryClient(), { user, setWorkspaceId } = useSession()
  const areas = useQuery({ queryKey: ['boundaries'], queryFn: () => api.get<AdminArea[]>('/boundaries'), staleTime: Infinity })
  const [region, setRegion] = useState(''), [area, setArea] = useState('')
  const refresh = () => Promise.all([client.invalidateQueries({ queryKey: ['workspace'] }), client.invalidateQueries({ queryKey: ['workspaces'] })])
  const boundary = useMutation({ mutationFn: (b: { admin_area_id: string } | { geometry: Geometry } | FormData) => (b instanceof FormData ? api.post<WorkspaceDetail>(`/workspaces/${w!.id}/study-area/upload`, b) : api.put<WorkspaceDetail>(`/workspaces/${w!.id}/study-area`, b)), onSuccess: refresh })
  const update = useMutation({ mutationFn: (b: Partial<Workspace>) => api.patch(`/workspaces/${w!.id}`, b), onSuccess: refresh })
  const layers = useMemo<MapLayer[]>(() => (w?.study_area ? [{ id: 'area', name: 'Study area', kind: 'vector', data: w.study_area, color: '#14532D', visible: true, opacity: 0.8 }] : []), [w?.study_area])
  const fit = useMemo(() => boundsOf(w?.study_area), [w?.study_area])
  if (isPending) return <Loading />
  if (error) return <Alert tone="error">{errorText(error)}</Alert>
  const regions = [...new Set(areas.data?.map((a) => a.region))], owner = user!.id === w.owner_id || user!.role === 'admin'
  return (
    <div className="space-y-6">
      <Card><CardHeader title="Study area" description={w.area_km2 ? `${num(w.area_km2)} km². ${w.study_area_source}` : 'Choose a district, draw on the map, or upload a boundary.'} />
        <div className="space-y-4 p-5">
          {w.can_edit && <div className="flex flex-wrap items-end gap-3">
            <Field label="Region" className="min-w-44 flex-1"><Select value={region} onChange={(e) => { setRegion(e.target.value); setArea('') }}><option value="">All regions</option>{regions.map((r) => <option key={r}>{r}</option>)}</Select></Field>
            <Field label="District" className="min-w-52 flex-1"><Select value={area} onChange={(e) => setArea(e.target.value)}><option value="">Choose a district</option>{areas.data?.filter((a) => !region || a.region === region).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</Select></Field>
            <Button disabled={!area} busy={boundary.isPending} onClick={() => boundary.mutate({ admin_area_id: area })}>Use district</Button>
            <label className="inline-flex h-10 cursor-pointer items-center gap-2 rounded-lg border border-ink/20 px-4 font-semibold transition-colors hover:border-ink/40 focus-within:outline-2 focus-within:outline-secondary hover:bg-tint"><Upload className="size-4" />Upload boundary<input type="file" className="sr-only" accept=".geojson,.json,.zip,.gpkg" onChange={(e) => { const f = e.target.files?.[0]; if (f) { const d = new FormData(); d.append('file', f); boundary.mutate(d) } e.target.value = '' }} /></label>
          </div>}
          {boundary.isError && <Alert tone="error">{errorText(boundary.error)}</Alert>}
          {w.has_study_area && w.can_edit && w.counts.datasets > 0 && <p className="text-[13px] text-muted">If you change the boundary, validate the existing datasets again to check their coverage.</p>}
          <MapView className="h-[440px]" layers={layers} fit={fit} title={w.name} demo={w.is_demo} onPolygon={w.can_edit ? (geometry) => boundary.mutate({ geometry }) : undefined} />
        </div></Card>
      {w.can_edit && <Card><CardHeader title="Details" /><form key={w.updated_at} className="space-y-4 p-5" onSubmit={(e) => { e.preventDefault(); update.mutate(Object.fromEntries(new FormData(e.currentTarget)) as Partial<Workspace>) }}>
        <Field label="Name"><Input name="name" defaultValue={w.name} required /></Field><Field label="Description"><Textarea name="description" defaultValue={w.description} /></Field>
        {update.isError && <Alert tone="error">{errorText(update.error)}</Alert>}
        <div className="flex flex-wrap gap-2"><Button type="submit" busy={update.isPending}>Save details</Button>
          <Button variant="outline" onClick={() => update.mutate({ is_published: !w.is_published })}>{w.is_published ? <><Lock />Make private</> : <><Globe />Publish to all users</>}</Button>
          {owner && <ConfirmButton size="md" title="Delete workspace?" message={`This permanently deletes “${w.name}” with its datasets, analyses and reports.`} onConfirm={async () => { await api.delete(`/workspaces/${w.id}`); setWorkspaceId(null); await refresh() }}>Delete workspace</ConfirmButton>}</div>
        <p className="text-[13px] text-muted">{w.is_published ? 'Published: every signed-in user can view this workspace, including its datasets and results.' : 'Private: only you, people you share with and administrators can see this workspace.'}</p></form></Card>}
      {owner && user!.role !== 'viewer' && <Members id={w.id} />}
    </div>
  )
}

function Members({ id }: { id: string }) {
  const client = useQueryClient(), url = `/workspaces/${id}/members`
  const q = useQuery({ queryKey: ['members', id], queryFn: () => api.get<Member[]>(url) })
  const done = () => client.invalidateQueries({ queryKey: ['members', id] })
  const add = useMutation({ mutationFn: (b: unknown) => api.post(url, b), onSuccess: done }), remove = useMutation({ mutationFn: (p: string) => api.delete(`${url}/${p}`), onSuccess: done })
  return <Card><CardHeader title="People with access" description="Share this workspace with other registered users." />
    <form className="flex flex-wrap items-center gap-3 p-5" onSubmit={(e) => { e.preventDefault(); const f = e.currentTarget, d = new FormData(f); add.mutate({ email: d.get('email'), can_edit: d.get('can_edit') === 'on' }, { onSuccess: () => f.reset() }) }}><Input name="email" type="email" required aria-label="Email address" placeholder="Email address" className="max-w-xs" /><Check name="can_edit" label="Can edit" /><Button type="submit" busy={add.isPending}><UserPlus />Share</Button></form>
    {add.isError && <Alert tone="error" className="mx-5 mb-4">{errorText(add.error)}</Alert>}
    <ul className="divide-y divide-line border-t border-line">{q.data?.map((m) => <li key={m.profile_id} className="flex items-center justify-between px-5 py-3"><span><span className="font-medium">{m.full_name}</span> <span className="text-muted">{m.email}</span></span><span className="flex items-center gap-3"><Badge>{m.can_edit ? 'Can edit' : 'Can view'}</Badge><Button variant="ghost" size="sm" onClick={() => remove.mutate(m.profile_id)}>Remove</Button></span></li>)}{q.data?.length === 0 && <li className="px-5 py-4 text-muted">Not shared with anyone.</li>}</ul></Card>
}
