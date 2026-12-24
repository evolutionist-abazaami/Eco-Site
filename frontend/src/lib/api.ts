const BASE = import.meta.env.VITE_API_URL || '/api'
const KEY = 'ecosite.token'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) { super(message); this.status = status }
}

export const token = {
  get: () => localStorage.getItem(KEY),
  set: (v: string | null) => (v ? localStorage.setItem(KEY, v) : localStorage.removeItem(KEY)),
}

/** Turn FastAPI's error shapes into one readable sentence. */
function message(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown })?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail.map((d: { loc?: unknown[]; msg?: string }) => {
      const field = d.loc?.filter((x) => typeof x === 'string' && x !== 'body').at(-1)
      const text = (d.msg ?? 'Invalid value').replace(/^Value error, /, '')
      return field && !d.msg?.startsWith('Value error') ? `${String(field).replaceAll('_', ' ')}: ${text}` : text
    }).join('. ')
  }
  return status >= 500 ? 'The server could not complete the request. Try again shortly.' : `Request failed (${status}).`
}

async function send(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  const t = token.get()
  if (t) headers.set('Authorization', `Bearer ${t}`)
  let r: Response
  try { r = await fetch(BASE + path, { ...init, headers }) } catch { throw new ApiError(0, 'Cannot reach the Ecosite server. Check that the API is running.') }
  if (!r.ok) {
    if (r.status === 401 && t) { token.set(null); window.dispatchEvent(new Event('ecosite:signed-out')) }
    throw new ApiError(r.status, message(await r.json().catch(() => null), r.status))
  }
  return r
}

async function json<T>(method: string, path: string, body?: unknown): Promise<T> {
  const form = body instanceof FormData
  const r = await send(path, { method, body: body === undefined ? undefined : form ? body : JSON.stringify(body), headers: body && !form ? { 'Content-Type': 'application/json' } : {} })
  return (r.status === 204 ? undefined : await r.json()) as T
}

export const api = {
  get: <T>(path: string) => json<T>('GET', path),
  post: <T>(path: string, body?: unknown) => json<T>('POST', path, body),
  put: <T>(path: string, body: unknown) => json<T>('PUT', path, body),
  patch: <T>(path: string, body: unknown) => json<T>('PATCH', path, body),
  delete: (path: string) => json<void>('DELETE', path),
}

const PIECE = 4 * 1024 * 1024

/** Upload a dataset. Large files go in pieces, because some hosts limit the size of one request. */
export async function uploadDataset<T>(form: FormData): Promise<T> {
  const file = form.get('file')
  if (file instanceof File && file.size > PIECE) {
    const id = crypto.randomUUID(), parts = Math.ceil(file.size / PIECE)
    if (parts > 100) throw new ApiError(413, 'The file is larger than 400 MB.')
    for (let i = 0; i < parts; i++) await send(`/datasets/upload-parts/${id}/${i}`, { method: 'PUT', body: file.slice(i * PIECE, (i + 1) * PIECE), headers: { 'Content-Type': 'application/octet-stream' } })
    form.delete('file'); form.set('upload_id', id); form.set('parts', String(parts)); form.set('filename', file.name)
  }
  return json<T>('POST', '/datasets/upload', form)
}

export function saveBlob(blob: Blob, name: string) {
  const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: name })
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 10_000)
}

export async function download(path: string, fallback: string) {
  const r = await send(path)
  saveBlob(await r.blob(), r.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1] ?? fallback)
}
