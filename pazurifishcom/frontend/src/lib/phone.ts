export function normalizeKenyanPhone(value: string | null | undefined): string | null {
  if (typeof value !== 'string') return null
  let digits = value.replace(/\D/g, '')
  if (digits.startsWith('00254')) digits = digits.slice(2)
  if (digits.startsWith('254')) digits = digits.slice(3)
  else if (digits.startsWith('0')) digits = digits.slice(1)

  if (!/^[17]\d{8}$/.test(digits)) return null
  return `+254${digits}`
}

export function formatKenyanPhone(value: string | null | undefined): string {
  if (typeof value !== 'string') return ''
  const normalized = normalizeKenyanPhone(value)
  if (!normalized) return value
  return `${normalized.slice(0, 4)} ${normalized.slice(4, 7)} ${normalized.slice(7, 10)} ${normalized.slice(10)}`
}

export function toKenyanNationalInput(value: string): string {
  let digits = value.replace(/\D/g, '')
  if (digits.startsWith('00254')) digits = digits.slice(5)
  else if (digits.startsWith('254')) digits = digits.slice(3)
  else if (digits.startsWith('0')) digits = digits.slice(1)
  return digits.slice(0, 9)
}
