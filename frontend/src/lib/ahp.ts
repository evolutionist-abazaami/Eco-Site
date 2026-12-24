/** Matrix editing helpers. Weights and consistency are calculated by the API. */
export const SAATY: { label: string; value: number }[] = [
  ...[9, 8, 7, 6, 5, 4, 3, 2].map((k) => ({ label: String(k), value: k })),
  { label: '1', value: 1 },
  ...[2, 3, 4, 5, 6, 7, 8, 9].map((k) => ({ label: `1/${k}`, value: 1 / k })),
]
export const MEANING: Record<number, string> = { 1: 'equally important to', 2: 'equally to moderately more important than', 3: 'moderately more important than', 4: 'moderately to strongly more important than', 5: 'strongly more important than', 6: 'strongly to very strongly more important than', 7: 'very strongly more important than', 8: 'very to extremely more important than', 9: 'extremely more important than' }

export const identity = (n: number) => Array.from({ length: n }, () => Array.from({ length: n }, () => 1))

/** Set one comparison and its reciprocal. The diagonal cannot change. */
export function setComparison(m: number[][], i: number, j: number, value: number): number[][] {
  if (i === j) return m
  return m.map((row, r) => row.map((v, c) => (r === i && c === j ? value : r === j && c === i ? 1 / value : v)))
}

/** Rebuild a matrix for a new criteria list, keeping judgments that still apply. */
export function remap(m: number[][], from: string[], to: string[]): number[][] {
  return to.map((a) => to.map((b) => {
    const i = from.indexOf(a), j = from.indexOf(b)
    return a === b || i < 0 || j < 0 ? 1 : m[i][j]
  }))
}

export const toLabel = (v: number) => SAATY.reduce((a, b) => (Math.abs(b.value - v) < Math.abs(a.value - v) ? b : a)).label
export const fromLabel = (l: string) => SAATY.find((s) => s.label === l)!.value
