import './index.css'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { lazy, StrictMode, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import { Loading } from './components/ui'
import { ApiError } from './lib/api'
import { SessionProvider } from './lib/session'

const page = {
  dashboard: lazy(() => import('./pages/Dashboard')), workspaces: lazy(() => import('./pages/Workspaces')), map: lazy(() => import('./pages/Explorer')),
  datasets: lazy(() => import('./pages/Datasets')), criteria: lazy(() => import('./pages/Criteria')), mcda: lazy(() => import('./pages/Mcda')),
  analysis: lazy(() => import('./pages/Analysis')), results: lazy(() => import('./pages/Results')), reports: lazy(() => import('./pages/Reports')),
  settings: lazy(() => import('./pages/Settings')), admin: lazy(() => import('./pages/Admin')),
}
const Landing = lazy(() => import('./pages/Landing')), auth = () => import('./pages/Auth')
const Login = lazy(() => auth().then((m) => ({ default: m.Login }))), Register = lazy(() => auth().then((m) => ({ default: m.Register }))), ForgotPassword = lazy(() => auth().then((m) => ({ default: m.ForgotPassword })))
const ResultDetail = lazy(() => import('./pages/ResultDetail'))
const client = new QueryClient({ defaultOptions: { queries: { staleTime: 15_000, retry: (n, e) => n < 2 && !(e instanceof ApiError && e.status >= 400 && e.status < 500) } } })

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={client}><BrowserRouter><SessionProvider><Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/" element={<Landing />} /><Route path="/login" element={<Login />} /><Route path="/register" element={<Register />} /><Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/app" element={<Layout />}>
          <Route index element={<Navigate to="dashboard" replace />} />
          {Object.entries(page).map(([path, Page]) => <Route key={path} path={path} element={<Page />} />)}
          <Route path="results/:id" element={<ResultDetail />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense></SessionProvider></BrowserRouter></QueryClientProvider>
  </StrictMode>,
)
