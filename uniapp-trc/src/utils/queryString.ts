/** 小程序等环境无 URLSearchParams，用手写解析 */

export function parseQueryString(raw: string): Record<string, string> {
  const out: Record<string, string> = {}
  const s = String(raw ?? '').trim().replace(/^\?/, '')
  if (!s)
    return out
  for (const part of s.split('&')) {
    if (!part)
      continue
    const eq = part.indexOf('=')
    const rawKey = eq === -1 ? part : part.slice(0, eq)
    const rawVal = eq === -1 ? '' : part.slice(eq + 1)
    try {
      const key = decodeURIComponent(rawKey.replace(/\+/g, ' '))
      const val = decodeURIComponent(rawVal.replace(/\+/g, ' '))
      if (key)
        out[key] = val
    }
    catch {
      if (rawKey)
        out[rawKey] = rawVal
    }
  }
  return out
}

export function stringifyQuery(params: Record<string, string | undefined | null>): string {
  const pairs: string[] = []
  for (const key of Object.keys(params)) {
    const val = params[key]
    if (val === undefined || val === null || val === '')
      continue
    pairs.push(`${encodeURIComponent(key)}=${encodeURIComponent(String(val))}`)
  }
  return pairs.join('&')
}

export function getQueryParam(searchStr: string, key: string): string {
  return parseQueryString(searchStr)[key] ?? ''
}
