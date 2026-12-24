import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, UploadCloud } from 'lucide-react'
import { useMemo, useState, type FormEvent } from 'react'
import MapView, { boundsOf, type MapLayer } from '@/components/MapView'
import { Alert, Badge, Button, Card, Check, ConfirmButton, Dialog, Empty, Field, Input, Loading, PageHeader, Select, StatusBadge, useTitle } from '@/components/ui'
import { api, download } from '@/lib/api'
import { useSession, useWorkspace } from '@/lib/session'
import type { Dataset, Preview } from '@/lib/types'
import { bytes, CATEGORIES, categoryLabel, cn, compact, date, errorText } from '@/lib/utils'

const ACCEPT = '.geojson,.json,.zip,.gpkg,.tif,.tiff,.csv'

export default function Datasets() {
  useTitle('Datasets')
  const { workspaceId } = useSession(), ws = useWorkspace(), [file, setFile] = useState<File | null>(null), [over, setOver] = useState(false), [openId, setOpenId] = useState<string | null>(null)
  const q = useQuery({ queryKey: ['datasets', workspaceId], queryFn: () => api.get<Dataset[]>(`/datasets?workspace_id=${workspaceId}`), enabled: !!workspaceId, refetchInterval: (x) => (x.state.data?.some((d) => d.status === 'uploaded' || d.status === 'processing') ? 1200 : false) })
  if (!workspaceId) return <Card><Empty title="Create a workspace before adding datasets" /></Card>
  if (ws.isPending || q.isPending) return <Loading />
  if (!ws.data || !q.data) return <Alert tone="error">{errorText(ws.error ?? q.error)}</Alert>
  const open = q.data.find((d) => d.id === openId)
  return (
    <>
      <PageHeader title="Datasets" description="Files are checked for coordinate system, geometry, coverage and attributes. Only datasets that pass can be used in an analysis." />
      {ws.data.can_edit && <label onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); setFile(e.dataTransfer.files[0] ?? null) }} className={cn('mb-6 flex cursor-pointer items-center justify-center gap-4 rounded-lg border-2 border-dashed border-line bg-surface px-6 py-8 focus-within:border-secondary hover:border-secondary', over && 'border-secondary bg-tint')}>
        <UploadCloud className="size-7 text-secondary" /><span><span className="block font-medium">Drop a file here, or browse</span><span className="text-[13px] text-muted">GeoJSON, zipped shapefile, GeoPackage, GeoTIFF or CSV with coordinates, up to 200 MB</span></span><input type="file" className="sr-only" accept={ACCEPT} onChange={(e) => { setFile(e.target.files?.[0] ?? null); e.target.value = '' }} /></label>}
      <Card className="overflow-x-auto">{q.data.length ? <table className="w-full min-w-[860px]"><thead><tr className="border-b border-line text-left text-[13px] text-muted">{['Name', 'Category', 'Type', 'CRS', 'Size', 'Acquired', 'Status'].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}</tr></thead>
        <tbody className="divide-y divide-line">{q.data.map((d) => <tr key={d.id} className="hover:bg-tint"><td className="px-4 py-3"><button className="text-left font-medium underline-offset-2 hover:underline" onClick={() => setOpenId(d.id)}>{d.name}</button>{d.issues.length > 0 && <span className={cn('block text-xs', d.status === 'invalid' ? 'text-danger' : 'text-amber-800')}>{d.issues[0].message}</span>}</td><td className="px-4 py-3">{categoryLabel(d.category)}</td><td className="px-4 py-3">{d.file_format}<span className="block text-xs text-muted">{d.geometry_type}{d.feature_count != null && `, ${d.feature_count.toLocaleString()} features`}</span></td><td className="px-4 py-3">{d.crs ?? 'Unknown'}</td><td className="px-4 py-3 whitespace-nowrap">{bytes(d.size_bytes)}</td><td className="px-4 py-3 whitespace-nowrap">{date(d.acquisition_date)}</td><td className="px-4 py-3"><StatusBadge status={d.status} /></td></tr>)}</tbody></table>
        : <Empty title="No datasets yet">Add the layers your criteria need, such as roads, rivers, settlements and an elevation model.</Empty>}</Card>
      {file && <UploadDialog file={file} onClose={() => setFile(null)} onDone={(d) => { setFile(null); setOpenId(d.id) }} />}
      {open && <DatasetDialog key={open.id} d={open} canEdit={ws.data.can_edit} onClose={() => setOpenId(null)} />}
    </>
  )
}

