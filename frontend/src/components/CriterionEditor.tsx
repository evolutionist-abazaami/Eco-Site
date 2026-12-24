import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { api } from '@/lib/api'
import type { Criterion, CriterionFields, Dataset, Exclusion, ScoreClass, Standardisation } from '@/lib/types'
import { CATEGORIES, criterionBody, CRITERION_GROUPS, errorText } from '@/lib/utils'
import { Alert, Button, Check, Dialog, Field, Input, Select, Textarea } from './ui'

const DERIVATIONS: Record<CriterionFields['derivation'], string> = { distance: 'Distance to nearest feature', slope: 'Slope from an elevation model', raster: 'Raster values', categorical: 'Raster classes', attribute: 'Attribute of a vector layer', presence: 'Inside or outside a mapped area' }
export const BASIS = { illustrative: 'Illustrative (not yet justified)', regulation: 'Regulation', literature: 'Literature', expert: 'Expert assessment' }
const toNumber = (v: string) => (v.trim() === '' ? null : Number(v))
const NEW: CriterionFields & { code: string } = { code: '', name: '', description: '', category: 'environmental', dataset_category: 'other', unit: 'm', derivation: 'distance', attribute: null, criterion_type: 'benefit', direction: 'higher_better', standardisation: { method: 'linear', min: 0, max: 1000 }, exclusion: null, justification: '', justification_status: 'illustrative', is_active: true }

/** Edit a workspace criterion, a global default, or create either (criterion = null). */
export function CriterionEditor({ criterion, datasets, base, onClose }: { criterion: Criterion | null; datasets?: Dataset[]; base: string; onClose: () => void }) {
  const [c, setC] = useState<Criterion>(() => criterion ?? ({ ...NEW, id: '', sort_order: 100, dataset_id: null } as Criterion))
  const set = (p: Partial<Criterion>) => setC((x) => ({ ...x, ...p })), client = useQueryClient(), workspace = !!datasets
  const m = useMutation({
    mutationFn: () => {
      const { dataset_id, ...rest } = criterionBody(c)
      if (!criterion) return api.post(base, { ...rest, code: c.code })
      return api.put(`${base}/${c.id}`, workspace ? { ...rest, dataset_id } : { ...rest, code: c.code })
    },
    onSuccess: async () => { await client.invalidateQueries({ queryKey: ['criteria'] }); onClose() },
  })
  const setType = (t: Criterion['criterion_type']) => set({ criterion_type: t, ...(t === 'constraint' ? { standardisation: null, direction: 'custom', exclusion: c.exclusion ?? (c.derivation === 'presence' ? { op: 'inside' } : { op: 'lt', value: 0 }) } : { direction: t === 'benefit' ? 'higher_better' : 'lower_better', standardisation: c.standardisation ?? { method: 'linear', min: 0, max: 1000 } }) })
  const dataset = datasets?.find((d) => d.id === c.dataset_id)
  const suggestions = c.derivation === 'attribute' ? dataset?.meta.attributes?.find((a) => a.name === c.attribute)?.values : dataset?.meta.classes
  const pick = <K extends string>(options: Record<K, string>) => (Object.entries(options) as [K, string][]).map(([k, v]) => <option key={k} value={k}>{v}</option>)
  return (
    <Dialog open wide onClose={onClose} title={criterion ? criterion.name : 'New criterion'} footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button busy={m.isPending} onClick={() => m.mutate()}>Save criterion</Button></>}>
      <div className="space-y-5">{m.isError && <Alert tone="error">{errorText(m.error)}</Alert>}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name"><Input value={c.name} onChange={(e) => set({ name: e.target.value })} /></Field>
          {!criterion ? <Field label="Code" hint="Lowercase letters, numbers and underscores"><Input value={c.code} onChange={(e) => set({ code: e.target.value })} placeholder="airport_distance" /></Field> : <Field label="Group"><Select value={c.category} onChange={(e) => set({ category: e.target.value as Criterion['category'] })}>{pick(CRITERION_GROUPS)}</Select></Field>}
          <Field label="Description" className="sm:col-span-2"><Textarea className="min-h-16" value={c.description} onChange={(e) => set({ description: e.target.value })} /></Field>
          <Field label="Type"><Select value={c.criterion_type} onChange={(e) => setType(e.target.value as Criterion['criterion_type'])}><option value="benefit">Benefit: more is better</option><option value="cost">Cost: less is better</option><option value="constraint">Constraint: excludes land only</option></Select></Field>
          <Field label="How values are derived"><Select value={c.derivation} onChange={(e) => set({ derivation: e.target.value as Criterion['derivation'] })}>{pick(DERIVATIONS)}</Select></Field>
          <Field label="Dataset category"><Select value={c.dataset_category} onChange={(e) => set({ dataset_category: e.target.value })}>{Object.entries(CATEGORIES).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</Select></Field>
          <Field label="Unit"><Input value={c.unit} onChange={(e) => set({ unit: e.target.value })} /></Field>
          {workspace && <DatasetSelect className="sm:col-span-2" criterion={c} datasets={datasets} onChange={(dataset_id) => set({ dataset_id })} />}
          {(c.derivation === 'attribute' || (c.derivation === 'categorical' && dataset?.kind === 'vector')) && <Field label="Attribute to read">{dataset?.meta.attributes ? <Select value={c.attribute ?? ''} onChange={(e) => set({ attribute: e.target.value || null })}><option value="">Choose an attribute</option>{dataset.meta.attributes.map((a) => <option key={a.name}>{a.name}</option>)}</Select> : <Input value={c.attribute ?? ''} onChange={(e) => set({ attribute: e.target.value || null })} />}</Field>}
        </div>
        {c.criterion_type !== 'constraint' && <fieldset className="rounded-md border border-line p-4"><legend className="px-1 font-semibold">Scoring from 1 (worst) to 5 (best)</legend>
          <div className="mb-4 grid gap-4 sm:grid-cols-2"><Field label="Method"><Select value={c.standardisation?.method} onChange={(e) => set({ standardisation: ({ classes: { method: 'classes', classes: [{ min: null, max: 500, score: 1 }, { min: 500, max: null, score: 5 }] }, linear: { method: 'linear', min: 0, max: 1000 }, categorical: { method: 'categorical', scores: Object.fromEntries((suggestions ?? []).map((s) => [s, 3])) } } as Record<string, Standardisation>)[e.target.value] })}><option value="classes">Threshold classes</option><option value="linear">Linear scale</option><option value="categorical">Score per category</option></Select></Field>
            <Field label="Direction"><Select value={c.direction} onChange={(e) => set({ direction: e.target.value as Criterion['direction'] })}>{c.criterion_type === 'benefit' && <option value="higher_better">Higher values are better</option>}{c.criterion_type === 'cost' && <option value="lower_better">Lower values are better</option>}<option value="custom">Set by the scores below</option></Select></Field></div>
          {c.standardisation && <Scoring value={c.standardisation} unit={c.unit} suggestions={suggestions ?? []} onChange={(standardisation) => set({ standardisation })} />}</fieldset>}
        <fieldset className="rounded-md border border-line p-4"><legend className="px-1 font-semibold">Exclusion rule</legend><ExclusionEditor value={c.exclusion} unit={c.unit} required={c.criterion_type === 'constraint'} onChange={(exclusion) => set({ exclusion })} /></fieldset>
        <div className="grid gap-4 sm:grid-cols-[220px_1fr]"><Field label="Basis for the thresholds"><Select value={c.justification_status} onChange={(e) => set({ justification_status: e.target.value as Criterion['justification_status'] })}>{pick(BASIS)}</Select></Field><Field label="Source or justification" hint="Cite the document, section and year, or name the expert panel."><Textarea className="min-h-16" value={c.justification} onChange={(e) => set({ justification: e.target.value })} /></Field></div>
        <Check checked={c.is_active} onChange={(e) => set({ is_active: e.target.checked })} label="Active" hint="Inactive criteria cannot be weighted or used in new analyses." /></div>
    </Dialog>
  )
}

