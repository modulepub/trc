/**
 * 编码远程媒体 URL 中的非 ASCII 路径/查询串。
 *
 * 浏览器会自动百分号编码中文、emoji 等；微信小程序 `<image>` / `downloadFile`
 * 对未编码路径更严格，容易灰图或加载失败。本地路径与 data/blob/wxfile 原样返回。
 */
export function encodeRemoteMediaUrl(url: string): string {
  const raw = String(url || '').trim()
  if (!raw)
    return raw

  if (
    raw.startsWith('/')
    || raw.startsWith('data:')
    || raw.startsWith('blob:')
    || raw.startsWith('wxfile:')
    || raw.startsWith('http://tmp/')
    || raw.startsWith('https://tmp/')
  ) {
    return raw
  }

  if (!/^https?:\/\//i.test(raw))
    return raw

  try {
    const m = raw.match(/^(https?:\/\/[^/?#]+)([^?#]*)(\?[^#]*)?(#.*)?$/i)
    if (!m)
      return encodeURI(raw)

    const origin = m[1]!
    const path = m[2] || ''
    const search = m[3] || ''
    const hash = m[4] || ''

    const encodedPath = path
      .split('/')
      .map((seg) => {
        if (!seg)
          return seg
        return encodeSegment(seg)
      })
      .join('/')

    let encodedSearch = search
    if (search.startsWith('?')) {
      encodedSearch = `?${search.slice(1).split('&').map((pair) => {
        const eq = pair.indexOf('=')
        if (eq < 0)
          return encodeSegment(pair)
        return `${encodeSegment(pair.slice(0, eq))}=${encodeSegment(pair.slice(eq + 1))}`
      }).join('&')}`
    }

    return `${origin}${encodedPath}${encodedSearch}${hash}`
  }
  catch {
    try {
      return encodeURI(decodeURI(raw))
    }
    catch {
      return encodeURI(raw)
    }
  }
}

function encodeSegment(seg: string): string {
  try {
    return encodeURIComponent(decodeURIComponent(seg))
  }
  catch {
    return encodeURIComponent(seg)
  }
}
