import { useQuery } from '@tanstack/react-query'
import { BarChart3, Database, FileText, FolderKanban, LayoutDashboard, LogOut, Map, Menu, PlayCircle, Scale, Settings, ShieldCheck, SlidersHorizontal, X } from 'lucide-react'
import { Suspense, useState } from 'react'
import { Link, Navigate, NavLink, Outlet, useLocation } from 'react-router-dom'
import { api } from '@/lib/api'
import { useSession } from '@/lib/session'
import { cn } from '@/lib/utils'
import { Alert, Button, DemoBadge, Loading } from './ui'

const NAV = [
  { to: 'dashboard', label: 'Dashboard', icon: LayoutDashboard }, { to: 'workspaces', label: 'Workspaces', icon: FolderKanban },
  { to: 'map', label: 'GIS explorer', icon: Map }, { to: 'datasets', label: 'Datasets', icon: Database },
  { to: 'criteria', label: 'Criteria', icon: SlidersHorizontal }, { to: 'mcda', label: 'AHP weighting', icon: Scale },
  { to: 'analysis', label: 'Run analysis', icon: PlayCircle }, { to: 'results', label: 'Results', icon: BarChart3 },
  { to: 'reports', label: 'Reports', icon: FileText }, { to: 'settings', label: 'Settings', icon: Settings },
]

export function Logo({ light }: { light?: boolean }) {
  return <span className="flex items-center gap-2.5"><img src="/favicon.svg" alt="" className="size-8" /><span className={cn('text-lg font-semibold tracking-tight', light && 'text-white')}>Ecosite</span></span>
}

export default function Layout() {
  const { user, loading, signOut, workspaces, workspaceId, setWorkspaceId } = useSession()
  const location = useLocation(), [open, setOpen] = useState(false)
  const settings = useQuery({ queryKey: ['settings'], queryFn: () => api.get<{ notice: string }>('/settings'), enabled: !!user })
  if (loading) return <Loading />
  if (!user) return <Navigate to="/login" state={{ from: location.pathname }} replace />
  const current = workspaces.find((w) => w.id === workspaceId)
  const items = user.role === 'admin' ? [...NAV, { to: 'admin', label: 'Administration', icon: ShieldCheck }] : NAV
  return (
    <div className="flex min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:z-50 focus:bg-surface focus:p-3">Skip to content</a>
      {open && <div className="fixed inset-0 z-30 bg-ink/40 lg:hidden" onClick={() => setOpen(false)} />}
      <aside className={cn('fixed inset-y-0 left-0 z-40 flex w-60 flex-col bg-primary text-white transition-transform lg:sticky lg:top-0 lg:h-screen lg:translate-x-0', !open && '-translate-x-full')}>
        <div className="flex h-16 items-center justify-between px-5"><Link to="/app/dashboard"><Logo light /></Link><button className="lg:hidden" aria-label="Close menu" onClick={() => setOpen(false)}><X className="size-5" /></button></div>
        <nav aria-label="Main" className="flex-1 space-y-0.5 overflow-y-auto px-3 py-2">
          {items.map(({ to, label, icon: Icon }) => <NavLink key={to} to={`/app/${to}`} onClick={() => setOpen(false)} className={({ isActive }) => cn('flex items-center gap-3 rounded-md px-3 py-2 text-green-50/80 hover:bg-white/10 hover:text-white', isActive && 'bg-white/15 font-medium text-white shadow-[inset_3px_0_0_var(--color-accent)]')}><Icon className="size-4" />{label}</NavLink>)}
        </nav>
        <div className="flex items-center gap-3 border-t border-white/15 px-5 py-4"><div className="min-w-0 flex-1"><p className="truncate font-medium">{user.full_name}</p><p className="text-xs text-green-100/70 capitalize">{user.role === 'admin' ? 'Administrator' : user.role}</p></div><button aria-label="Sign out" title="Sign out" className="rounded p-2 hover:bg-white/10" onClick={signOut}><LogOut className="size-4" /></button></div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b border-line bg-surface px-4 lg:px-8">
          <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open menu" onClick={() => setOpen(true)}><Menu /></Button>
          <label htmlFor="workspace" className="hidden text-muted sm:block">Workspace</label>
          <select id="workspace" className="h-9 max-w-md min-w-0 flex-1 truncate rounded-md border border-line bg-surface px-3 font-medium" value={workspaceId ?? ''} onChange={(e) => setWorkspaceId(e.target.value)} disabled={!workspaces.length}>
            {!workspaces.length && <option value="">No workspace yet</option>}{workspaces.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
          </select>
          {current?.is_demo && <span className="hidden sm:block"><DemoBadge /></span>}
          {current && !current.can_edit && <span className="hidden text-xs text-muted sm:block">View only</span>}
        </header>
        {settings.data?.notice && <div className="px-4 pt-4 lg:px-8"><Alert>{settings.data.notice}</Alert></div>}
        <main id="main" className="min-w-0 flex-1 px-4 py-6 lg:px-8 lg:py-8"><Suspense fallback={<Loading />}><Outlet key={location.pathname.split('/')[2]} /></Suspense></main>
        <footer className="border-t border-line px-4 py-3 text-xs text-muted lg:px-8">Suitability results are preliminary planning outputs. They are not regulatory approval or permission to construct a disposal facility.</footer>
      </div>
    </div>
  )
}
