import { afterEach, describe, expect, it, vi } from 'vitest'
import { adminApi, api, apiUrl, authApi, clearApiCache, publicApi } from './api'

describe('authApi', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    clearApiCache()
  })

  it('uses the same-origin API path when no API base URL is configured', () => {
    expect(apiUrl('admin/content/hero?id=13')).toBe('/api/admin/content/hero?id=13')
  })

  it('does not automatically retry a failed login POST', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: false,
      status: 500,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({ error: 'Internal server error' }),
    })
    vi.stubGlobal('fetch', fetchMock)

    await expect(authApi.login('admin@example.com', 'password')).rejects.toMatchObject({
      status: 500,
    })

    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('invalidates cached reads after a successful delete', async () => {
    let readCount = 0
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === 'DELETE') {
        return {
          ok: true,
          status: 200,
          headers: new Headers({ 'content-type': 'application/json' }),
          json: async () => ({ deleted: true, id: 13 }),
        }
      }
      readCount += 1
      return {
        ok: true,
        status: 200,
        headers: new Headers({ 'content-type': 'application/json' }),
        json: async () => ({ slides: readCount === 1 ? [{ id: 13 }] : [] }),
      }
    })
    vi.stubGlobal('fetch', fetchMock)

    await expect(api.get<{ slides: Array<{ id: number }> }>('admin/content/hero'))
      .resolves.toEqual({ slides: [{ id: 13 }] })
    await adminApi.hero.delete('admin-token', 13)
    await expect(api.get<{ slides: Array<{ id: number }> }>('admin/content/hero'))
      .resolves.toEqual({ slides: [] })

    expect(fetchMock).toHaveBeenCalledTimes(3)
  })

  it('fetches public deals without using the in-memory or browser GET cache', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({ deals: [] }),
    })
    vi.stubGlobal('fetch', fetchMock)

    await publicApi.deals.list()
    await publicApi.deals.list()

    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(fetchMock.mock.calls[0][1].cache).toBe('no-store')
  })

  it('does not share authenticated GET responses between customer tokens', async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      const authorization = new Headers(init?.headers).get('Authorization')
      return {
        ok: true,
        status: 200,
        headers: new Headers({ 'content-type': 'application/json' }),
        json: async () => ({ authorization }),
      }
    })
    vi.stubGlobal('fetch', fetchMock)

    await expect(api.get('customer/orders', {
      headers: { Authorization: 'Bearer customer-one' },
    })).resolves.toEqual({ authorization: 'Bearer customer-one' })
    await expect(api.get('customer/orders', {
      headers: { Authorization: 'Bearer customer-two' },
    })).resolves.toEqual({ authorization: 'Bearer customer-two' })

    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it('fetches admin offers without using a cached list', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({ offers: [] }),
    })
    vi.stubGlobal('fetch', fetchMock)

    await adminApi.offers.list('admin-token')
    await adminApi.offers.list('admin-token')

    expect(fetchMock).toHaveBeenCalledTimes(2)
  })
})

describe('admin order API', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    clearApiCache()
  })

  describe('multipart product requests', () => {
    afterEach(() => {
      vi.unstubAllGlobals()
      clearApiCache()
    })

    it('sends product files as FormData without overriding the multipart boundary or auth', async () => {
      const fetchMock = vi.fn().mockResolvedValue({
        ok: true,
        status: 201,
        headers: new Headers({ 'content-type': 'application/json' }),
        json: async () => ({ product: { id: 8, image_url: 'https://res.cloudinary.com/test/image/upload/product.png' } }),
      })
      vi.stubGlobal('fetch', fetchMock)
      const form = new FormData()
      form.append('name', 'Tilapia')
      form.append('image', new File(['image'], 'tilapia.png', { type: 'image/png' }))

      await adminApi.products.create('admin-token', form)

      const [, options] = fetchMock.mock.calls[0]
      expect(options.method).toBe('POST')
      expect(options.body).toBe(form)
      expect(options.headers).toMatchObject({ Authorization: 'Bearer admin-token' })
      expect(Object.keys(options.headers).some((key) => key.toLowerCase() === 'content-type')).toBe(false)
    })
  })

  it('bypasses the GET cache when polling for new orders', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({ latestOrderId: 12, newOrdersCount: 0 }),
    })
    vi.stubGlobal('fetch', fetchMock)

    await adminApi.orders.latest('admin-token', 12)
    await adminApi.orders.latest('admin-token', 12)

    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(fetchMock.mock.calls[0][0]).toContain('/api/orders/latest?after_id=12')
    expect(fetchMock.mock.calls[0][1].headers).toMatchObject({
      Authorization: 'Bearer admin-token',
    })
  })

  describe('admin image uploads', () => {
    afterEach(() => {
      vi.unstubAllGlobals()
      clearApiCache()
    })

    it('rejects a successful upload response that has no persistent image URL', async () => {
      vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
        ok: true,
        status: 201,
        json: async () => ({}),
      }))

      await expect(
        adminApi.uploads.upload('admin-token', new File(['image'], 'hero.png', { type: 'image/png' })),
      ).rejects.toThrow('The upload server did not return an image URL.')
    })
  })
})
