import { describe, expect, it } from 'vitest'
import { chunkProductIds, PRODUCT_DELETE_BATCH_SIZE } from './product-delete-batches'

describe('chunkProductIds', () => {
  it('keeps product batches within the API limit without changing order', () => {
    const productIds = Array.from({ length: PRODUCT_DELETE_BATCH_SIZE + 1 }, (_, index) => index + 1)
    const batches = chunkProductIds(productIds)

    expect(batches.map((batch) => batch.length)).toEqual([PRODUCT_DELETE_BATCH_SIZE, 1])
    expect(batches.flat()).toEqual(productIds)
    expect(chunkProductIds([])).toEqual([])
  })
})
