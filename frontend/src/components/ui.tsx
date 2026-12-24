/** Shared controls, in the style of shadcn/ui: Radix behaviour with Tailwind styling. */
import { cva, type VariantProps } from 'class-variance-authority'
import { AlertTriangle, CheckCircle2, FlaskConical, Info, Loader2, X, XCircle } from 'lucide-react'
import { Dialog as RDialog } from 'radix-ui'
import { cloneElement, useEffect, useId, useState, type ComponentProps, type ReactElement, type ReactNode } from 'react'
import { cn } from '@/lib/utils'

const button = cva('inline-flex items-center justify-center gap-2 rounded-lg font-semibold whitespace-nowrap transition-colors disabled:cursor-not-allowed disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0', {
  variants: {
    variant: {
      primary: 'bg-primary text-white hover:bg-deep', outline: 'border border-ink/20 bg-surface hover:border-ink/40 hover:bg-tint',
      ghost: 'hover:bg-tint', danger: 'border border-danger/30 bg-surface text-danger hover:bg-danger/5', accent: 'bg-accent text-ink hover:bg-[#d3f277]',
    },
    size: { md: 'h-10 px-4', sm: 'h-8 px-3 text-[13px]', lg: 'h-12 px-6 text-[15px]', icon: 'size-8' },
  }, defaultVariants: { variant: 'primary', size: 'md' },
})
export const buttonClass = button
export function Button({ variant, size, busy, className, children, disabled, type = 'button', ...p }: ComponentProps<'button'> & VariantProps<typeof button> & { busy?: boolean }) {
  return <button type={type} className={cn(button({ variant, size }), className)} disabled={disabled || busy} {...p}>{busy && <Loader2 className="animate-spin" />}{children}</button>
}

const field = 'w-full rounded-lg border border-ink/20 bg-surface px-3 text-sm transition-colors hover:border-ink/40 placeholder:text-muted/70 disabled:bg-tint disabled:text-muted'
export const Input = ({ className, ...p }: ComponentProps<'input'>) => <input className={cn(field, 'h-10', className)} {...p} />
export const Textarea = ({ className, ...p }: ComponentProps<'textarea'>) => <textarea className={cn(field, 'min-h-20 py-2', className)} {...p} />
export const Select = ({ className, ...p }: ComponentProps<'select'>) => <select className={cn(field, 'h-10', className)} {...p} />
/** Links the label and hint to a single control. */
export function Field({ label, hint, children, className }: { label: string; hint?: ReactNode; children: ReactElement<{ id?: string; 'aria-describedby'?: string }>; className?: string }) {
  const id = useId()
  return <div className={className}><label htmlFor={id} className="mb-1.5 block text-[13px] font-semibold">{label}</label>{cloneElement(children, { id, 'aria-describedby': hint ? `${id}-hint` : undefined })}{hint && <p id={`${id}-hint`} className="mt-1 text-xs text-muted">{hint}</p>}</div>
}
export function Check({ label, hint, ...p }: Omit<ComponentProps<'input'>, 'type'> & { label: ReactNode; hint?: ReactNode }) {
  return <label className="flex items-start gap-2.5"><input type="checkbox" className="mt-0.5 size-4 shrink-0" {...p} /><span>{label}{hint && <span className="block text-xs text-muted">{hint}</span>}</span></label>
}

export const Card = ({ className, ...p }: ComponentProps<'section'>) => <section className={cn('min-w-0 rounded-2xl border border-line bg-surface', className)} {...p} />
export function CardHeader({ title, description, action }: { title: ReactNode; description?: ReactNode; action?: ReactNode }) {
  return <header className="card-head flex flex-wrap items-start justify-between gap-3 px-5 pt-5 pb-3"><div className="min-w-0 flex-1 basis-48"><h2 className="text-base leading-snug font-semibold tracking-tight">{title}</h2>{description && <p className="mt-0.5 text-[13px] text-muted">{description}</p>}</div>{action}</header>
}
export function PageHeader({ title, description, actions }: { title: ReactNode; description?: ReactNode; actions?: ReactNode }) {
  return <div className="mb-8 flex flex-wrap items-end justify-between gap-4"><div className="min-w-0"><h1 className="text-3xl leading-tight font-bold tracking-tight">{title}</h1>{description && <p className="mt-1.5 max-w-3xl text-[15px] text-muted">{description}</p>}</div>{actions && <div className="flex flex-wrap gap-2">{actions}</div>}</div>
}

