import { useEffect, useRef, useState, type PointerEvent } from 'react'
import ejisu from '@/lib/districts/ejisu.json'
import sunyani from '@/lib/districts/sunyani.json'
import { classColor, CLASS_LABELS, cn } from '@/lib/utils'

export const DISTRICTS = [ejisu, sunyani]

/** Real 20 m contour lines around Ejisu Municipal, used as the site's background drawing. */
export const Contours = ({ className }: { className?: string }) => (
  <svg viewBox={`0 0 ${ejisu.width} ${ejisu.height}`} preserveAspectRatio="xMidYMid slice" aria-hidden className={cn('pointer-events-none', className)} fill="none" stroke="currentColor">
    <path d={ejisu.minor} strokeWidth=".8" opacity=".55" vectorEffect="non-scaling-stroke" /><path d={ejisu.major} strokeWidth="1.4" vectorEffect="non-scaling-stroke" />
  </svg>
)

/** A completed analysis, drawn from its class raster. `only` keeps one class and fades the others. */
export function DistrictMap({ district, only, onHover, className }: { district: (typeof DISTRICTS)[number]; only: number | null; onHover?: (code: number | null) => void; className?: string }) {
  const { width: W, height: H, image: [ix, iy, iw, ih], slug } = district
  const canvas = useRef<HTMLCanvasElement>(null), [cells, setCells] = useState<{ w: number; h: number; codes: Uint8Array } | null>(null)
  useEffect(() => {
    const img = new Image()
    img.onload = () => {
      const c = Object.assign(document.createElement('canvas'), { width: img.width, height: img.height }), g = c.getContext('2d')!
      g.drawImage(img, 0, 0)
      const d = g.getImageData(0, 0, img.width, img.height).data, codes = new Uint8Array(img.width * img.height)
      for (let i = 0; i < codes.length; i++) codes[i] = d[i * 4] > 200 ? 255 : Math.round(d[i * 4] / 40)
      setCells({ w: img.width, h: img.height, codes })
    }
    img.src = `/${slug}-classes.png`
    return () => { img.onload = null }
  }, [slug])
  useEffect(() => {
    if (!cells || !canvas.current) return
    const g = canvas.current.getContext('2d')!, out = g.createImageData(cells.w, cells.h)
    const rgb = [0, 1, 2, 3, 4].map((k) => { const v = parseInt(classColor(k).slice(1), 16); return [v >> 16, (v >> 8) & 255, v & 255] })
    cells.codes.forEach((k, i) => { if (k !== 255) out.data.set([...rgb[k], only === null || only === k ? 255 : 38], i * 4) })
    g.putImageData(out, 0, 0)
  }, [cells, only])
  const move = (e: PointerEvent<HTMLCanvasElement>) => {
    if (!cells) return
    const r = e.currentTarget.getBoundingClientRect(), x = Math.floor(((e.clientX - r.left) / r.width) * cells.w), y = Math.floor(((e.clientY - r.top) / r.height) * cells.h)
    const k = cells.codes[y * cells.w + x]
    onHover?.(k === undefined || k === 255 ? null : k)
  }
  const at = (v: number, of: number) => `${(100 * v) / of}%`
  return (
    <div className={cn('relative', className)} style={{ aspectRatio: `${W}/${H}` }} role="img" aria-label={`Suitability map of ${district.name}. ${district.classes.map((c) => `${CLASS_LABELS[c.code]}: ${c.percent.toFixed(1)}%`).join(', ')}.`}>
      <canvas ref={canvas} width={cells?.w ?? 1} height={cells?.h ?? 1} onPointerMove={move} onPointerLeave={() => onHover?.(null)} className={cn('absolute transition-opacity duration-700', !cells && 'opacity-0')} style={{ left: at(ix, W), top: at(iy, H), width: at(iw, W), height: at(ih, H) }} />
      <svg viewBox={`0 0 ${W} ${H}`} className="pointer-events-none absolute inset-0 size-full text-primary" fill="none" stroke="currentColor" aria-hidden>
        <g className="[mask-image:radial-gradient(closest-side,#000_72%,transparent)]"><path d={district.minor} strokeWidth="1" opacity=".22" /><path d={district.major} strokeWidth="1.6" opacity=".4" /></g>
        <path d={district.outline} stroke="var(--color-ink)" strokeWidth="2.6" strokeLinejoin="round" />
      </svg>
    </div>
  )
}
