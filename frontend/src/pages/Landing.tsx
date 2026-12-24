import { ArrowRight } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ClassStrip } from '@/components/Classes'
import { Logo } from '@/components/Layout'
import { Contours, DISTRICTS, DistrictMap } from '@/components/Terrain'
import { buttonClass, useTitle } from '@/components/ui'
import { useSession } from '@/lib/session'
import { classColor, CLASS_LABELS, cn, date, num, pct } from '@/lib/utils'

const PROTECTS = [
  ['Water', 'Leachate can reach streams and groundwater, so rivers and their buffers are ruled out.'],
  ['Land and habitats', 'Forest reserves and other protected land never enter the comparison.'],
  ['Communities', 'Smoke, odour and pests travel. Distance to homes and the number of people nearby both count.'],
]
const STEPS = [
  ['Define', 'Create a workspace and set the study area.'], ['Gather', 'Upload roads, rivers, soils, elevation and other layers.'],
  ['Weigh', 'Set thresholds, compare criteria and check consistency.'], ['Analyse', 'Overlay the weighted layers and remove excluded land.'],
  ['Explain', 'Inspect any location, compare candidate areas and report.'],
]
const CAPABILITIES = [
  ['Study areas anywhere in Ghana', 'Pick one of 260 districts, draw a polygon, or upload a boundary file.'],
  ['Checked spatial data', 'Every upload is tested for its coordinate system, geometry, coverage and attributes before it can be used.'],
  ['Traceable weights', 'Compare criteria in pairs with the Analytic Hierarchy Process and see the consistency ratio as you work.'],
  ['Constraints come first', 'A location inside an exclusion zone is out, no matter how well it scores elsewhere.'],
  ['Sensitivity testing', 'Change the weights and see which areas keep their class and which do not.'],
  ['Reports and GIS exports', 'Take away a full PDF, or GeoTIFF, GeoJSON and CSV files for other GIS software.'],
]
const FORMULAS = [
  ['Suitability score', 'S = Σ (wᵢ × xᵢ)', 'Weight times score, summed over all criteria'],
  ['Consistency index', 'CI = (λmax − n) / (n − 1)', 'How far the judgments are from perfect agreement'],
  ['Consistency ratio', 'CR = CI / RI', 'Judgments should be revised at 0.10 or above'],
]
const wrap = 'mx-auto max-w-7xl px-5 sm:px-8', h2 = 'text-3xl leading-[1.08] font-bold tracking-tight wide sm:text-[2.6rem]'

