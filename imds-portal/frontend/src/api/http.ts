/** 极简 fetch 封装:同源 cookie 会话,统一 JSON 与错误处理。(继承参考项目) */

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public data?: unknown,
  ) {
    super(message)
  }
}

interface ApiOptions extends Omit<RequestInit, 'body'> {
  json?: unknown
  form?: FormData
}

export async function api<T>(path: string, options: ApiOptions = {}): Promise<T> {
  const { json, form, ...init } = options
  const headers: Record<string, string> = {
    Accept: 'application/json',
    ...((init.headers as Record<string, string>) ?? {}),
  }
  if (json !== undefined) headers['Content-Type'] = 'application/json'

  const resp = await fetch(path, {
    credentials: 'include',
    ...init,
    headers,
    body: form ?? (json !== undefined ? JSON.stringify(json) : undefined),
  })
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`
    let data: unknown
    try {
      const body = await resp.json()
      if (typeof body?.detail === 'string') detail = body.detail
      else if (body?.detail != null) {
        data = body.detail
        const msg = (body.detail as { message?: string }).message
        if (typeof msg === 'string') detail = msg
      }
    } catch {
      /* 非 JSON 错误体 */
    }
    throw new ApiError(resp.status, detail, data)
  }
  return (await resp.json()) as T
}
