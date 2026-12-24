import { ArrowRight, Droplets, FileText, Layers, Map, Scale, ShieldAlert, SlidersHorizontal, Trees, Users } from 'lucide-react'
import { useEffect, useRef, useState, type PointerEvent } from 'react'
import { Link } from 'react-router-dom'
import { Logo } from '@/components/Layout'
import { buttonClass, useTitle } from '@/components/ui'
import outline from '@/lib/ejisu.json'
import { useSession } from '@/lib/session'
import { cn } from '@/lib/utils'

const CLASSES = [['Excluded', '#5B1212'], ['Unsuitable', '#C81E1E'], ['Marginally suitable', '#EA8A00'], ['Moderately suitable', '#A3E635'], ['Highly suitable', '#15803D']] as const
const wave = (x: number, y: number) => 0.5 + 0.22 * Math.sin(x * 9 + 2 * Math.sin(y * 5)) + 0.2 * Math.cos(y * 11 - 1.5 * Math.sin(x * 7)) + 0.1 * Math.sin((x + y) * 21)
const river = (x: number) => 0.45 + 0.13 * Math.sin(x * 6.5) + 0.04 * Math.sin(x * 17)
const classAt = (x: number, y: number) => (Math.abs(y - river(x)) < 0.028 || (x - 0.3) ** 2 + (y - 0.2) ** 2 < 0.006 ? 0 : Math.max(1, Math.min(4, 1 + Math.floor(wave(x, y) * 4))))

/** Decorative pattern inside a real district outline. It is labelled as an illustration. */
function HeroMap() {
  const ref = useRef<HTMLCanvasElement>(null), [hover, setHover] = useState<number | null>(null), [only, setOnly] = useState<number | null>(null)
  const N = 74, S = 740
  useEffect(() => {
    const c = ref.current!.getContext('2d')!, path = new Path2D()
    outline.points.forEach(([x, y], i) => (i ? path.lineTo(x * S, y * S) : path.moveTo(x * S, y * S)))
    c.clearRect(0, 0, S, S); c.save(); c.clip(path)
    for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) {
      const k = classAt((i + 0.5) / N, (j + 0.5) / N); c.globalAlpha = only === null || only === k ? 0.92 : 0.1
      c.fillStyle = CLASSES[k][1]; c.fillRect((i * S) / N, (j * S) / N, S / N - 1, S / N - 1)
    }
    c.restore(); c.lineWidth = 3; c.strokeStyle = '#fff'; c.stroke(path)
  }, [only])
  const move = (e: PointerEvent<HTMLCanvasElement>) => {
    const r = e.currentTarget.getBoundingClientRect(), x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height
    const alpha = ref.current!.getContext('2d')!.getImageData(x * S, y * S, 1, 1).data[3]
    setHover(alpha ? classAt(x, y) : null)
  }
  return (
    <figure className="relative">
      <canvas ref={ref} width={S} height={S * outline.h} onPointerMove={move} onPointerLeave={() => setHover(null)} className="w-full" role="img" aria-label="Illustration of a classified suitability map inside the Ejisu Municipal boundary" />
      <ul className="mt-4 flex flex-wrap gap-x-4 gap-y-1.5 text-[13px] text-green-50">
        {[...CLASSES].map(([l, c], k) => <li key={l}><button className={cn('flex items-center gap-2 rounded py-0.5', (hover === k || only === k) && 'font-semibold underline underline-offset-4')} aria-pressed={only === k} onClick={() => setOnly(only === k ? null : k)}><span className="size-3 rounded-[2px] ring-1 ring-white/50" style={{ background: c }} />{l}</button></li>).reverse()}
      </ul>
      <figcaption className="mt-2 text-xs text-green-100/70">Illustration only. The outline is Ejisu Municipal; the pattern is not an analysis result.</figcaption>
    </figure>
  )
}

