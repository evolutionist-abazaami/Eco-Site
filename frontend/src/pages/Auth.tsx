import { useState, type FormEvent, type ReactNode } from 'react'
import { Link, Navigate, useLocation, useSearchParams } from 'react-router-dom'
import { Logo } from '@/components/Layout'
import { Alert, Button, Field, Input, useTitle } from '@/components/ui'
import { api } from '@/lib/api'
import { useSession } from '@/lib/session'
import { errorText } from '@/lib/utils'

function Shell({ title, children, footer }: { title: string; children: ReactNode; footer: ReactNode }) {
  useTitle(title)
  return (
    <div className="grid min-h-screen lg:grid-cols-[1fr_1.1fr]">
      <div className="flex flex-col px-6 py-8 sm:px-12"><Link to="/"><Logo /></Link>
        <main className="mx-auto my-auto w-full max-w-sm py-10"><h1 className="mb-6 text-2xl font-semibold tracking-tight">{title}</h1>{children}<p className="mt-6 text-muted">{footer}</p></main>
      </div>
      <aside className="hidden flex-col justify-end bg-primary p-12 text-white lg:flex">
        <p className="max-w-lg text-3xl leading-tight font-semibold">See where a site is suitable, why it scored that way, and which constraints ruled the rest out.</p>
        <p className="mt-6 max-w-lg text-green-100/80">Results are preliminary planning outputs. They are not regulatory approval.</p>
      </aside>
    </div>
  )
}

/** Shared submit handling for the account forms. */
function useSubmit(run: (data: Record<string, string>) => Promise<void>) {
  const [error, setError] = useState(''), [busy, setBusy] = useState(false)
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault(); setError(''); setBusy(true)
    try { await run(Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>) } catch (x) { setError(errorText(x)) } finally { setBusy(false) }
  }
  return { error, busy, submit }
}
const link = 'font-medium text-primary underline underline-offset-2'

export function Login() {
  const { user, signIn } = useSession(), from = (useLocation().state as { from?: string } | null)?.from ?? '/app/dashboard'
  const { error, busy, submit } = useSubmit(async (d) => signIn((await api.post<{ access_token: string }>('/auth/login', d)).access_token))
  if (user) return <Navigate to={from} replace />
  return <Shell title="Sign in" footer={<>New to Ecosite? <Link className={link} to="/register">Create an account</Link></>}>
    <form onSubmit={submit} className="space-y-4">{error && <Alert tone="error">{error}</Alert>}
      <Field label="Email"><Input name="email" type="email" autoComplete="email" required /></Field>
      <Field label="Password"><Input name="password" type="password" autoComplete="current-password" required /></Field>
      <Button type="submit" className="w-full" busy={busy}>Sign in</Button><Link className={link} to="/forgot-password">Forgot your password?</Link></form></Shell>
}

export function Register() {
  const { user, signIn } = useSession()
  const { error, busy, submit } = useSubmit(async (d) => signIn((await api.post<{ access_token: string }>('/auth/register', d)).access_token))
  if (user) return <Navigate to="/app/dashboard" replace />
  return <Shell title="Create an account" footer={<>Already registered? <Link className={link} to="/login">Sign in</Link></>}>
    <form onSubmit={submit} className="space-y-4">{error && <Alert tone="error">{error}</Alert>}
      <Field label="Full name"><Input name="full_name" autoComplete="name" required /></Field>
      <Field label="Organisation (optional)"><Input name="organisation" autoComplete="organization" /></Field>
      <Field label="Email"><Input name="email" type="email" autoComplete="email" required /></Field>
      <Field label="Password" hint="At least 10 characters"><Input name="password" type="password" autoComplete="new-password" minLength={10} required /></Field>
      <Button type="submit" className="w-full" busy={busy}>Create account</Button></form></Shell>
}

export function ForgotPassword() {
  const reset = useSearchParams()[0].get('token'), [done, setDone] = useState('')
  const { error, busy, submit } = useSubmit(async (d) => setDone((await api.post<{ message: string }>(reset ? '/auth/reset-password' : '/auth/forgot-password', reset ? { ...d, token: reset } : d)).message))
  return <Shell title={reset ? 'Choose a new password' : 'Reset your password'} footer={<Link className={link} to="/login">Back to sign in</Link>}>
    {done ? <Alert tone="success">{done}</Alert> : <form onSubmit={submit} className="space-y-4">{error && <Alert tone="error">{error}</Alert>}
      {reset ? <Field label="New password" hint="At least 10 characters"><Input name="password" type="password" autoComplete="new-password" minLength={10} required /></Field>
        : <Field label="Email"><Input name="email" type="email" autoComplete="email" required /></Field>}
      <Button type="submit" className="w-full" busy={busy}>{reset ? 'Change password' : 'Send reset link'}</Button></form>}</Shell>
}
