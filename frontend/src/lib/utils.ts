import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'
import type { Criterion, CriterionFields, Exclusion } from './types'

export const cn = (...v: ClassValue[]) => twMerge(clsx(v))
export const num = (v: number, digits = 1) => v.toLocaleString('en-GB', { minimumFractionDigits: digits, maximumFractionDigits: digits })
export const compact = (v: number) => v.toLocaleString('en-GB', { maximumFractionDigits: 2 })
export const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`
export const pct = (v: number, digits = 1) => `${num(v, digits)}%`
export const date = (v: string | null) => (v ? new Date(v).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : 'Not stated')
export const bytes = (v: number) => (v < 1024 ** 2 ? `${num(v / 1024, 0)} KB` : `${num(v / 1024 ** 2)} MB`)
export const errorText = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong.')

/** Map colours by class code. Dark to light separates the classes for colour-blind readers; grey means ruled out. */
const CLASS_COLORS = ['#B4BCB6', '#D9622F', '#F3C552', '#45A583', '#0B5A40']
export const classColor = (code: number) => CLASS_COLORS[code] ?? '#fff'
export const CLASS_LABELS = ['Excluded', 'Unsuitable', 'Marginally suitable', 'Moderately suitable', 'Highly suitable']
export const SCORE_RAMP = 'linear-gradient(90deg,#D9622F,#F3C552,#A9CF8F,#45A583,#0B5A40)'

export const CATEGORIES: Record<string, { label: string; color: string }> = {
  admin: { label: 'Administrative boundaries', color: '#334155' }, roads: { label: 'Roads', color: '#B45309' },
  settlements: { label: 'Settlements', color: '#9333EA' }, water: { label: 'Water bodies', color: '#0284C7' },
  landcover: { label: 'Land use and land cover', color: '#4D7C0F' }, elevation: { label: 'Elevation', color: '#78716C' },
  soil: { label: 'Soil characteristics', color: '#A16207' }, protected: { label: 'Protected areas', color: '#047857' },
  population: { label: 'Population density', color: '#BE185D' }, flood: { label: 'Flood-risk areas', color: '#0E7490' },
  groundwater: { label: 'Groundwater vulnerability', color: '#4338CA' }, accessibility: { label: 'Accessibility', color: '#C2410C' },
  airport: { label: 'Airports', color: '#6D28D9' }, other: { label: 'Other', color: '#475569' },
}
export const categoryLabel = (c: string) => CATEGORIES[c]?.label ?? c

export const CRITERION_GROUPS = { environmental: 'Environmental', geographical: 'Geographical', socioeconomic: 'Infrastructure and socio-economic' } as const

export function describeExclusion(e: Exclusion | null, unit = ''): string {
  if (!e) return 'None'
  if (e.op === 'inside') return 'Inside the mapped area'
  if (e.op === 'in') return `Classes ${e.value.join(', ')}`
  return `${{ lt: 'Below', lte: 'At or below', gt: 'Above', gte: 'At or above' }[e.op]} ${compact(e.value)} ${unit}`.trim()
}

/** The editable part of a workspace criterion, as the API expects it. */
export function criterionBody(c: Criterion): CriterionFields & { dataset_id: string | null } {
  const { name, description, category, dataset_category, unit, derivation, attribute, criterion_type, direction, standardisation, exclusion, justification, justification_status, is_active } = c
  return { name, description, category, dataset_category, unit, derivation, attribute, criterion_type, direction, standardisation, exclusion, justification, justification_status, is_active, dataset_id: c.dataset_id ?? null }
}