const CAPABILITIES = [
  [Map, 'Study areas anywhere in Ghana', 'Pick one of 260 districts, draw a polygon, or upload a boundary file.'],
  [Layers, 'Checked spatial data', 'Every upload is tested for its coordinate system, geometry, coverage and attributes before it can be used.'],
  [Scale, 'Traceable weights', 'Compare criteria in pairs with the Analytic Hierarchy Process and see the consistency ratio as you work.'],
  [ShieldAlert, 'Constraints come first', 'Rivers, reserves, flood zones and homes are ruled out no matter how well a location scores.'],
  [SlidersHorizontal, 'Sensitivity testing', 'Change the weights and see which areas keep their class and which do not.'],
  [FileText, 'Reports and GIS exports', 'Take away a full PDF, or GeoTIFF, GeoJSON and CSV files for other GIS software.'],
] as const
const STEPS = [
  ['Define', 'Create a workspace and set the study area.'], ['Gather', 'Upload roads, rivers, soils, elevation and other layers.'],
  ['Weigh', 'Set thresholds, compare criteria and check consistency.'], ['Analyse', 'Overlay the weighted layers and remove excluded land.'],
  ['Explain', 'Inspect any location, compare candidate areas and report.'],
]

export default function Landing() {
  useTitle('Smarter spatial decisions for sustainable waste management')
  const { user } = useSession(), start = user ? '/app/dashboard' : '/register'
  const h2 = 'text-3xl font-semibold tracking-tight'
  return (
    <div className="bg-surface text-[15px] leading-7">
      <div className="bg-primary text-white">
        <header className="mx-auto flex h-20 max-w-6xl items-center justify-between px-6"><Logo light /><nav className="flex items-center gap-2 sm:gap-5"><a href="#how" className="hidden hover:underline sm:block">How it works</a><a href="#method" className="hidden hover:underline sm:block">Methodology</a>{!user && <Link to="/login" className="px-2 hover:underline">Sign in</Link>}<Link to={start} className={buttonClass({ variant: 'accent' })}>{user ? 'Open Ecosite' : 'Get started'}</Link></nav></header>
        <section className="mx-auto grid max-w-6xl items-center gap-12 px-6 pt-10 pb-20 lg:grid-cols-[1.05fr_1fr]">
          <div><h1 className="text-4xl leading-[1.1] font-semibold tracking-tight sm:text-5xl">Smarter Spatial Decisions for Sustainable Waste Management.</h1>
            <p className="mt-6 max-w-xl text-lg text-green-50/90">Ecosite combines geospatial intelligence and multi-criteria decision analysis to identify and evaluate potentially suitable locations for sustainable municipal solid-waste disposal.</p>
            <div className="mt-8 flex flex-wrap gap-3"><Link to={start} className={buttonClass({ variant: 'accent', size: 'lg' })}>Start an assessment<ArrowRight /></Link><a href="#method" className={buttonClass({ variant: 'ghost', size: 'lg', className: 'border border-white/30 hover:bg-white/10' })}>Read the methodology</a></div></div>
          <HeroMap />
        </section>
      </div>
      <section className="mx-auto grid max-w-6xl gap-10 px-6 py-20 lg:grid-cols-2">
        <div><h2 className={h2}>A poorly placed disposal site is hard to undo</h2><p className="mt-4 text-muted">Leachate can reach streams and groundwater. Smoke, odour and pests reach nearby homes. Yet the evidence needed to choose well sits in separate maps, held by separate institutions, at different scales.</p></div>
        <div><h2 className={h2}>One place to weigh the evidence</h2><p className="mt-4 text-muted">Ecosite brings those layers onto one grid, applies weights your team can defend, removes land that must not be used, and shows the reasoning behind every cell on the map.</p></div>
      </section>
      <section className="border-y border-line bg-canvas"><div className="mx-auto max-w-6xl px-6 py-20"><h2 className={h2}>What you can do</h2>
        <div className="mt-10 grid gap-x-10 gap-y-9 sm:grid-cols-2 lg:grid-cols-3">{CAPABILITIES.map(([Icon, t, d]) => <div key={t}><Icon className="size-5 text-secondary" /><h3 className="mt-3 font-semibold">{t}</h3><p className="mt-1 text-muted">{d}</p></div>)}</div></div></section>
      <section id="how" className="mx-auto max-w-6xl px-6 py-20"><h2 className={h2}>How it works</h2>
        <ol className="mt-10 grid gap-8 sm:grid-cols-2 lg:grid-cols-5">{STEPS.map(([t, d], i) => <li key={t} className="border-t-2 border-secondary pt-4"><span className="text-muted tabular-nums">{i + 1}</span><h3 className="font-semibold">{t}</h3><p className="mt-1 text-muted">{d}</p></li>)}</ol></section>
      <section id="method" className="border-y border-line bg-canvas"><div className="mx-auto grid max-w-6xl gap-12 px-6 py-20 lg:grid-cols-2">
        <div><h2 className={h2}>Methodology</h2><p className="mt-4 text-muted">Criterion weights come from the Analytic Hierarchy Process (Saaty, 1980). Each layer is converted to a common score from 1 to 5, then combined by weighted linear combination. Exclusion rules are applied last and always take precedence.</p><p className="mt-4 text-muted">Default thresholds are illustrative. Ecosite marks them as such until you record the regulation, publication or expert that supports your own values.</p></div>
        <dl className="divide-y divide-line rounded-lg border border-line bg-surface">{[['Suitability score', 'S = Σ (wᵢ × xᵢ)', 'Weight times score, summed over all criteria'], ['Consistency index', 'CI = (λmax − n) / (n − 1)', 'How far the judgments are from perfect agreement'], ['Consistency ratio', 'CR = CI / RI', 'Judgments should be revised at 0.10 or above']].map(([t, f, d]) => <div key={t} className="px-6 py-5"><dt className="text-[13px] text-muted">{t}</dt><dd className="mt-1 text-xl font-medium">{f}</dd><dd className="text-[13px] text-muted">{d}</dd></div>)}</dl></div></section>
      <section className="mx-auto max-w-6xl px-6 py-20"><h2 className={h2}>What better siting protects</h2><div className="mt-8 grid gap-8 sm:grid-cols-3">{([[Droplets, 'Water', 'Keeps waste away from rivers, floodplains and vulnerable aquifers.'], [Trees, 'Land and habitats', 'Leaves forest reserves and other protected land out of consideration.'], [Users, 'Communities', 'Accounts for the distance to homes and the number of people nearby.']] as const).map(([Icon, t, d]) => <div key={t}><Icon className="size-5 text-secondary" /><h3 className="mt-3 font-semibold">{t}</h3><p className="mt-1 text-muted">{d}</p></div>)}</div></section>
      <section className="bg-tint"><div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-6 px-6 py-14"><div><h2 className={h2}>Try the full workflow</h2><p className="mt-2 text-muted">The demonstration workspace uses a real district boundary and clearly labelled synthetic data.</p></div><Link to={start} className={buttonClass({ size: 'lg' })}>{user ? 'Open Ecosite' : 'Create an account'}<ArrowRight /></Link></div></section>
      <footer className="bg-ink text-green-50/80"><div className="mx-auto grid max-w-6xl gap-8 px-6 py-12 text-[13px] leading-6 md:grid-cols-[1fr_1.6fr]"><div><Logo light /><p className="mt-3">GIS and multi-criteria decision support for Ghana.</p></div><div><p>Suitability assessments are preliminary planning outputs. They do not constitute regulatory approval or permission to construct a disposal facility.</p><p className="mt-3">District boundaries: geoBoundaries, USAID Ghana HPNO and Ghana Statistical Service (CC BY 4.0). Region names: OpenStreetMap contributors (CC BY-SA 2.0).</p></div></div></footer>
    </div>
  )
}