export function DatasetSelect({ criterion: c, datasets, onChange, className, disabled }: { criterion: Criterion; datasets: Dataset[]; onChange: (id: string | null) => void; className?: string; disabled?: boolean }) {
  const kind = { distance: 'vector', presence: 'vector', attribute: 'vector', slope: 'raster', raster: 'raster', categorical: null }[c.derivation]
  const usable = datasets.filter((d) => d.status === 'ready' && (!kind || d.kind === kind)), matches = usable.filter((d) => d.category === c.dataset_category), rest = usable.filter((d) => d.category !== c.dataset_category)
  return <Field label="Dataset" className={className} hint={usable.length ? undefined : `No valid ${kind ?? ''} dataset is available yet.`}><Select disabled={disabled} value={c.dataset_id ?? ''} onChange={(e) => onChange(e.target.value || null)}><option value="">Not assigned</option>{matches.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}{rest.length > 0 && <optgroup label="Other categories">{rest.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</optgroup>}</Select></Field>
}

function Scoring({ value, unit, suggestions, onChange }: { value: Standardisation; unit: string; suggestions: string[]; onChange: (s: Standardisation) => void }) {
  const [name, setName] = useState('')
  if (value.method === 'linear') return <div className="grid grid-cols-2 gap-4"><Field label={`Lower bound ${unit && `(${unit})`}`}><Input type="number" step="any" value={value.min} onChange={(e) => onChange({ ...value, min: Number(e.target.value) })} /></Field><Field label={`Upper bound ${unit && `(${unit})`}`} hint="Values beyond the bounds take the end score."><Input type="number" step="any" value={value.max} onChange={(e) => onChange({ ...value, max: Number(e.target.value) })} /></Field></div>
  if (value.method === 'categorical') {
    const missing = suggestions.filter((s) => !(s in value.scores)), add = (k: string) => { if (k) onChange({ ...value, scores: { ...value.scores, [k]: 3 } }) }
    return <div className="space-y-2">{Object.entries(value.scores).map(([k, s]) => <div key={k} className="flex items-center gap-3"><span className="flex-1">{k}</span><ScoreInput value={s} onChange={(v) => onChange({ ...value, scores: { ...value.scores, [k]: v } })} label={`Score for ${k}`} /><Button variant="ghost" size="icon" aria-label={`Remove ${k}`} onClick={() => { const scores = { ...value.scores }; delete scores[k]; onChange({ ...value, scores }) }}><Trash2 /></Button></div>)}
      {missing.length > 0 && <Alert tone="warning">The dataset also contains {missing.join(', ')}. Unscored categories become NoData. <button type="button" className="font-semibold underline" onClick={() => onChange({ ...value, scores: { ...value.scores, ...Object.fromEntries(missing.map((x) => [x, 3])) } })}>Add them</button></Alert>}
      <div className="flex gap-2"><Input value={name} onChange={(e) => setName(e.target.value)} aria-label="New category" placeholder="Category name or code" /><Button variant="outline" onClick={() => { add(name.trim()); setName('') }}><Plus />Add</Button></div></div>
  }
  const rows = value.classes
  const edit = (i: number, p: Partial<ScoreClass>) => onChange({ ...value, classes: rows.map((r, k) => (k === i ? { ...r, ...p } : k === i + 1 && 'max' in p ? { ...r, min: p.max! } : r)) })
  const remove = (i: number) => { const next = rows.filter((_, k) => k !== i); next[0] = { ...next[0], min: null }; next.forEach((r, k) => { if (k) next[k] = { ...r, min: next[k - 1].max } }); next[next.length - 1] = { ...next[next.length - 1], max: null }; onChange({ ...value, classes: next }) }
  return <div className="space-y-2"><div className="grid grid-cols-[1fr_1fr_88px_32px] gap-3 text-xs text-muted"><span>From {unit && `(${unit})`}</span><span>To, not included</span><span>Score</span></div>
    {rows.map((r, i) => <div key={i} className="grid grid-cols-[1fr_1fr_88px_32px] items-center gap-3"><Input disabled value={r.min ?? 'No minimum'} aria-label={`Class ${i + 1} from`} />{i === rows.length - 1 ? <Input disabled value="No maximum" aria-label={`Class ${i + 1} to`} /> : <Input type="number" step="any" value={r.max ?? ''} aria-label={`Class ${i + 1} to`} onChange={(e) => edit(i, { max: toNumber(e.target.value) })} />}<ScoreInput value={r.score} onChange={(score) => edit(i, { score })} label={`Class ${i + 1} score`} /><Button variant="ghost" size="icon" disabled={rows.length < 2} aria-label={`Remove class ${i + 1}`} onClick={() => remove(i)}><Trash2 /></Button></div>)}
    <Button variant="outline" size="sm" onClick={() => { const last = rows[rows.length - 1], at = (last.min ?? 0) + 500; onChange({ ...value, classes: [...rows.slice(0, -1), { ...last, max: at }, { min: at, max: null, score: last.score }] }) }}><Plus />Add class</Button></div>
}
const ScoreInput = ({ value, onChange, label }: { value: number; onChange: (v: number) => void; label: string }) => <Input type="number" min={1} max={5} step={0.5} className="w-[88px]" aria-label={label} value={value} onChange={(e) => onChange(Number(e.target.value))} />

function ExclusionEditor({ value, unit, required, onChange }: { value: Exclusion | null; unit: string; required: boolean; onChange: (e: Exclusion | null) => void }) {
  const op = value?.op ?? ''
  return <div className="grid gap-4 sm:grid-cols-2"><Field label="Exclude land when" hint="Excluded land is never suitable, whatever its score."><Select value={op} onChange={(e) => { const o = e.target.value; onChange(!o ? null : o === 'inside' ? { op: 'inside' } : o === 'in' ? { op: 'in', value: [] } : { op: o as 'lt', value: value && 'value' in value && typeof value.value === 'number' ? value.value : 0 }) }}>{!required && <option value="">Never</option>}<option value="lt">The value is below</option><option value="lte">The value is at or below</option><option value="gt">The value is above</option><option value="gte">The value is at or above</option><option value="in">The class is one of</option><option value="inside">It is inside the mapped area</option></Select></Field>
    {value && value.op === 'in' && <Field label="Classes, separated by commas"><Input defaultValue={value.value.join(', ')} onChange={(e) => onChange({ op: 'in', value: e.target.value.split(',').map((s) => s.trim()).filter(Boolean) })} /></Field>}
    {value && value.op !== 'in' && value.op !== 'inside' && <Field label={`Threshold ${unit && `(${unit})`}`}><Input type="number" step="any" value={value.value} onChange={(e) => onChange({ ...value, value: Number(e.target.value) })} /></Field>}</div>
}