const CategoryOptions = () => <>{Object.entries(CATEGORIES).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</>

function UploadDialog({ file, onClose, onDone }: { file: File; onClose: () => void; onDone: (d: Dataset) => void }) {
  const { workspaceId } = useSession(), client = useQueryClient()
  const m = useMutation({ mutationFn: (f: FormData) => api.post<Dataset>('/datasets/upload', f), onSuccess: async (d) => { await client.invalidateQueries({ queryKey: ['datasets'] }); client.invalidateQueries({ queryKey: ['workspace'] }); onDone(d) } })
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault(); const f = new FormData(e.currentTarget)
    for (const k of ['acquisition_date', 'required_attribute']) if (!f.get(k)) f.delete(k)
    f.set('is_synthetic', String(f.get('is_synthetic') === 'on')); f.append('workspace_id', workspaceId!); f.append('file', file); m.mutate(f)
  }
  return <Dialog open onClose={onClose} title="Add dataset" description={`${file.name}, ${bytes(file.size)}`} footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" form="upload" busy={m.isPending}>Upload and validate</Button></>}>
    <form id="upload" onSubmit={submit} className="space-y-4">{m.isError && <Alert tone="error">{errorText(m.error)}</Alert>}
      <Field label="Name"><Input name="name" required defaultValue={file.name.replace(/\.[^.]+$/, '')} /></Field><Field label="Category"><Select name="category" required defaultValue=""><option value="" disabled>Choose a category</option><CategoryOptions /></Select></Field>
      <Field label="Data source" hint="Recorded in reports, for example the institution and product name."><Input name="data_source" required /></Field>
      <div className="grid gap-4 sm:grid-cols-2"><Field label="Licence"><Input name="licence" /></Field><Field label="Acquisition date"><Input name="acquisition_date" type="date" max={new Date().toISOString().slice(0, 10)} /></Field></div>
      <Field label="Required attribute" hint="For vector layers scored by a column, such as soil texture. Validation fails if the column is missing."><Input name="required_attribute" /></Field>
      <Check name="is_synthetic" label="This is synthetic or test data" hint="Results that use it will be labelled as demonstration data." /></form></Dialog>
}

