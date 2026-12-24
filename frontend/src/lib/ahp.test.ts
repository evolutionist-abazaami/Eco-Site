import { expect, test } from 'vitest'
import { fromLabel, identity, remap, SAATY, setComparison, toLabel } from './ahp'

test('setting a comparison keeps the matrix reciprocal', () => {
  const m = setComparison(identity(3), 0, 2, 5)
  expect(m).toEqual([[1, 1, 5], [1, 1, 1], [1 / 5, 1, 1]])
  expect(setComparison(m, 1, 1, 9)).toEqual(m)
})
test('all 17 Saaty values round-trip', () => {
  expect(SAATY).toHaveLength(17)
  for (const s of SAATY) expect(fromLabel(toLabel(s.value))).toBe(s.value)
})
test('changing the criteria keeps existing judgments', () => {
  const m = setComparison(identity(2), 0, 1, 3)
  expect(remap(m, ['a', 'b'], ['b', 'c', 'a'])).toEqual([[1, 1, 1 / 3], [1, 1, 1], [3, 1, 1]])
})
