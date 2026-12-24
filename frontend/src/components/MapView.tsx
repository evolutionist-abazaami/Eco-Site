import 'maplibre-gl/dist/maplibre-gl.css'
import turfArea from '@turf/area'
import turfLength from '@turf/length'
import type { Feature, FeatureCollection, Geometry } from 'geojson'
import { Check, Download, Hexagon, Maximize, Ruler, Square, Trash2, Undo2 } from 'lucide-react'
import { Map as MapLibre, type ImageSource, NavigationControl, ScaleControl, setWorkerUrl, type GeoJSONSource, type LngLatBoundsLike, type StyleSpecification } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { cn, num } from '@/lib/utils'
import { Button } from './ui'

setWorkerUrl(workerUrl)

export type MapLayer = { id: string; name: string; visible: boolean; opacity: number } & (
  | { kind: 'vector'; data: FeatureCollection | Feature | Geometry; color: string; outlineOnly?: boolean; selected?: string }
  | { kind: 'raster'; image: string; coordinates: [number, number][] }
)
export interface LegendItem { label: string; color: string }
export type Bounds = [number, number, number, number]
type Tool = 'none' | 'distance' | 'area' | 'polygon'

const SAT = import.meta.env.VITE_SATELLITE_TILES as string | undefined
const BASEMAPS = [
  { id: 'osm', label: 'Streets', tiles: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png', attribution: '© OpenStreetMap contributors', maxzoom: 19 },
  { id: 'terrain', label: 'Terrain', tiles: 'https://tile.opentopomap.org/{z}/{x}/{y}.png', attribution: '© OpenStreetMap contributors, SRTM. Map style © OpenTopoMap (CC-BY-SA)', maxzoom: 17 },
  ...(SAT ? [{ id: 'satellite', label: 'Satellite', tiles: SAT, attribution: (import.meta.env.VITE_SATELLITE_ATTRIBUTION as string) || '', maxzoom: 19 }] : []),
]
const EMPTY: FeatureCollection = { type: 'FeatureCollection', features: [] }

const STYLE: StyleSpecification = {
  version: 8,
  sources: {
    ...Object.fromEntries(BASEMAPS.map((b) => [b.id, { type: 'raster' as const, tiles: [b.tiles], tileSize: 256, attribution: b.attribution, maxzoom: b.maxzoom }])),
    draw: { type: 'geojson', data: EMPTY },
  },
  layers: [
    { id: 'plain', type: 'background', paint: { 'background-color': '#eaefe7' } },
    ...BASEMAPS.map((b, i) => ({ id: b.id, type: 'raster' as const, source: b.id, layout: { visibility: i ? ('none' as const) : ('visible' as const) } })),
    { id: 'draw-fill', type: 'fill', source: 'draw', filter: ['==', ['geometry-type'], 'Polygon'], paint: { 'fill-color': '#14532d', 'fill-opacity': 0.15 } },
    { id: 'draw-line', type: 'line', source: 'draw', paint: { 'line-color': '#14532d', 'line-width': 2.5, 'line-dasharray': [2, 1] } },
    { id: 'draw-point', type: 'circle', source: 'draw', filter: ['==', ['geometry-type'], 'Point'], paint: { 'circle-radius': 5, 'circle-color': '#fff', 'circle-stroke-color': '#14532d', 'circle-stroke-width': 2 } },
  ],
}

export function boundsOf(g: unknown): Bounds | null {
  const b: Bounds = [Infinity, Infinity, -Infinity, -Infinity]
  const walk = (v: unknown): void => {
    if (!Array.isArray(v)) return
    if (typeof v[0] === 'number') { b[0] = Math.min(b[0], v[0]); b[1] = Math.min(b[1], v[1]); b[2] = Math.max(b[2], v[0]); b[3] = Math.max(b[3], v[1]) } else v.forEach(walk)
  }
  const visit = (o: { features?: unknown[]; geometry?: unknown; coordinates?: unknown }): void => {
    if (o?.features) o.features.forEach((f) => visit(f as never))
    else if (o?.geometry) visit(o.geometry as never)
    else walk(o?.coordinates)
  }
  visit(g as never)
  return Number.isFinite(b[0]) ? b : null
}

function drawn(points: [number, number][], tool: Tool): FeatureCollection {
  const f: Feature[] = points.map((p) => ({ type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: p } }))
  if (tool !== 'distance' && points.length > 2) f.push({ type: 'Feature', properties: {}, geometry: { type: 'Polygon', coordinates: [[...points, points[0]]] } })
  else if (points.length > 1) f.push({ type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: points } })
  return { type: 'FeatureCollection', features: f }
}