function DatasetDialog({ d, canEdit, onClose }: { d: Dataset; canEdit: boolean; onClose: () => void }) {
  const client = useQueryClient(), [crs, setCrs] = useState('')
  const preview = useQuery({ queryKey: ['preview', d.id], queryFn: () => api.get<Preview>(`/datasets/${d.id}/preview`), enabled: d.status === 'ready', staleTime: Infinity })
  const refresh = () => Promise.all([client.invalidateQueries({ queryKey: ['datasets'] }), client.invalidateQueries({ queryKey: ['preview', d.id] })])
  const validate = useMutation({ mutationFn: (b: object) => api.post(`/datasets/${d.id}/validate`, b), onSuccess: refresh }), save = useMutation({ mutationFn: (b: object) => api.patch(`/datasets/${d.id}`, b), onSuccess: refresh })
  const has = (c: string) => d.issues.some((i) => i.code === c), p = preview.data
  const layers = useMemo<MapLayer[]>(() => (!p ? [] : p.type === 'vector' ? [{ id: 'd', name: d.name, kind: 'vector', data: p.geojson, color: CATEGORIES[d.category].color, visible: true, opacity: 1 }] : [{ id: 'd', name: d.name, kind: 'raster', image: p.image, coordinates: p.coordinates, visible: true, opacity: 0.85 }]), [p, d.name, d.category])
  const fit = useMemo(() => boundsOf(d.extent), [d.extent])
  const facts: [string, string | null | undefined][] = [['Original file', d.original_filename], ['Format', `${d.file_format}, ${bytes(d.size_bytes)}`], ['Coordinate system', d.crs], ['Geometry', d.geometry_type], ['Features', d.feature_count?.toLocaleString()], ['Raster size', d.meta.width ? `${d.meta.width} × ${d.meta.height} cells` : null], ['Resolution', d.meta.approx_resolution_m ? `about ${compact(d.meta.approx_resolution_m)} m` : null], ['Values', d.meta.stats ? `${compact(d.meta.stats.min)} to ${compact(d.meta.stats.max)}, mean ${compact(d.meta.stats.mean)}` : null], ['Attributes', d.meta.attributes?.map((a) => a.name).join(', ')], ['Extent (W, S, E, N)', fit?.map((v) => v.toFixed(4)).join(', ')], ['SHA-256', d.sha256]]
  return (
    <Dialog open wide onClose={onClose} title={d.name} description={categoryLabel(d.category)}><div className="space-y-5">
      <div className="flex gap-2"><StatusBadge status={d.status} />{d.is_synthetic && <Badge tone="amber">Synthetic</Badge>}</div>
      {d.issues.map((i) => <Alert key={i.code + i.message} tone={i.severity}>{i.message}</Alert>)}{validate.isError && <Alert tone="error">{errorText(validate.error)}</Alert>}
      {canEdit && has('missing_crs') && <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); validate.mutate({ assigned_crs: crs }) }}><Field label="Coordinate system of the source file" hint="EPSG code. 4326 is longitude and latitude; 32630 is UTM zone 30N; 2136 is Accra / Ghana National Grid." className="flex-1"><Input value={crs} onChange={(e) => setCrs(e.target.value)} required placeholder="32630" /></Field><Button type="submit" className="mb-5" busy={validate.isPending}>Assign</Button></form>}
      {canEdit && has('invalid_geometry') && <Button busy={validate.isPending} onClick={() => validate.mutate({ repair: true })}>Repair geometry</Button>}
      {d.status === 'ready' && (preview.isError ? <Alert tone="error">{errorText(preview.error)}</Alert> : <MapView className="h-72" layers={layers} fit={fit} tools={false} demo={d.is_synthetic} />)}
      <dl className="grid gap-x-4 gap-y-1.5 text-[13px] sm:grid-cols-[150px_1fr]">{facts.filter(([, v]) => v).map(([k, v]) => <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd className="break-all">{v}</dd></div>)}</dl>
      <form className="space-y-4 border-t border-line pt-4" onSubmit={(e) => { e.preventDefault(); const f = new FormData(e.currentTarget); save.mutate({ name: f.get('name'), category: f.get('category'), data_source: f.get('data_source'), licence: f.get('licence'), acquisition_date: f.get('acquisition_date') || null, is_synthetic: f.get('is_synthetic') === 'on' }) }}><fieldset disabled={!canEdit} className="grid gap-4 sm:grid-cols-2">
        <Field label="Name"><Input name="name" defaultValue={d.name} required /></Field><Field label="Category"><Select name="category" defaultValue={d.category}><CategoryOptions /></Select></Field><Field label="Data source" className="sm:col-span-2"><Input name="data_source" defaultValue={d.data_source} /></Field><Field label="Licence"><Input name="licence" defaultValue={d.licence} /></Field><Field label="Acquisition date"><Input type="date" name="acquisition_date" defaultValue={d.acquisition_date ?? ''} /></Field><Check name="is_synthetic" defaultChecked={d.is_synthetic} label="Synthetic or test data" /></fieldset>
        {save.isError && <Alert tone="error">{errorText(save.error)}</Alert>}{save.isSuccess && <Alert tone="success">Details saved.</Alert>}
        <div className="flex flex-wrap gap-2">{canEdit && <><Button type="submit" busy={save.isPending}>Save details</Button><Button variant="outline" busy={validate.isPending} onClick={() => validate.mutate({})}>Validate again</Button></>}<Button variant="outline" onClick={() => download(`/datasets/${d.id}/download`, d.original_filename)}><Download />Original file</Button>
          {canEdit && <ConfirmButton size="md" title="Delete dataset?" message={`“${d.name}” will be removed from every criterion that uses it. Completed analyses keep their results.`} onConfirm={async () => { await api.delete(`/datasets/${d.id}`); onClose(); await client.invalidateQueries() }}>Delete</ConfirmButton>}</div></form></div></Dialog>
  )
}
