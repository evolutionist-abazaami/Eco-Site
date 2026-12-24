import type { Feature, FeatureCollection, MultiPolygon, Polygon } from 'geojson'

export type Role = 'admin' | 'analyst' | 'viewer'
export interface User { id: string; email: string; full_name: string; organisation: string; role: Role; is_active: boolean; created_at: string }

export interface Workspace {
  id: string; name: string; description: string; country: string; region: string; municipality: string
  study_area_source: string; is_published: boolean; is_demo: boolean; owner_id: string; created_at: string; updated_at: string
  has_study_area: boolean; can_edit: boolean
  counts: { datasets: number; analyses: number; ahp_configurations: number }
}
export interface WorkspaceDetail extends Workspace { study_area: MultiPolygon | null; area_km2: number | null }
export interface AdminArea { id: string; name: string; region: string; country: string; area_km2: number }
export interface Member { profile_id: string; email: string; full_name: string; can_edit: boolean }

export interface Issue { severity: 'error' | 'warning'; code: string; message: string }
export interface Attribute { name: string; type: string; values: string[] | null }
export interface Dataset {
  id: string; workspace_id: string; name: string; category: string; kind: 'vector' | 'raster' | null; file_format: string
  original_filename: string; size_bytes: number; sha256: string; status: 'uploaded' | 'processing' | 'ready' | 'invalid'
  crs: string | null; extent: Polygon | null; geometry_type: string | null; feature_count: number | null
  meta: { attributes?: Attribute[]; classes?: string[] | null; resolution?: number[]; approx_resolution_m?: number; unit?: string
    width?: number; height?: number; stats?: { min: number; max: number; mean: number; std: number } }
  issues: Issue[]; data_source: string; licence: string; acquisition_date: string | null; is_synthetic: boolean; created_at: string
}
export type Preview =
  | { type: 'vector'; truncated: boolean; geojson: FeatureCollection }
  | ({ type: 'raster'; classes: string[] | null } & RasterImage)
export interface RasterImage { image: string; coordinates: [number, number][]; min: number; max: number }

export interface ScoreClass { min: number | null; max: number | null; score: number }
export type Standardisation =
  | { method: 'classes'; classes: ScoreClass[] }
  | { method: 'linear'; min: number; max: number }
  | { method: 'categorical'; scores: Record<string, number> }
export type Exclusion = { op: 'inside' } | { op: 'lt' | 'lte' | 'gt' | 'gte'; value: number } | { op: 'in'; value: string[] }
export interface CriterionFields {
  name: string; description: string; category: 'environmental' | 'geographical' | 'socioeconomic'; dataset_category: string; unit: string
  derivation: 'distance' | 'slope' | 'raster' | 'categorical' | 'attribute' | 'presence'; attribute: string | null
  criterion_type: 'benefit' | 'cost' | 'constraint'; direction: 'higher_better' | 'lower_better' | 'custom'
  standardisation: Standardisation | null; exclusion: Exclusion | null; justification: string
  justification_status: 'illustrative' | 'regulation' | 'literature' | 'expert'; is_active: boolean
}
export interface Criterion extends CriterionFields { id: string; code: string; sort_order: number; workspace_id?: string; dataset_id?: string | null; weight?: number | null }

export interface AHPResult {
  n: number; method: string; matrix: number[][]; normalised_matrix: number[][]; weights: number[]; lambda_max: number
  consistency_index: number; random_index: number; consistency_ratio: number; is_consistent: boolean
}
export interface AHPConfig { id: string; workspace_id: string; name: string; criteria_codes: string[]; matrix: number[][]; method: string; results: AHPResult; expert_source: string; notes: string; created_at: string }

export type Status = 'draft' | 'pending' | 'preparing' | 'processing' | 'completed' | 'failed'
export interface AreaRow { cells: number; km2: number; hectares: number; percent: number }
export interface ClassRow extends AreaRow { code: number; key: string; label: string; color: string }
export interface Statistics { total: AreaRow; classes: ClassRow[]; nodata: AreaRow; study_area_polygon_km2: number; exclusions: { key: string; name: string; km2: number; percent: number }[] }
export interface Processing { resolution_m: number; buffer_m: number; breaks: [number, number, number]; candidate_min_area_ha: number; candidate_min_class: number }
export interface SnapshotCriterion extends CriterionFields { code: string; weight: number | null; dataset: { id: string; name: string; data_source: string; acquisition_date: string | null; crs: string; is_synthetic: boolean } }
export interface Configuration {
  study_area: MultiPolygon; study_area_source: string; criteria: SnapshotCriterion[]; processing: Processing
  ahp: { id: string; name: string; criteria_codes: string[]; results: AHPResult; expert_source: string }
}
export interface AnalysisSummary { id: string; workspace_id: string; name: string; objective: string; status: Status; progress: number; stage: string; error: string | null; uses_synthetic: boolean; created_at: string; completed_at: string | null; statistics?: Statistics | null }
export interface AnalysisDetail extends AnalysisSummary { configuration: Configuration; can_edit: boolean }
export interface CandidateProps { label: string; rank: number; area_ha: number; mean_score: number; min_score: number; max_score: number; compactness: number; suitability_class: string; location: [number, number]; criterion_values: Record<string, { mean: number; min: number; max: number }> }
export interface Results extends AnalysisSummary {
  statistics: Statistics; weights: Record<string, number>; labels: Record<string, string[]>; warnings: string[]
  grid: { crs: string; crs_name: string; resolution_m: number; width: number; height: number }
  mean_score: number | null; processing_seconds: number; checksums: Record<string, string>; configuration: Configuration
  candidates: { type: 'FeatureCollection'; features: Feature<MultiPolygon, CandidateProps>[] }
}
export interface Inspection {
  inside: boolean; score?: number | null; class_code?: number; class_label?: string; color?: string | null
  criteria?: { code: string; name: string; unit: string; type: string; value: number | null; label: string | null; score: number | null; weight: number | null; contribution: number | null; excludes: boolean; exclusion: Exclusion | null }[]
}
export interface SensitivityRun {
  id: string; analysis_id: string; kind: 'scenario' | 'one_at_a_time'; name: string; created_at: string; parameters: { change?: number }
  results: {
    weights?: Record<string, number>; statistics?: Statistics; changed_percent?: number; difference?: { min: number; max: number; mean: number } | null
    transition?: { classes: string[]; cells: number[][] }
    runs?: { code: string; change: number; changed_percent: number }[]; stable_percent?: number; unstable_percent?: number; max_instability?: number
  }
}
export interface Report { id: string; analysis_id: string; analysis_name: string; workspace_id: string; title: string; size_bytes: number; uses_synthetic: boolean; created_at: string }
