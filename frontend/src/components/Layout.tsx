import { useQuery } from '@tanstack/react-query'
import { BarChart3, Database, FileText, FolderKanban, LayoutDashboard, LogOut, Map, Menu, PlayCircle, Scale, Settings, ShieldCheck, SlidersHorizontal, X } from 'lucide-react'
import { Suspense, useState } from 'react'
import { Link, Navigate, NavLink, Outlet, useLocation } from 'react-router-dom'
import { api } from '@/lib/api'
import { useSession } from '@/lib/session'
import { cn } from '@/lib/utils'
import { Alert, Button, DemoBadge, Loading } from './ui'

const NAV = [
  { group: 'Overview', items: [{ to: 'dashboard', label: 'Dashboard', icon: LayoutDashboard }, { to: 'map', label: 'GIS explorer', icon: Map }] },
  { group: 'Prepare', items: [{ to: 'workspaces', label: 'Workspaces', icon: FolderKanban }, { to: 'datasets', label: 'Datasets', icon: Database }, { to: 'criteria', label: 'Criteria', icon: SlidersHorizontal }, { to: 'mcda', label: 'AHP weighting', icon: Scale }] },
  { group: 'Assess', items: [{ to: 'analysis', label: 'Run analysis', icon: PlayCircle }, { to: 'results', label: 'Results', icon: BarChart3 }, { to: 'reports', label: 'Reports', icon: FileText }] },
]
const SETTINGS = { to: 'settings', label: 'Settings', icon: Settings }, ADMIN = { to: 'admin', label: 'Administration', icon: ShieldCheck }

/** Contour rings around a chosen point. */
export function Logo({ light }: { light?: boolean }) {
  return <span className={cn('flex items-center gap-2.5', light ? 'text-white' : 'text-primary')}>
    <svg viewBox="4 4 24 24" className="size-8" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" aria-hidden><path d="M15.200 5.200c5-.9 10.300 1.500 11.500 6.600 1.200 4.900-.4 11.200-5.300 13.700-4.700 2.400-11.300 1.200-14.300-3.100-2.900-4.200-1.900-9.700.9-13.200 1.800-2.300 4.300-3.500 7.200-4z" /><path d="M16.400 10c3-.3 5.400 1.300 5.900 4 .5 2.800-.6 5.900-3.300 7.100-2.800 1.200-6.200.3-7.500-2.300-1.300-2.500-.6-5.200 1-7 1-1.100 2.400-1.700 3.900-1.800z" /><circle cx="17" cy="15.600" r="2.300" fill="currentColor" stroke="none" /></svg>
    <span className="text-xl font-bold tracking-tight wide">Ecosite</span></span>
}

export default function Layout() {
  const { user, loading, signOut, workspaces, workspaceId, setWorkspaceId } = useSession()
  const location = useLocation(), [open, setOpen] = useState(false)
  const settings = useQuery({ queryKey: ['settings'], queryFn: () => api.get<{ notice: string }>('/settings'), enabled: !!user })
  if (loading) return <Loading />
  if (!user) return <Navigate to="/login" state={{ from: location.pathname }} replace />
  const current = workspaces.find((w) => w.id === workspaceId)
  const item = ({ to, label, icon: Icon }: typeof SETTINGS) => <NavLink key={to} to={`/app/${to}`} onClick={() => setOpen(false)} className={({ isActive }) => cn('flex items-center gap-3 rounded-lg px-3 py-2 font-medium text-ink/75 transition-colors', isActive ? 'bg-primary font-semibold text-white' : 'hover:bg-ink/5 hover:text-ink')}><Icon className="size-[18px]" strokeWidth={1.8} />{label}</NavLink>
  return (
    <div className="flex min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:z-50 focus:bg-surface focus:p-3">Skip to content</a>
      {open && <div className="fixed inset-0 z-30 bg-deep/45 lg:hidden" onClick={() => setOpen(false)} />}
      <aside className={cn('fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r border-line bg-canvas transition-[translate,visibility] max-lg:invisible lg:sticky lg:top-0 lg:h-screen lg:translate-x-0', open ? 'max-lg:visible' : '-translate-x-full')}>
        <div className="flex h-18 shrink-0 items-center justify-between px-5"><Link to="/app/dashboard"><Logo /></Link><button className="rounded-lg p-1.5 hover:bg-ink/5 lg:hidden" aria-label="Close menu" onClick={() => setOpen(false)}><X className="size-5" /></button></div>
        <div className="space-y-2 px-3 pb-2">
          <label htmlFor="workspace" className="sr-only">Workspace</label>
          <select id="workspace" className="h-11 w-full truncate rounded-xl border border-ink/15 bg-surface px-3 font-semibold hover:border-ink/40" value={workspaceId ?? ''} onChange={(e) => setWorkspaceId(e.target.value)} disabled={!workspaces.length}>
            {!workspaces.length && <option value="">No workspace yet</option>}{workspaces.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
          </select>
          {current && (current.is_demo || !current.can_edit) && <div className="flex flex-wrap items-center gap-2 px-1">{current.is_demo && <DemoBadge />}{!current.can_edit && <span className="text-xs text-muted">View only</span>}</div>}
        </div>
        <nav aria-label="Main" className="flex flex-1 flex-col gap-0.5 overflow-y-auto px-3 pt-1 pb-3">
          {NAV.map(({ group, items }) => <div key={group} className="space-y-0.5"><p className="px-3 pt-4 pb-1 text-xs text-muted">{group}</p>{items.map(item)}</div>)}
          <div className="mt-auto space-y-0.5 pt-4">{user.role === 'admin' && item(ADMIN)}{item(SETTINGS)}</div>
        </nav>
        <div className="flex items-center gap-3 border-t border-line px-4 py-3.5"><span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-full bg-primary/10 font-bold text-primary">{user.full_name.trim().charAt(0).toUpperCase()}</span><div className="min-w-0 flex-1"><p className="truncate font-semibold">{user.full_name}</p><p className="text-xs text-muted capitalize">{user.role === 'admin' ? 'Administrator' : user.role}</p></div><button aria-label="Sign out" title="Sign out" className="rounded-lg p-2 text-muted hover:bg-ink/5 hover:text-ink" onClick={signOut}><LogOut className="size-4" /></button></div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-2 border-b border-line bg-canvas px-3 lg:hidden">
          <Button variant="ghost" size="icon" aria-label="Open menu" onClick={() => setOpen(true)}><Menu /></Button><Link to="/app/dashboard"><Logo /></Link>{current?.is_demo && <span className="ml-auto"><DemoBadge /></span>}
        </header>
        {settings.data?.notice && <div className="px-4 pt-4 lg:px-10"><Alert>{settings.data.notice}</Alert></div>}
        <main id="main" className="mx-auto w-full max-w-[1560px] min-w-0 flex-1 px-4 py-6 lg:px-10 lg:py-9"><Suspense fallback={<Loading />}><Outlet key={location.pathname.split('/')[2]} /></Suspense></main>
        <footer className="px-4 py-4 text-xs text-muted lg:px-10">Suitability results are preliminary planning outputs. They are not regulatory approval or permission to construct a disposal facility.</footer>
      </div>
    </div>
  )
}
