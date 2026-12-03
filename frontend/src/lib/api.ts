export class ApiError extends Error {
  constructor(message: string, public status = 0) { super(message); this.name = 'ApiError' }
}
export async function api<T>(url: string, method = 'GET', body?: unknown): Promise<T> {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), 15000)
  try {
    const res = await fetch('/api' + url, { method, signal: controller.signal, headers: body ? { 'Content-Type': 'application/json' } : undefined, body: body ? JSON.stringify(body) : undefined })
    if (!res.ok) {
      let detail: unknown
      try { detail = (await res.json()).detail } catch { /* Non-JSON errors can come from the proxy. */ }
      const messages: Record<number, string> = {
        401: 'Dashboard access was denied. Ask your administrator to check the dashboard API key.',
        403: 'You do not have permission to do this. Contact your administrator.',
        404: 'This record is no longer available. Refresh the workspace and try again.',
        409: 'This application changed. Refresh it before trying again.',
        413: 'The submission is too large. Reduce its size and try again.',
        422: 'Some information is invalid. Check the form and try again.',
        429: 'Too many requests. Wait a moment before trying again.',
      }
      const safeDetail = [409, 422].includes(res.status) && typeof detail === 'string' ? detail : undefined
      throw new ApiError(safeDetail ?? messages[res.status] ?? 'The server could not complete the request. Try again shortly.', res.status)
    }
    try { return await res.json() as T } catch { throw new ApiError('The server returned an unreadable response. Try refreshing the workspace.', res.status) }
  } catch (error) {
    if (error instanceof ApiError) throw error
    if (controller.signal.aborted) throw new ApiError('The request timed out. Check the connection before retrying. The action may still have completed.')
    throw new ApiError('Cannot reach the backend. Check your connection and that the service is running, then retry.')
  } finally { clearTimeout(timer) }
}
export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : 'Something went wrong. Please try again.'
}
