import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Alert, Button, Card, CardHeader, Field, Input, PageHeader, useTitle } from '@/components/ui'
import { api, token } from '@/lib/api'
import { useSession } from '@/lib/session'
import { errorText } from '@/lib/utils'

export default function Settings() {
  useTitle('Settings')
  const { user } = useSession(), client = useQueryClient()
  const profile = useMutation({ mutationFn: (b: object) => api.patch('/auth/me', b), onSuccess: () => client.invalidateQueries({ queryKey: ['me'] }) })
  const password = useMutation({ mutationFn: (b: object) => api.post<{ access_token: string }>('/auth/change-password', b), onSuccess: (r) => token.set(r.access_token) })
  return <><PageHeader title="Settings" /><div className="max-w-2xl space-y-6">
    <Card><CardHeader title="Profile" description={user!.email} /><form className="space-y-4 p-5" onSubmit={(e) => { e.preventDefault(); profile.mutate(Object.fromEntries(new FormData(e.currentTarget))) }}><Field label="Full name"><Input name="full_name" defaultValue={user!.full_name} required /></Field><Field label="Organisation"><Input name="organisation" defaultValue={user!.organisation} /></Field>{profile.isError && <Alert tone="error">{errorText(profile.error)}</Alert>}{profile.isSuccess && <Alert tone="success">Profile saved.</Alert>}<Button type="submit" busy={profile.isPending}>Save profile</Button></form></Card>
    <Card><CardHeader title="Password" description="Changing it signs you out on other devices." /><form className="space-y-4 p-5" onSubmit={(e) => { e.preventDefault(); const f = e.currentTarget; password.mutate(Object.fromEntries(new FormData(f)), { onSuccess: () => f.reset() }) }}><Field label="Current password"><Input name="current_password" type="password" autoComplete="current-password" required /></Field><Field label="New password" hint="At least 10 characters"><Input name="new_password" type="password" autoComplete="new-password" minLength={10} required /></Field>{password.isError && <Alert tone="error">{errorText(password.error)}</Alert>}{password.isSuccess && <Alert tone="success">Password changed.</Alert>}<Button type="submit" busy={password.isPending}>Change password</Button></form></Card></div></>
}