function measure(points: [number, number][], tool: Tool): string {
  const shape = drawn(points, tool).features.at(-1)
  if (!shape || shape.geometry.type === 'Point') return 'Click the map to add points'
  if (shape.geometry.type === 'LineString') { const km = turfLength(shape); return km < 1 ? `${num(km * 1000, 0)} m` : `${num(km, 2)} km` }
  const m2 = turfArea(shape); return m2 < 1e6 ? `${num(m2 / 1e4, 2)} ha` : `${num(m2 / 1e6, 2)} km²`
}

interface Props {
  layers: MapLayer[]; fit?: Bounds | null; legend?: LegendItem[]; title?: string; demo?: boolean; className?: string; tools?: boolean; startDrawing?: boolean
  onPolygon?: (g: Geometry) => void
  onPick?: (p: { lon: number; lat: number; features: { layer: string; properties: Record<string, unknown> }[] }) => void
  children?: ReactNode
}

/** The map. Layers are drawn in order, with the first entry on top. */
export default function MapView({ layers, fit, legend, title = 'Ecosite map', demo, className, tools = true, startDrawing, onPolygon, onPick, children }: Props) {
  const box = useRef<HTMLDivElement>(null), wrap = useRef<HTMLDivElement>(null), map = useRef<MapLibre | null>(null)
  const [ready, setReady] = useState(false), [failed, setFailed] = useState(false)
  const [basemap, setBasemap] = useState('osm'), [tool, setTool] = useState<Tool>(startDrawing ? 'polygon' : 'none')
  const [points, setPoints] = useState<[number, number][]>([])
  const state = useRef({ tool, layers, onPick }), loaded = useRef(new Map<string, unknown>())
  useEffect(() => { state.current = { tool, layers, onPick } })

  useEffect(() => {
    let m: MapLibre
    try {
      m = new MapLibre({ container: box.current!, style: STYLE, center: [-1.2, 7.9], zoom: 6, canvasContextAttributes: { preserveDrawingBuffer: true }, attributionControl: { compact: false }, dragRotate: false, touchPitch: false })
      m.touchZoomRotate.disableRotation(); m.keyboard.disableRotation() // north stays up, as the exported arrow states
    } catch { setFailed(true); return }
    map.current = m
    m.addControl(new NavigationControl({ showCompass: false }), 'top-right')
    m.addControl(new ScaleControl({ unit: 'metric' }), 'bottom-left')
    m.on('load', () => setReady(true))
    m.on('click', (e) => {
      const s = state.current
      if (s.tool !== 'none') { setPoints((p) => [...p, [e.lngLat.lng, e.lngLat.lat]]); return }
      const ids = m.getStyle().layers.map((l) => l.id).filter((id) => id.startsWith('v:'))
      const seen = new Set<string>()
      const features = m.queryRenderedFeatures([[e.point.x - 4, e.point.y - 4], [e.point.x + 4, e.point.y + 4]], { layers: ids }).flatMap((f) => {
        const layer = s.layers.find((l) => l.id === f.source)?.name ?? '', key = layer + JSON.stringify(f.properties)
        if (seen.has(key)) return []
        seen.add(key); return [{ layer, properties: f.properties as Record<string, unknown> }]
      })
      s.onPick?.({ lon: e.lngLat.lng, lat: e.lngLat.lat, features })
    })
    const observer = new ResizeObserver(() => m.resize())
    observer.observe(box.current!)
    return () => { observer.disconnect(); m.remove(); map.current = null; loaded.current.clear(); setReady(false) }
  }, [])

  useEffect(() => { if (ready) for (const b of BASEMAPS) map.current!.setLayoutProperty(b.id, 'visibility', b.id === basemap ? 'visible' : 'none') }, [basemap, ready])
  useEffect(() => { if (map.current) map.current.getCanvas().style.cursor = tool === 'none' ? (onPick ? 'pointer' : '') : 'crosshair' }, [tool, ready, onPick])
  useEffect(() => { if (ready) (map.current!.getSource('draw') as GeoJSONSource).setData(drawn(points, tool)) }, [points, tool, ready])

  const key = fit?.join()
  useEffect(() => { if (ready && fit) map.current!.fitBounds(fit as LngLatBoundsLike, { padding: 40, duration: 0 }) }, [key, ready]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const m = map.current
    if (!m || !ready) return
    const wanted = new Set(layers.map((l) => l.id))
    for (const l of m.getStyle().layers) if (/^[vr]:/.test(l.id) && !wanted.has((l as { source: string }).source)) m.removeLayer(l.id)
    for (const id of Object.keys(m.getStyle().sources)) if (id !== 'draw' && !BASEMAPS.some((b) => b.id === id) && !wanted.has(id)) { m.removeSource(id); loaded.current.delete(id) }
    for (const l of [...layers].reverse()) {
      const visibility = l.visible ? 'visible' : 'none'
      // Send data only when it changes, so moving an opacity slider stays smooth.
      const existing = m.getSource(l.id), content = l.kind === 'raster' ? l.image : l.data, changed = loaded.current.get(l.id) !== content
      loaded.current.set(l.id, content)
      if (l.kind === 'raster') {
        const coordinates = l.coordinates as [[number, number], [number, number], [number, number], [number, number]]
        if (existing) { if (changed) (existing as ImageSource).updateImage({ url: l.image, coordinates }) }
        else { m.addSource(l.id, { type: 'image', url: l.image, coordinates }); m.addLayer({ id: `r:${l.id}`, type: 'raster', source: l.id, paint: { 'raster-resampling': 'nearest', 'raster-fade-duration': 0 } }, 'draw-fill') }
        m.setPaintProperty(`r:${l.id}`, 'raster-opacity', l.opacity)
        m.setLayoutProperty(`r:${l.id}`, 'visibility', visibility)
        m.moveLayer(`r:${l.id}`, 'draw-fill')
        continue
      }
      const data = ('type' in l.data && (l.data.type === 'FeatureCollection' || l.data.type === 'Feature') ? l.data : { type: 'Feature', properties: {}, geometry: l.data }) as FeatureCollection
      if (existing) { if (changed) (existing as GeoJSONSource).setData(data) }
      else {
        m.addSource(l.id, { type: 'geojson', data })
        m.addLayer({ id: `v:${l.id}:fill`, type: 'fill', source: l.id, filter: ['==', ['geometry-type'], 'Polygon'], paint: { 'fill-color': l.color } }, 'draw-fill')
        m.addLayer({ id: `v:${l.id}:line`, type: 'line', source: l.id, filter: ['!=', ['geometry-type'], 'Point'], paint: { 'line-color': l.color, 'line-width': 2 } }, 'draw-fill')
        m.addLayer({ id: `v:${l.id}:point`, type: 'circle', source: l.id, filter: ['==', ['geometry-type'], 'Point'], paint: { 'circle-radius': 5, 'circle-color': l.color, 'circle-stroke-color': '#fff', 'circle-stroke-width': 1.5 } }, 'draw-fill')
      }
      m.setPaintProperty(`v:${l.id}:fill`, 'fill-opacity', l.outlineOnly ? 0 : l.opacity * 0.35)
      m.setPaintProperty(`v:${l.id}:line`, 'line-opacity', l.opacity)
      m.setPaintProperty(`v:${l.id}:line`, 'line-width', l.selected ? ['case', ['==', ['get', 'label'], l.selected], 5, 2] : 2)
      m.setPaintProperty(`v:${l.id}:point`, 'circle-opacity', l.opacity)
      for (const part of ['fill', 'line', 'point']) { m.setLayoutProperty(`v:${l.id}:${part}`, 'visibility', visibility); m.moveLayer(`v:${l.id}:${part}`, 'draw-fill') }
    }
  }, [layers, ready])

  const choose = (t: Tool) => { setPoints([]); setTool((x) => (x === t ? 'none' : t)) }
  const finish = () => { onPolygon?.({ type: 'Polygon', coordinates: [[...points, points[0]]] }); setPoints([]); setTool('none') }

  const exportPng = useCallback(() => {
    const src = map.current!.getCanvas(), k = window.devicePixelRatio || 1
    const items = legend ?? [], columns = Math.max(1, Math.floor(src.width / k / 165)), foot = (58 + Math.ceil(items.length / columns) * 20) * k, wide = src.width - 24 * k
    const c = Object.assign(document.createElement('canvas'), { width: src.width, height: src.height + foot + 34 * k }), g = c.getContext('2d')!
    g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height)
    g.drawImage(src, 0, 34 * k)
    g.fillStyle = '#10201a'; g.font = `600 ${15 * k}px "Mona Sans Variable", sans-serif`; g.fillText(title, 12 * k, 22 * k, wide)
    if (demo) { g.fillStyle = '#fcd34d'; g.fillRect(12 * k, 44 * k, 176 * k, 24 * k); g.fillStyle = '#451a03'; g.font = `700 ${13 * k}px "Mona Sans Variable", sans-serif`; g.fillText('DEMONSTRATION DATA', 20 * k, 61 * k, 160 * k); g.fillStyle = '#10201a' }
    const x = c.width - 26 * k, y = c.height - foot - 70 * k // north arrow
    g.beginPath(); g.moveTo(x, y); g.lineTo(x + 8 * k, y + 24 * k); g.lineTo(x, y + 18 * k); g.lineTo(x - 8 * k, y + 24 * k); g.fill(); g.fillText('N', x - 5 * k, y - 5 * k)
    const lat = map.current!.getCenter().lat, mpp = (40075016.686 * Math.cos((lat * Math.PI) / 180)) / (512 * 2 ** map.current!.getZoom())
    const metres = [50000, 20000, 10000, 5000, 2000, 1000, 500, 200, 100, 50].find((v) => v / mpp < 140) ?? 20, top = c.height - foot
    g.font = `${11 * k}px "Mona Sans Variable", sans-serif`
    g.fillRect(12 * k, top + 16 * k, (metres / mpp) * k, 4 * k); g.fillText(metres >= 1000 ? `${metres / 1000} km` : `${metres} m`, 16 * k + (metres / mpp) * k, top + 22 * k)
    items.forEach((it, i) => { const cx = (12 + (i % columns) * 165) * k, cy = top + (32 + Math.floor(i / columns) * 20) * k; g.fillStyle = it.color; g.fillRect(cx, cy, 12 * k, 12 * k); g.fillStyle = '#10201a'; g.fillText(it.label, cx + 17 * k, cy + 10 * k, 140 * k) })
    g.fillStyle = '#55655c'; g.fillText(BASEMAPS.find((b) => b.id === basemap)?.attribution ?? '', 12 * k, c.height - 20 * k, wide); g.fillText('Web Mercator (EPSG:3857). Preliminary planning output.', 12 * k, c.height - 6 * k, wide)
    const a = Object.assign(document.createElement('a'), { href: c.toDataURL('image/png'), download: `${demo ? 'DEMO_' : ''}ecosite-map.png` }); a.click()
  }, [basemap, legend, title, demo])

  const toolButton = (t: Tool, Icon: typeof Ruler, label: string) => <Button variant={tool === t ? 'primary' : 'ghost'} size="icon" title={label} aria-label={label} aria-pressed={tool === t} onClick={() => choose(t)}><Icon /></Button>
  return (
    <div ref={wrap} className={cn('relative overflow-hidden rounded-2xl border border-line bg-tint', className)}>
      <div ref={box} className="size-full" role="application" aria-label={title} />
      {failed && <p className="absolute inset-0 grid place-items-center p-6 text-center text-muted">This browser cannot display the map because WebGL is unavailable.</p>}
      <div className="absolute top-3 left-3 flex flex-wrap items-center gap-1 rounded-xl bg-surface p-1 shadow-md ring-1 ring-ink/5">
        {tools && <>{toolButton('distance', Ruler, 'Measure distance')}{toolButton('area', Square, 'Measure area')}</>}
        {onPolygon && toolButton('polygon', Hexagon, 'Draw a polygon')}
        <select aria-label="Basemap" className="h-8 rounded-lg px-2 text-[13px] hover:bg-tint" value={basemap} onChange={(e) => setBasemap(e.target.value)}>{BASEMAPS.map((b) => <option key={b.id} value={b.id}>{b.label}</option>)}<option value="none">No basemap</option></select>
        {tools && <>
          <Button variant="ghost" size="icon" title="Fullscreen" aria-label="Fullscreen" onClick={() => (document.fullscreenElement ? document.exitFullscreen() : wrap.current?.requestFullscreen())}><Maximize /></Button>
          <Button variant="ghost" size="icon" title="Export map image" aria-label="Export map image" onClick={exportPng}><Download /></Button>
        </>}
      </div>
      {tool !== 'none' && <div role="status" className="absolute top-16 left-3 flex items-center gap-1 rounded-xl bg-surface shadow-md ring-1 ring-ink/5 py-1 pr-1 pl-3">
        <span className="mr-2 font-medium">{measure(points, tool)}</span>
        <Button variant="ghost" size="icon" aria-label="Undo last point" disabled={!points.length} onClick={() => setPoints((p) => p.slice(0, -1))}><Undo2 /></Button>
        <Button variant="ghost" size="icon" aria-label="Clear" onClick={() => setPoints([])}><Trash2 /></Button>
        {tool === 'polygon' && <Button size="sm" disabled={points.length < 3} onClick={finish}><Check />Use this area</Button>}
      </div>}
      {!!legend?.length && <div className="absolute right-3 bottom-8 max-h-[45%] overflow-y-auto rounded-xl bg-surface px-3.5 py-2.5 text-xs shadow-md ring-1 ring-ink/5"><p className="mb-1 font-semibold">Legend</p><ul className="space-y-1">{legend.map((l) => <li key={l.label} className="flex items-center gap-2"><span className="size-3 rounded-[2px]" style={{ background: l.color }} />{l.label}</li>)}</ul></div>}
      {demo && <div className="absolute bottom-12 left-3 rounded-md bg-amber-300 px-2 py-1 text-xs font-bold text-amber-950">DEMONSTRATION DATA</div>}
      {children}
    </div>
  )
}
