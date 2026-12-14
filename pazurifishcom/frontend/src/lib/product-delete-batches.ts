export const PRODUCT_DELETE_BATCH_SIZE = 1000

export const chunkProductIds = (productIds: number[]) => {
  const batches: number[][] = []
  for (let offset = 0; offset < productIds.length; offset += PRODUCT_DELETE_BATCH_SIZE) {
    batches.push(productIds.slice(offset, offset + PRODUCT_DELETE_BATCH_SIZE))
  }
  return batches
}
