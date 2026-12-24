import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, token } from './api'
import type { User, Workspace, WorkspaceDetail } from './types'

interface Session {
  user: User | null; loading: boolean; signIn: (t: string) => void; signOut: () => void
  workspaces: Workspace[]; workspaceId: string | null; setWorkspaceId: (id: string | null) => void
}
const Ctx = createContext<Session | null>(null)
const WS = 'ecosite.workspace'

export function SessionProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient()
  const [signedIn, setSignedIn] = useState(() => !!token.get())
  const [chosen, setChosen] = useState(() => localStorage.getItem(WS))
  const me = useQuery({ queryKey: ['me'], queryFn: () => api.get<User>('/auth/me'), enabled: signedIn, retry: 1 })
  const list = useQuery({ queryKey: ['workspaces'], queryFn: () => api.get<Workspace[]>('/workspaces'), enabled: !!me.data })

  const signOut = useCallback(() => {
    token.set(null); localStorage.removeItem(WS); setChosen(null); setSignedIn(false); client.clear()
  }, [client])
  useEffect(() => { window.addEventListener('ecosite:signed-out', signOut); return () => window.removeEventListener('ecosite:signed-out', signOut) }, [signOut])

  const setWorkspaceId = useCallback((id: string | null) => { if (id) localStorage.setItem(WS, id); else localStorage.removeItem(WS); setChosen(id) }, [])
  const value = useMemo<Session>(() => {
    const workspaces = list.data ?? []
    return {
      user: (signedIn && me.data) || null, loading: signedIn && me.isPending, signOut, setWorkspaceId, workspaces,
      signIn: (t) => { client.clear(); token.set(t); setSignedIn(true) },
      workspaceId: workspaces.find((w) => w.id === chosen)?.id ?? workspaces[0]?.id ?? null,
    }
  }, [signedIn, me.data, me.isPending, list.data, chosen, client, signOut, setWorkspaceId])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useSession() {
  const v = useContext(Ctx)
  if (!v) throw new Error('SessionProvider is missing')
  return v
}

/** The workspace chosen in the top bar, with its geometry. */
export function useWorkspace() {
  const { workspaceId } = useSession()
  return useQuery({ queryKey: ['workspace', workspaceId], queryFn: () => api.get<WorkspaceDetail>(`/workspaces/${workspaceId}`), enabled: !!workspaceId })
}
