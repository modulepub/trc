const UNIT = BigInt('1000000000000000000')

export function shortText(value?: string | null, head = 10, tail = 6) {
  const text = String(value || '')
  if (!text)
    return ''
  if (text.length <= head + tail + 1)
    return text
  return `${text.slice(0, head)}…${text.slice(-tail)}`
}

/** 展示用地址补 0x；链上仍是 20 字节 */
export function addressText(value?: string | null) {
  const raw = String(value || '').trim()
  const hex = raw.replace(/^0x/i, '')
  if (/^[0-9a-f]{40}$/i.test(hex))
    return `0x${hex}`
  return raw
}

export function addressBare(value?: string | null) {
  return String(value || '').trim().replace(/^0x/i, '').replace(/^t/i, '').toLowerCase()
}

export function formatTrc(units: string | number | bigint | null | undefined) {
  if (units === null || units === undefined || units === '')
    return '—'
  try {
    const value = BigInt(units)
    const whole = (value / UNIT).toLocaleString('zh-CN')
    const frac = (value % UNIT).toString().padStart(18, '0').replace(/0+$/, '').slice(0, 4)
    return frac ? `${whole}.${frac}` : whole
  }
  catch {
    return '—'
  }
}

/** 输入框回填用，保留完整小数，不加千分位 */
export function unitsToInput(units: string | number | bigint | null | undefined) {
  if (units === null || units === undefined || units === '')
    return ''
  try {
    const value = BigInt(units)
    const whole = (value / UNIT).toString()
    const frac = (value % UNIT).toString().padStart(18, '0').replace(/0+$/, '')
    return frac ? `${whole}.${frac}` : whole
  }
  catch {
    return ''
  }
}

export function parseTrc(input: string) {
  const text = String(input).trim().replace(/,/g, '')
  if (!/^\d+(\.\d+)?$/.test(text))
    return null
  const [whole, frac = ''] = text.split('.')
  const padded = `${frac}000000000000000000`.slice(0, 18)
  return (BigInt(whole || '0') * UNIT + BigInt(padded)).toString()
}

export function formatCount(value: string | number | null | undefined) {
  const n = Number(value)
  if (!Number.isFinite(n))
    return '—'
  return n.toLocaleString('zh-CN')
}

export function txStatus(status?: string) {
  if (status === 'success')
    return { tone: 'ok', text: '成功' }
  if (status === 'failed')
    return { tone: 'bad', text: '失败' }
  if (status === 'pending')
    return { tone: 'wait', text: '待打包' }
  return { tone: 'wait', text: status || '未知' }
}

export function nodeStatusText(status?: string) {
  if (status === 'exited')
    return '已退出'
  if (status === 'paused')
    return '已暂停'
  return '运行中'
}

export function copyText(value?: string | null) {
  const data = String(value || '')
  if (!data)
    return
  uni.setClipboardData({
    data,
    fail() {
      uni.showToast({ title: '复制失败', icon: 'none' })
    },
  })
}

export function errorMessage(error: unknown, fallback: string) {
  if (error instanceof Error && error.message)
    return error.message
  if (typeof error === 'string' && error)
    return error
  return fallback
}
