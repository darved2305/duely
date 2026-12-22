/** One small wrapper around fetch. The browser keeps the ETags, so unchanged data costs a 304. */

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message)
  }
}

async function send<T>(method: string, path: string, body?: unknown, headers?: Record<string, string>): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: { ...(body === undefined ? {} : { 'Content-Type': 'application/json' }), ...headers },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError('The agent cannot be reached. Check that it is running', 0)
  }
  if (response.status === 204) return undefined as T
  const data: unknown = await response.json().catch(() => null)
  if (!response.ok) throw new ApiError(explain(data), response.status)
  return data as T
}

/** Validation errors arrive as a list, everything else as one sentence. */
function explain(data: unknown): string {
  const detail = data && typeof data === 'object' && 'detail' in data ? data.detail : null
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return 'Check what you entered and try again'
  return 'Something went wrong. Try again'
}

export const get = <T>(path: string) => send<T>('GET', path)
export const post = <T>(path: string, body: unknown, headers?: Record<string, string>) => send<T>('POST', path, body, headers)
export const put = <T>(path: string, body: unknown) => send<T>('PUT', path, body)
export const remove = (path: string) => send<void>('DELETE', path)
export const patch = <T>(path: string, body: unknown) => send<T>('PATCH', path, body)