export default function Landing() {
  useTitle('Smarter spatial decisions for sustainable waste management')
  const { user } = useSession(), start = user ? '/app/dashboard' : '/register', [hover, setHover] = useState<number | null>(null), [only, setOnly] = useState<number | null>(null), [shown, setShown] = useState(DISTRICTS[0])
  return (
    <div className="overflow-x-clip bg-canvas text-base leading-7">
      <header className={cn(wrap, 'relative z-10 flex h-20 items-center justify-between')}><Logo /><nav aria-label="Site" className="flex items-center gap-1 text-[15px] font-medium sm:gap-2"><a href="#how" className="hidden rounded-lg px-3 py-1.5 hover:bg-ink/5 md:block">How it works</a><a href="#method" className="hidden rounded-lg px-3 py-1.5 hover:bg-ink/5 md:block">Methodology</a>{!user && <Link to="/login" className="rounded-lg px-3 py-1.5 whitespace-nowrap hover:bg-ink/5">Sign in</Link>}<Link to={start} className={buttonClass()}>{user ? 'Open Ecosite' : 'Get started'}</Link></nav></header>

      <section className={cn(wrap, 'grid items-center gap-x-10 gap-y-8 pt-6 pb-20 lg:grid-cols-[1.08fr_1fr] lg:pt-2')}>
        <div>
          <h1 className="text-[2.6rem] display sm:text-6xl xl:text-[4rem]">Smarter spatial decisions for sustainable waste management</h1>
          <p className="mt-6 max-w-xl text-lg text-muted">Ecosite combines geospatial data and multi-criteria decision analysis to find and evaluate potentially suitable land for municipal solid-waste disposal in Ghana.</p>
          <div className="mt-8 flex flex-wrap gap-3"><Link to={start} className={buttonClass({ size: 'lg' })}>Start an assessment<ArrowRight /></Link><a href="#method" className={buttonClass({ variant: 'outline', size: 'lg', className: 'bg-transparent' })}>Read the methodology</a></div>
        </div>
        <figure className="flex aspect-[5/6] items-center lg:-my-6 lg:-mr-10 lg:row-span-2">
          <DistrictMap key={shown.slug} district={shown} only={only} onHover={setHover} className="w-full" />
        </figure>
        <div className="max-w-xl">
          <div role="group" aria-label="Example district" className="mb-4 inline-flex rounded-xl bg-ink/6 p-1">{DISTRICTS.map((d) => <button key={d.slug} aria-pressed={shown === d} onClick={() => { setShown(d); setHover(null) }} className={cn('rounded-lg px-3.5 py-1.5 text-sm font-medium transition-colors', shown === d ? 'bg-surface text-ink shadow-sm' : 'text-muted hover:text-ink')}>{d.name}</button>)}</div>
          <p className="text-[15px] font-semibold">{num(shown.area_km2, 0)} km² assessed, {num(shown.classes[0].km2, 0)} km² highly suitable</p>
          <ClassStrip s={shown} className="mt-3 h-3.5" />
          <ul className="mt-3 grid gap-x-6 sm:grid-cols-2">{shown.classes.map((c) => <li key={c.code}><button className={cn('-mx-2 flex w-[calc(100%+1rem)] items-center gap-2.5 rounded-lg px-2 py-1 text-left text-sm transition-colors hover:bg-ink/5', (hover === c.code || only === c.code) && 'bg-ink/8 font-semibold')} aria-pressed={only === c.code} onClick={() => setOnly(only === c.code ? null : c.code)}><span className="size-3 shrink-0 rounded-[3px]" style={{ background: classColor(c.code) }} />{CLASS_LABELS[c.code]}<span className="ml-auto">{pct(c.percent)}</span></button></li>)}</ul>
          <p className="mt-3 text-[13px] leading-5 text-muted">A real Ecosite run on open data with thresholds from a published study, {date(shown.date)}. Preliminary: no field checks, and groundwater and geology were not assessed.</p>
        </div>
      </section>

      <section className="border-y border-line bg-surface"><div className={cn(wrap, 'grid gap-x-16 gap-y-10 py-20 lg:grid-cols-[1.08fr_1fr] lg:py-28')}>
        <div><h2 className={h2}>A poorly placed disposal site is hard to undo</h2><p className="mt-6 max-w-lg text-lg text-muted">The evidence needed to choose well sits in separate maps, held by separate institutions, at different scales. Ecosite brings those layers onto one grid, applies weights your team can defend, and shows the reasoning behind every cell.</p></div>
        <dl className="divide-y divide-line border-y border-line">{PROTECTS.map(([t, d]) => <div key={t} className="py-5"><dt className="text-lg font-semibold">{t}</dt><dd className="mt-1 text-muted">{d}</dd></div>)}</dl>
      </div></section>

      <section id="how" className={cn(wrap, 'py-20 lg:py-28')}><h2 className={h2}>From raw layers to a defensible shortlist</h2>
        <ol className="mt-12 grid gap-x-6 gap-y-10 sm:grid-cols-2 lg:grid-cols-5">{STEPS.map(([t, d], i) => <li key={t} className="border-t-2 border-ink pt-4"><span className="text-5xl display text-primary">{i + 1}</span><h3 className="mt-5 text-lg font-semibold">{t}</h3><p className="mt-1 text-[15px] leading-6 text-muted">{d}</p></li>)}</ol></section>

      <section id="method" className="relative overflow-hidden bg-primary text-white"><Contours className="absolute inset-0 size-full text-accent/30 [mask-image:linear-gradient(90deg,#000,transparent_60%)]" />
        <div className={cn(wrap, 'relative grid gap-x-16 gap-y-12 py-20 lg:grid-cols-[1fr_1.08fr] lg:py-28')}>
          <div><h2 className={h2}>A published method, open to checking</h2><p className="mt-6 max-w-lg text-lg text-white/85">Criterion weights come from the Analytic Hierarchy Process (Saaty, 1980). Each layer is converted to a common score from 1 to 5, then combined by weighted linear combination. Exclusion rules are applied last and always take precedence.</p><p className="mt-4 max-w-lg text-white/85">Most default thresholds come from a published Ghanaian study and World Bank guidance, and each one names its source. The rest are marked illustrative until you record the regulation, publication or expert behind your own values.</p></div>
          <dl className="divide-y divide-white/20 self-center border-y border-white/20">{FORMULAS.map(([t, f, d]) => <div key={t} className="py-6"><dt className="text-[15px] text-white/80">{t}</dt><dd className="mt-1 text-2xl font-semibold tracking-tight wide sm:text-3xl">{f}</dd><dd className="mt-1 text-[15px] text-white/80">{d}</dd></div>)}</dl>
        </div></section>

      <section className={cn(wrap, 'grid gap-x-16 gap-y-10 py-20 lg:grid-cols-[1fr_1.6fr] lg:py-28')}><h2 className={cn(h2, 'self-start lg:sticky lg:top-10')}>What you can do</h2>
        <dl className="divide-y divide-line border-y border-line">{CAPABILITIES.map(([t, d]) => <div key={t} className="grid gap-x-8 gap-y-1 py-5 sm:grid-cols-[1fr_1.5fr]"><dt className="text-lg leading-7 font-semibold">{t}</dt><dd className="text-muted">{d}</dd></div>)}</dl></section>

      <section className={cn(wrap, 'pb-20 lg:pb-28')}><div className="flex flex-wrap items-center justify-between gap-8 rounded-3xl bg-accent px-7 py-12 sm:px-12"><div className="max-w-xl"><h2 className={h2}>Try the full workflow</h2><p className="mt-3 text-ink/80">The demonstration workspace uses a real district boundary and clearly labelled synthetic data.</p></div><Link to={start} className={buttonClass({ size: 'lg' })}>{user ? 'Open Ecosite' : 'Create an account'}<ArrowRight /></Link></div></section>

      <footer className="border-t border-line"><div className={cn(wrap, 'grid gap-8 py-12 text-[13px] leading-6 text-muted md:grid-cols-[1fr_1.8fr]')}><div><Logo /><p className="mt-3">GIS and multi-criteria decision support for Ghana.</p></div><div className="space-y-3"><p>Suitability assessments are preliminary planning outputs. They do not constitute regulatory approval or permission to construct a disposal facility.</p>
        <p>District boundaries: geoBoundaries, USAID Ghana HPNO and Ghana Statistical Service (CC BY 4.0). Region names, rivers and roads: © OpenStreetMap contributors (ODbL 1.0).</p><p>Contour lines and slope: Copernicus DEM GLO-30, © DLR e.V. 2010–2014 and © Airbus Defence and Space GmbH 2014–2018, provided under Copernicus by the European Union and ESA; all rights reserved. Land cover and settlements: © ESA WorldCover project 2021, contains modified Copernicus Sentinel data (2021) processed by the ESA WorldCover consortium (CC BY 4.0). Population: WorldPop (CC BY 4.0). River floods and surface water: European Commission Joint Research Centre and Google.</p></div></div></footer>
    </div>
  )
}