const tones = { neutral: 'bg-tint text-ink/80', green: 'bg-[#dcefe2] text-[#0f4a2c]', amber: 'bg-[#fbeabf] text-[#5c3d00]', red: 'bg-[#fbded5] text-[#86230f]', blue: 'bg-[#dbeaf3] text-[#153f5c]' }
export const Badge = ({ tone = 'neutral', className, ...p }: ComponentProps<'span'> & { tone?: keyof typeof tones }) => <span className={cn('inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-semibold whitespace-nowrap', tones[tone], className)} {...p} />
export const DemoBadge = () => <Badge tone="amber"><FlaskConical className="size-3" />DEMONSTRATION DATA</Badge>
const statusTone = { ready: 'green', completed: 'green', invalid: 'red', failed: 'red', draft: 'neutral', uploaded: 'neutral', pending: 'amber', preparing: 'blue', processing: 'blue' } as const
export const StatusBadge = ({ status }: { status: keyof typeof statusTone }) => <Badge tone={statusTone[status]} className="capitalize">{status}</Badge>

const notes = { info: [Info, 'bg-[#e4eef4] text-[#153f5c]'], warning: [AlertTriangle, 'bg-[#fdf1d0] text-[#5c3d00]'], error: [XCircle, 'bg-[#fbe5de] text-[#86230f]'], success: [CheckCircle2, 'bg-[#dcefe2] text-[#0f4a2c]'] } as const
export function Alert({ tone = 'info', children, className }: { tone?: keyof typeof notes; children: ReactNode; className?: string }) {
  const [Icon, style] = notes[tone]
  return <div role={tone === 'error' ? 'alert' : 'status'} className={cn('flex gap-2.5 rounded-xl px-4 py-3 text-[13px] leading-5', style, className)}><Icon className="mt-0.5 size-4 shrink-0" /><div className="min-w-0 flex-1">{children}</div></div>
}
export const Loading = ({ label = 'Loading' }: { label?: string }) => <div role="status" className="flex items-center justify-center gap-2 py-16 text-muted"><Loader2 className="size-4 animate-spin" />{label}</div>
export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="px-6 py-14 text-center"><p className="text-base font-semibold">{title}</p>{children && <p className="mx-auto mt-1 max-w-md text-muted">{children}</p>}{action && <div className="mt-4 flex justify-center gap-2">{action}</div>}</div>
}
export const Progress = ({ value }: { value: number }) => <div role="progressbar" aria-valuenow={value} aria-valuemin={0} aria-valuemax={100} className="h-2 overflow-hidden rounded-full bg-tint"><div className="h-full rounded-full bg-primary transition-[width] duration-500" style={{ width: `${value}%` }} /></div>

export function Dialog({ open, onClose, title, description, children, footer, wide }: { open: boolean; onClose: () => void; title: string; description?: string; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  return (
    <RDialog.Root open={open} onOpenChange={(o) => !o && onClose()}>
      <RDialog.Portal>
        <RDialog.Overlay className="fixed inset-0 z-50 bg-deep/45" />
        <RDialog.Content aria-describedby={undefined} className={cn('fixed top-1/2 left-1/2 z-50 flex max-h-[90vh] w-[calc(100vw-2rem)] -translate-x-1/2 -translate-y-1/2 flex-col rounded-2xl bg-surface shadow-2xl', wide ? 'max-w-3xl' : 'max-w-lg')}>
          <header className="flex items-start justify-between gap-4 px-6 pt-5 pb-3"><div><RDialog.Title className="text-lg font-semibold tracking-tight">{title}</RDialog.Title>{description && <p className="mt-0.5 text-[13px] text-muted">{description}</p>}</div><RDialog.Close aria-label="Close" className={button({ variant: 'ghost', size: 'icon' })}><X /></RDialog.Close></header>
          <div className="overflow-y-auto px-6 pt-1 pb-5">{children}</div>
          {footer && <footer className="flex justify-end gap-2 border-t border-line px-6 py-4">{footer}</footer>}
        </RDialog.Content>
      </RDialog.Portal>
    </RDialog.Root>
  )
}

/** A button that asks before a permanent action. */
export function ConfirmButton({ title, message, confirm = 'Delete', onConfirm, children, ...p }: { title: string; message: string; confirm?: string; onConfirm: () => Promise<unknown> } & ComponentProps<typeof Button>) {
  const [open, setOpen] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState('')
  const go = async () => { setBusy(true); setError(''); try { await onConfirm(); setOpen(false) } catch (e) { setError((e as Error).message) } finally { setBusy(false) } }
  return <>
    <Button variant="danger" size="sm" {...p} onClick={() => setOpen(true)}>{children}</Button>
    <Dialog open={open} onClose={() => setOpen(false)} title={title} footer={<><Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button><Button className="bg-danger hover:bg-[#8f2413]" busy={busy} onClick={go}>{confirm}</Button></>}><p>{message}</p>{error && <Alert tone="error" className="mt-3">{error}</Alert>}</Dialog>
  </>
}

export function useTitle(title: string) { useEffect(() => { document.title = `${title} | Ecosite` }, [title]) }
