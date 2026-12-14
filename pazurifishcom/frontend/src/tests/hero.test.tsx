import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'
import App from '../App'
import { clearApiCache } from '../storefront/shared'

Object.defineProperty(window, 'matchMedia', {
  writable: true,
  value: vi.fn().mockImplementation(query => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
})

function createMockResponse(data: unknown, options: { ok?: boolean; status?: number; statusText?: string } = {}) {
  const headers = new Headers({ 'content-type': 'application/json' })
  return {
    ok: options.ok ?? true,
    status: options.status ?? 200,
    statusText: options.statusText ?? 'OK',
    headers,
    json: async () => data,
    text: async () => JSON.stringify(data),
  } as Response
}

describe('Pazuri Fish homepage hero content (CMS only)', () => {
  beforeEach(() => {
    clearApiCache()
    window.history.pushState({}, '', '/')
    localStorage.clear()

    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes('/products')) return createMockResponse({ products: [] })
      if (url.includes('/categories')) return createMockResponse({ categories: [] })
      if (url.includes('/offers')) return createMockResponse({ offers: [] })
      if (url.includes('/content/hero')) return createMockResponse({ hero: null, slides: [] })
      return createMockResponse({})
    }))
  })

  it('displays CMS-uploaded hero images instead of hardcoded promotional images', async () => {
    vi.mocked(fetch).mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes('/content/hero')) {
        return createMockResponse({
          slides: [{
            title: 'Fresh Catch Daily',
            subtitle: 'From Lake Victoria',
            image_url: 'https://res.cloudinary.com/pazuri-test/image/upload/cms-hero.webp',
            cta_label: 'Shop Now',
            cta_url: '/shop',
          }],
        })
      }
      if (url.includes('/products')) return createMockResponse({ products: [] })
      if (url.includes('/categories')) return createMockResponse({ categories: [] })
      if (url.includes('/offers')) return createMockResponse({ offers: [] })
      return createMockResponse({})
    })

    render(<App />)

    await waitFor(() => expect(document.querySelectorAll('.hero-slide')).toHaveLength(1))
    expect(document.querySelector('.hero-slide.active')).toHaveAttribute('src', 'https://res.cloudinary.com/pazuri-test/image/upload/cms-hero.webp')
    const heroSection = document.querySelector('.hero-section')
    expect(heroSection?.textContent).not.toContain('Fresh delivery every day')
    expect(heroSection?.textContent).not.toContain('Demo Hero')
    expect(heroSection?.textContent).not.toContain('Sourced from Lake Victoria')
  })

  it('shows an empty state and no hardcoded hero images when there is no active CMS hero content', async () => {
    render(<App />)

    await waitFor(() => {
      expect(document.querySelector('.hero-line-two')?.textContent?.replace(/\s+/g, '')).toBe('PazuriFish')
    })
    expect(document.querySelector('.hero-slide.active')).not.toBeInTheDocument()
    expect(document.querySelector('.hero-section img')).not.toBeInTheDocument()
    expect(screen.queryByText(/Demo Hero:/i)).not.toBeInTheDocument()
  })

  it('displays hero slides in the order returned by the admin CMS', async () => {
    vi.mocked(fetch).mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes('/content/hero')) {
        return createMockResponse({
          slides: [
            {
              title: 'First Slide',
              subtitle: 'From Lake Victoria',
              image_url: 'https://res.cloudinary.com/pazuri-test/image/upload/hero-a.webp',
              cta_label: 'Shop',
              cta_url: '/shop',
              description: '',
            },
            {
              title: 'Second Slide',
              subtitle: 'From Lake Victoria',
              image_url: 'https://res.cloudinary.com/pazuri-test/image/upload/hero-b.webp',
              cta_label: 'Shop',
              cta_url: '/shop',
              description: '',
            },
            {
              title: 'Third Slide',
              subtitle: 'From Lake Victoria',
              image_url: 'https://res.cloudinary.com/pazuri-test/image/upload/hero-c.webp',
              cta_label: 'Shop',
              cta_url: '/shop',
              description: '',
            },
          ],
        })
      }
      if (url.includes('/products')) return createMockResponse({ products: [] })
      if (url.includes('/categories')) return createMockResponse({ categories: [] })
      if (url.includes('/offers')) return createMockResponse({ offers: [] })
      return createMockResponse({})
    })

    render(<App />)

    await waitFor(() => expect(document.querySelectorAll('.hero-slide')).toHaveLength(3))
    expect(document.querySelector('.hero-slide.active')).toHaveAttribute(
      'src',
      'https://res.cloudinary.com/pazuri-test/image/upload/hero-a.webp',
    )
  })

  it('keeps deleted hero images from disappearing after the homepage is refreshed with no CMS content', async () => {
    const setHeroMock = (slides: Array<{ title: string; image_url: string }>) => {
      vi.mocked(fetch).mockImplementation(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.includes('/content/hero')) {
          return createMockResponse({
            slides: slides.map((slide) => ({ ...slide, cta_label: 'Shop', cta_url: '/shop', subtitle: '', description: '' })),
          })
        }
        if (url.includes('/products')) return createMockResponse({ products: [] })
        if (url.includes('/categories')) return createMockResponse({ categories: [] })
        if (url.includes('/offers')) return createMockResponse({ offers: [] })
        return createMockResponse({})
      })
    }

    setHeroMock([{ title: 'Temporary Slide', image_url: 'https://res.cloudinary.com/pazuri-test/image/upload/gone.webp' }])
    const { unmount } = render(<App />)

    await waitFor(() => expect(document.querySelectorAll('.hero-slide')).toHaveLength(1))
    expect(document.querySelector('.hero-slide.active')).toHaveAttribute(
      'src',
      'https://res.cloudinary.com/pazuri-test/image/upload/gone.webp',
    )

    unmount()

    // Simulate a page refresh after admin deletion: the public API now returns no slides.
    clearApiCache()
    setHeroMock([])
    render(<App />)
    await waitFor(() => {
      expect(document.querySelector('.hero-line-two')?.textContent?.replace(/\s+/g, '')).toBe('PazuriFish')
    })
    expect(document.querySelector('.hero-slide.active')).not.toBeInTheDocument()
    expect(document.querySelector('.hero-section img')).not.toBeInTheDocument()
  })
})
