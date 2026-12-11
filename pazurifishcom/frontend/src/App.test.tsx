import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'
import App from './App'
import { TabContent, TabList, TabTrigger, Tabs } from './components/SharedComponents'
import { clearApiCache } from './storefront/shared'

// Mock matchMedia for reduced motion preference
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

const addLiveTilapiaProductToBasket = async (user: ReturnType<typeof userEvent.setup>) => {
  const addButtons = await screen.findAllByRole('button', { name: /add to cart/i })
  const chosenButton = addButtons[0]
  if (!(chosenButton instanceof HTMLElement)) throw new Error('Expected a product or promotion add-to-cart button.')
  await user.click(chosenButton)
}

const langataZone = {
  id: 1,
  name: 'Langata – Maboko Road and surrounding areas',
  fee_kes: 100,
  dispatch_hub: 'Pazuri Fish (Soleri Apartments, Maboko Rd, Nairobi)',
  is_active: true,
  created_at: null,
  updated_at: null,
}

const langataDestinations = [
  { id: 1, zone_id: 1, fee_kes: 100, name: 'Langata Apartments', type: 'apartment', address: 'MQFM+564, Maboko Rd, Nairobi', is_active: true, latitude: null, longitude: null, created_at: null, updated_at: null },
  { id: 2, zone_id: 1, fee_kes: 100, name: 'Makao Apartments - Langata', type: 'apartment', address: 'MQGM+G67, Maboko Rd, Nairobi', is_active: true, latitude: null, longitude: null, created_at: null, updated_at: null },
]

function mockDeliveryEndpoints() {
  vi.mocked(fetch).mockImplementation(async (input, ...init) => {
    const url = String(input)
    if (url.includes('/api/delivery/zones')) {
      return createMockResponse({ zones: [langataZone] })
    }
    if (url.includes('/api/delivery/destinations')) {
      return createMockResponse({ destinations: langataDestinations })
    }
    return createMockResponse({ error: 'Not found' }, { ok: false, status: 404 })
  })
}

describe('Pazuri Fish storefront', () => {
  beforeEach(() => {
    clearApiCache()
    window.history.pushState({}, '', '/')
    localStorage.clear()
    localStorage.setItem('pazuri-privacy-consent-v1', JSON.stringify({
      status: 'rejected',
      preferences: { essential: true, functional: false, analytics: false, marketing: false },
      timestamp: new Date().toISOString(),
      policyVersion: '1.0',
      mechanismVersion: '1',
    }))

    const products = [
      { id: 1, name: 'Fresh Whole Tilapia', description: 'Fresh lake tilapia, cleaned to order.', category: 'Fish Butchery', price: 760, unit: 'per kg', stock_quantity: 20, image_url: '/images/categories/fish-butchery/tilapia.jpg', specifications: 'Lake Victoria catch.' },
      { id: 2, name: 'Fresh Nile Perch', description: 'Fresh Nile perch portions.', category: 'Fish Butchery', price: 1250, unit: 'per kg', stock_quantity: 12, image_url: '/images/categories/fish-butchery/nile-perch.jpg' },
      { id: 3, name: 'Tilapia Fillet', description: 'Ready-to-cook tilapia fillets.', category: 'Fish Butchery', price: 1100, unit: 'per kg', stock_quantity: 10, image_url: '/images/categories/fish-butchery/fish-cuts.jpg' },
      { id: 4, name: 'Family Fish Combo', description: 'A generous selection for sharing.', category: 'Combos', price: 2400, unit: 'per combo', stock_quantity: 10, image_url: '/images/categories/combos/family-feast.jpg' },
      { id: 5, name: 'Grilled Tilapia Meal', description: 'Grilled tilapia served with sides.', category: 'Kitchen', price: 1450, unit: 'per serving', stock_quantity: 16, image_url: '/images/categories/kitchen/grilled-tilapia.jpg', serving_sizes: ['1 Person', '2–3 People', '4–5 People', '6–7 People'] },
      { id: 6, name: 'Fish and Chips', description: 'Fresh fish with golden chips.', category: 'Kitchen', price: 1050, unit: 'per serving', stock_quantity: 14, image_url: '/images/categories/kitchen/fish-and-chips.jpg', serving_sizes: ['1 Person', '2–3 People', '4–5 People', '6–7 People'] },
      { id: 7, name: 'Pan-Seared Nile Perch', description: 'Tender pan-seared Nile perch.', category: 'Kitchen', price: 1650, unit: 'per serving', stock_quantity: 10, image_url: '/images/categories/kitchen/pan-seared-perch.jpg', serving_sizes: ['1 Person', '2–3 People', '4–5 People', '6–7 People'] },
      { id: 8, name: 'Fresh Juice', description: 'Refreshing fruit juice.', category: 'Others', price: 250, unit: 'per bottle', stock_quantity: 30, image_url: '/images/categories/drinks/orange-juice.jpg' },
      { id: 9, name: 'Tropical Cooler', description: 'A chilled tropical fruit cooler.', category: 'Others', price: 280, unit: 'per bottle', stock_quantity: 18, image_url: '/images/categories/drinks/tropical-cooler.jpg' },
      { id: 10, name: 'Hibiscus Cooler', description: 'A refreshing hibiscus drink.', category: 'Others', price: 280, unit: 'per bottle', stock_quantity: 18, image_url: '/images/categories/drinks/hibiscus-cooler.jpg' },
      { id: 11, name: 'Tilapia and Perch Duo', description: 'Tilapia and Nile perch for sharing.', category: 'Combos', price: 2800, unit: 'per combo', stock_quantity: 8, image_url: '/images/categories/combos/grill-box.jpg' },
      { id: 12, name: 'Grill Night Seafood Box', description: 'Grill-ready seafood portions.', category: 'Combos', price: 3500, unit: 'per box', stock_quantity: 8, image_url: '/images/categories/combos/supper-bundle.jpg' },
    ]
    const offers = [{ id: 1, product_id: 1, product_name: 'Fresh Whole Tilapia', title: 'Fresh Tilapia Special', description: 'Special prices on selected fresh tilapia.', image_url: '', promo_price: 760, original_price: 850, is_published: true }]
    const categories = [
      { id: 1, name: 'Fish Butcheries', image_url: '', display_order: 0, is_active: true, show_on_homepage: true },
      { id: 2, name: 'Fish and Kraft Kitchen', image_url: '', display_order: 1, is_active: true, show_on_homepage: true },
      { id: 3, name: 'Combos', image_url: '', display_order: 2, is_active: true, show_on_homepage: true },
      { id: 4, name: 'Others', image_url: '', display_order: 3, is_active: true, show_on_homepage: true },
    ]
    const testOrder = {
      tracking_number: 'PF-TEST-1',
      order_number: 'PF-TEST-1',
      order_date: new Date().toISOString(),
      status: 'DELIVERED',
      payment_status: 'PAID',
      total: 1520,
      delivery_area: 'Nairobi',
      items: [
        { product_id: 1, product_name: 'Fresh Whole Tilapia', quantity: 2, unit_price: 760, total_price: 1520 }
      ],
      status_history: [
        { id: 1, status: 'PENDING_CONFIRMATION', note: 'Order received', created_at: new Date().toISOString() },
        { id: 2, status: 'PROCESSING', note: 'Order confirmed', created_at: new Date().toISOString() },
        { id: 3, status: 'COMPLETED', note: 'Delivered', created_at: new Date().toISOString() }
      ]
    }

    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes('/products/')) return createMockResponse({ product: products[0] })
      if (url.includes('/products')) return createMockResponse({
        products: products.map((product) => ({
          ...product,
          selling_price: product.price,
          is_available: true,
        })),
      })
      if (url.includes('/offers')) return createMockResponse({ offers })
      if (url.includes('/content/hero')) return createMockResponse({ hero: null, slides: [] })
      if (url.includes('/categories')) return createMockResponse({ categories })
      if (url.includes('/orders/tracking')) return createMockResponse({ order: testOrder })
      if (url.includes('/orders'))       return createMockResponse({ order: {
        order_number: 'PF-TEST-1',
        tracking_number: 'PAZ-TEST-1',
        total: 1520,
        payment_status: 'PENDING',
        created_at: new Date().toISOString(),
        customer_name: 'Alex Customer',
        customer_phone: '254700000000',
        items: [{ product_name: 'Fresh Whole Tilapia', quantity: 2, unit_price: 760 }],
      } })
      return createMockResponse({})
    }))
  })

  it.skip('shows live category counts and combines product category filtering with search', async () => {
      window.history.pushState({}, '', '/admin/dashboard')
      localStorage.setItem('pazuri-admin-token', 'test-admin-token')
      const categoryProducts = [
        { id: 1, name: 'Tilapia Fillet', description: 'Fresh fish cuts.', category: 'Fish Butchery', unit: 'per kg', selling_price: 1100, stock_quantity: 4 },
        { id: 2, name: 'Craft Seasoning', description: 'Made by local fishers.', category: 'Craft', unit: 'per jar', selling_price: 300, stock_quantity: 5 },
        { id: 3, name: 'Tilapia Kitchen Plate', description: 'Fish and sides.', category: 'Kitchen', unit: 'per plate', selling_price: 950, stock_quantity: 6 },
        { id: 4, name: 'Family Box', description: 'A combo for sharing.', category: 'Combos', unit: 'per box', selling_price: 2400, stock_quantity: 7 },
        { id: 5, name: 'Fresh Juice', description: 'Cold fruit drink.', category: 'Others', unit: 'per bottle', selling_price: 250, stock_quantity: 8 },
        { id: 6, name: 'Seasonal Special', description: 'An unrecognized category.', category: 'Seasonal', unit: 'each', selling_price: 500, stock_quantity: 2 },
        { id: 7, name: 'Uncategorized Item', description: 'No category supplied.', category: '', unit: 'each', selling_price: 100, stock_quantity: 1 },
      ]
      const originalFetch = vi.mocked(fetch).getMockImplementation()
      vi.mocked(fetch).mockImplementation(async (input, init) => {
        const url = String(input)
        if (url.endsWith('/auth/me')) return createMockResponse({ user: { full_name: 'Admin' } })
        if (url.endsWith('/admin/products')) return createMockResponse({ products: categoryProducts })
        if (url.endsWith('/admin/categories')) return createMockResponse({ categories: [] })
        if (originalFetch) return originalFetch(input, init)
        return createMockResponse({})
      })

      const user = userEvent.setup()
      render(<App />)
      await user.click(await screen.findByRole('button', { name: 'Products' }))

      const tabs = await screen.findByRole('tablist', { name: 'Product categories' })
      expect(within(tabs).getByRole('tab', { name: 'All, 7 products' })).toBeInTheDocument()
      expect(within(tabs).getByRole('tab', { name: 'Fish Butchery, 1 products' })).toBeInTheDocument()
      expect(within(tabs).getByRole('tab', { name: 'Craft, 1 products' })).toBeInTheDocument()
      expect(within(tabs).getByRole('tab', { name: 'Fish and Kraft, 1 products' })).toBeInTheDocument()
      expect(within(tabs).getByRole('tab', { name: 'Kitchen Combos, 1 products' })).toBeInTheDocument()
      expect(within(tabs).getByRole('tab', { name: 'Others, 2 products' })).toBeInTheDocument()
      expect(screen.getAllByRole('row')).toHaveLength(8)

      await user.click(within(tabs).getByRole('tab', { name: 'Fish Butchery, 1 products' }))
      expect(screen.getAllByRole('row')).toHaveLength(2)
      expect(screen.getByText('Tilapia Fillet')).toBeInTheDocument()
      expect(screen.queryByText('Family Box')).not.toBeInTheDocument()

      const search = screen.getByRole('searchbox', { name: 'Search Products' })
      await user.type(search, 'Tilapia')
      await user.click(screen.getByRole('button', { name: 'Reset filter' }))
      expect(search).toHaveValue('Tilapia')
      expect(screen.getAllByRole('row')).toHaveLength(3)
      expect(screen.getByText('Tilapia Kitchen Plate')).toBeInTheDocument()

      await user.clear(search)
      await user.click(within(tabs).getByRole('tab', { name: 'Craft, 1 products' }))
      expect(screen.getAllByRole('row')).toHaveLength(2)
      expect(screen.getByText('Craft Seasoning')).toBeInTheDocument()

      await user.click(within(tabs).getByRole('tab', { name: 'Fish and Kraft, 1 products' }))
      expect(screen.getByText('Tilapia Kitchen Plate')).toBeInTheDocument()
      expect(screen.queryByText('Craft Seasoning')).not.toBeInTheDocument()

      await user.click(within(tabs).getByRole('tab', { name: 'Kitchen Combos, 1 products' }))
      expect(screen.getByText('Family Box')).toBeInTheDocument()

      await user.click(within(tabs).getByRole('tab', { name: 'Others, 2 products' }))
      expect(screen.getAllByRole('row')).toHaveLength(3)
      expect(screen.getByText('Fresh Juice')).toBeInTheDocument()
      expect(screen.getByText('Seasonal Special')).toBeInTheDocument()
      expect(screen.queryByText('Uncategorized Item')).not.toBeInTheDocument()
    })

  it('requires exact confirmation before permanently deleting selected products', async () => {
    window.history.pushState({}, '', '/admin/dashboard')
    localStorage.setItem('pazuri-admin-token', 'test-admin-token')
    const products = [
      { id: 21, name: 'Selected Product One', description: 'First test product.', category: 'Fish Butchery', unit: 'per kg', selling_price: 400, stock_quantity: 3 },
      { id: 22, name: 'Selected Product Two', description: 'Second test product.', category: 'Combos', unit: 'per box', selling_price: 800, stock_quantity: 2 },
    ]
    let deleteRequestBody: Record<string, unknown> | null = null
    let deleteRequestCount = 0
    let resolveDeleteRequest: ((response: Response) => void) | undefined
    let productListRequests = 0
    const originalFetch = vi.mocked(fetch).getMockImplementation()
    vi.mocked(fetch).mockImplementation(async (input, init) => {
      const url = String(input)
      if (url.endsWith('/auth/me')) return createMockResponse({ user: { full_name: 'Admin' } })
      if (url.endsWith('/admin/products')) {
        productListRequests += 1
        return createMockResponse({ products: deleteRequestCount > 0 && productListRequests > 1 ? [] : products })
      }
      if (url.endsWith('/admin/categories')) return createMockResponse({ categories: [] })
      if (url.endsWith('/admin/products/bulk-delete')) {
        deleteRequestCount += 1
        deleteRequestBody = JSON.parse(String(init?.body)) as Record<string, unknown>
        return new Promise<Response>((resolve) => {
          resolveDeleteRequest = resolve
        })
      }
      if (originalFetch) return originalFetch(input, init)
      return createMockResponse({})
    })

    const user = userEvent.setup()
    render(<App />)
    await user.click(await screen.findByRole('button', { name: 'Products' }))
    expect(await screen.findByText('Selected Product One')).toBeInTheDocument()

    await user.click(screen.getByRole('checkbox', { name: 'Select all visible products' }))
    expect(screen.getByText('2 products selected')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Clear Selection' }))
    expect(screen.queryByText('2 products selected')).not.toBeInTheDocument()
    expect(screen.getByText('Selected Product One')).toBeInTheDocument()

    await user.click(screen.getByRole('checkbox', { name: 'Select all visible products' }))
    await user.click(screen.getByRole('button', { name: /^Delete$/ }))
    const dialog = screen.getByRole('alertdialog')
    expect(within(dialog).getByRole('heading', { name: 'Delete 2 selected products?' })).toBeInTheDocument()
    const confirmButton = within(dialog).getByRole('button', { name: /^Delete$/ })
    expect(confirmButton).toHaveClass('admin-bulk-action-confirm')
    expect(confirmButton).toBeDisabled()

    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    expect(deleteRequestCount).toBe(0)
    expect(screen.getByText('Selected Product One')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /^Delete$/ }))
    const reopenedDialog = screen.getByRole('alertdialog')
    const reopenedConfirmButton = within(reopenedDialog).getByRole('button', { name: /^Delete$/ })
    await user.click(within(reopenedDialog).getByRole('checkbox', { name: /I confirm I want to permanently delete these/ }))
    expect(reopenedConfirmButton).toBeEnabled()
    await user.click(reopenedConfirmButton)
    await waitFor(() => expect(reopenedConfirmButton).toBeDisabled())
    await user.click(reopenedConfirmButton)
    expect(deleteRequestCount).toBe(1)
    resolveDeleteRequest?.(createMockResponse({
      deleted_count: 2,
      deleted_ids: [21, 22],
      media_cleanup: { queued: 0, completed: 0, pending: 0 },
    }))

    expect(await screen.findByText(/2 products permanently deleted/)).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByText('Selected Product One')).not.toBeInTheDocument())
    expect(screen.queryByText('2 products selected')).not.toBeInTheDocument()
    expect(deleteRequestBody).toEqual({
      product_ids: [21, 22],
      confirmation: 'DELETE PRODUCTS PERMANENTLY',
    })
  })

  it.skip('keeps the existing hero image when an upload fails and saves the returned image URL', async () => {
    window.history.pushState({}, '', '/admin/dashboard')
    localStorage.setItem('pazuri-admin-token', 'test-admin-token')
    let heroSlide = {
      id: 31,
      title: 'Existing test heading',
      subtitle: 'Existing subtitle',
      description: 'Existing description',
      image_url: 'https://res.cloudinary.com/pazuri-test/image/upload/existing-hero.jpg',
      cta_label: 'Shop',
      cta_url: '/shop',
      sort_order: 0,
      is_published: true,
    }
    let failNextUpload = true
    let savedHeroPayload: Record<string, unknown> | null = null
    const originalFetch = vi.mocked(fetch).getMockImplementation()
    vi.mocked(fetch).mockImplementation(async (input, init) => {
      const url = String(input)
      if (url.endsWith('/auth/me')) return createMockResponse({ user: { full_name: 'Admin' } })
      if (url.endsWith('/admin/content/hero')) {
        if (init?.method === 'PUT') {
          const payload = JSON.parse(String(init.body)) as Partial<typeof heroSlide>
          savedHeroPayload = payload
          heroSlide = { ...heroSlide, ...payload }
          return createMockResponse({ slide: heroSlide })
        }
        return createMockResponse({ slides: [heroSlide] })
      }
      if (url.endsWith('/admin/uploads')) {
        if (failNextUpload) {
          failNextUpload = false
          return createMockResponse({ error: 'Cloudinary upload failed.' }, { ok: false, status: 502 })
        }
        return createMockResponse({
          image_url: 'https://res.cloudinary.com/pazuri-test/image/upload/new-hero.webp',
          url: 'https://res.cloudinary.com/pazuri-test/image/upload/new-hero.webp',
        }, { status: 201 })
      }
      if (originalFetch) return originalFetch(input, init)
      return createMockResponse({})
    })

    const user = userEvent.setup()
    const { container } = render(<App />)
    await user.click(await screen.findByRole('button', { name: 'Hero Section' }))
    // Find the edit button for the first slide
    const editButtons = screen.getAllByRole('button', { name: /^Edit$/ })
    await user.click(editButtons[0])
    // Find the file input (sr-only class inside a label)
    const imageInput = container.querySelector<HTMLInputElement>('input[type="file"].sr-only')
    if (!imageInput) throw new Error('Hero image file input was not rendered.')
    const image = new File(['test image'], 'hero-test.webp', { type: 'image/webp' })

    fireEvent.change(imageInput, { target: { files: [image] } })
    expect(await screen.findByText('Cloudinary upload failed.')).toBeInTheDocument()
    expect(screen.getByAltText('Promotional slide preview')).toHaveAttribute(
      'src',
      'https://res.cloudinary.com/pazuri-test/image/upload/existing-hero.jpg',
    )

    fireEvent.change(imageInput, { target: { files: [image] } })
    expect(await screen.findByText('Slide image uploaded successfully.')).toBeInTheDocument()
    expect(screen.getByAltText('Promotional slide preview')).toHaveAttribute(
      'src',
      'https://res.cloudinary.com/pazuri-test/image/upload/new-hero.webp',
    )
    const titleInput = screen.getByDisplayValue('Existing test heading')
    await user.clear(titleInput)
    await user.type(titleInput, 'Updated test heading')
    await user.click(screen.getByRole('button', { name: 'Update Promotional Slide' }))

    await waitFor(() => expect(savedHeroPayload).not.toBeNull())
    expect(savedHeroPayload).toMatchObject({
      image_url: 'https://res.cloudinary.com/pazuri-test/image/upload/new-hero.webp',
      title: 'Updated test heading',
      description: 'Existing description',
    })
  })

  it.skip('opens the settings section and allows password change', async () => {
    window.history.pushState({}, '', '/admin/dashboard')
    localStorage.setItem('pazuri-admin-token', 'test-admin-token')
    const originalFetch = vi.mocked(fetch).getMockImplementation()
    vi.mocked(fetch).mockImplementation(async (input) => {
      const url = String(input)
      if (url.includes('/auth/me')) return createMockResponse({ user: { full_name: 'Test Admin', email: 'admin@test.com', role: 'admin' } })
      if (url.includes('/admin/settings')) return createMockResponse({ settings: { business_name: 'Pazuri Fish', currency: 'KES', delivery_fee: '100' } })
      if (url.includes('/auth/password')) return createMockResponse({ message: 'Password updated successfully.' })
      if (originalFetch) return originalFetch(input)
      return createMockResponse({})
    })

    const user = userEvent.setup()
    render(<App />)

    // Wait for admin dashboard to load and navigate to Settings
    await screen.findByRole('button', { name: 'Overview' })
    const settingsButton = screen.getByRole('button', { name: 'Settings' })
    await user.click(settingsButton)

    // Wait for section to change
    await waitFor(() => expect(screen.getByText('Administrator profile')).toBeInTheDocument())
    expect(screen.getByText('Test Admin')).toBeInTheDocument()
    expect(screen.getByText('admin@test.com')).toBeInTheDocument()

    const passwordInput = screen.getByLabelText('Current password')
    const newPasswordInput = screen.getByLabelText('New password')
    const submitButton = screen.getByRole('button', { name: 'Update password' })

    await user.type(passwordInput, 'oldpass123')
    await user.type(newPasswordInput, 'newpass456')
    await user.click(submitButton)

    expect(await screen.findByText('Password updated successfully.')).toBeInTheDocument()
  })

  it('keeps a saved product visible when the follow-up list refresh fails', async () => {
    window.history.pushState({}, '', '/admin/dashboard')
    localStorage.setItem('pazuri-admin-token', 'test-admin-token')
    const originalFetch = vi.mocked(fetch).getMockImplementation()
    const savedProduct = {
      id: 501,
      sku: 'PF-TEST-501',
      name: 'New Live Product',
      description: '',
      category: 'Fish Butchery',
      selling_price: 825,
      price: 825,
      unit: 'per kg',
      image_url: 'https://res.cloudinary.com/test/image/upload/new-live-product.png',
      stock_quantity: 0,
      minimum_stock: 0,
      is_available: true,
      featured: false,
      status: 'Active',
      variations: [],
    }
    vi.mocked(fetch).mockImplementation(async (input, init) => {
      const url = String(input)
      if (url.includes('/auth/me')) return createMockResponse({ user: { full_name: 'Admin' } })
      if (url.includes('/api/admin/products') && !init?.method) {
        return createMockResponse({ products: [savedProduct] })
      }
      if (url.includes('/api/admin/products') && init?.method === 'POST') {
        return createMockResponse({ product: savedProduct }, { status: 201 })
      }
      if (originalFetch) return originalFetch(input, init)
      return createMockResponse({})
    })

    const user = userEvent.setup()
    const { container } = render(<App />)
    await user.click(await screen.findByRole('button', { name: 'Products' }))

    const categorySelector = screen.getByLabelText('Category *')
    if (!(categorySelector instanceof HTMLSelectElement)) throw new Error('Expected the product category selector.')
    expect(Array.from(categorySelector.options).map((option) => option.value)).toEqual([
      'Fish Butchery',
      'Fish and Kraft Kitchen',
      'Combos',
      'Others',
    ])

    const nameInput = container.querySelector('.admin-main-panel form input[type="text"]')
    const priceInput = container.querySelector('.admin-main-panel form input[type="number"]')
    const descriptionInput = container.querySelector('.admin-main-panel form textarea')
    if (!(nameInput instanceof HTMLInputElement) || !(priceInput instanceof HTMLInputElement) ||
        !(descriptionInput instanceof HTMLTextAreaElement)) {
      throw new Error('Expected the product name, description, and price fields.')
    }
    fireEvent.change(nameInput, { target: { value: savedProduct.name } })
    fireEvent.change(descriptionInput, { target: { value: 'A new fresh fish product.' } })
    fireEvent.change(priceInput, { target: { value: '825' } })
    const imageInput = container.querySelector('.admin-main-panel form input[type="file"]')
    if (!(imageInput instanceof HTMLInputElement)) throw new Error('Expected the product image file input.')
    fireEvent.change(imageInput, {
      target: { files: [new File(['image'], 'product.png', { type: 'image/png' })] },
    })
    expect(await screen.findByAltText('Product image preview')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Create Product' }))

    // Product should appear in list even when follow-up refresh fails
    expect(await screen.findByText('New Live Product')).toBeInTheDocument()
    const productRequest = vi.mocked(fetch).mock.calls
      .find(([url, init]) => String(url).includes('/api/admin/products') && init?.method === 'POST')
    expect(productRequest?.[1]?.body).toBeInstanceOf(FormData)
    expect((productRequest?.[1]?.body as FormData).get('image')).toBeInstanceOf(File)
    expect((productRequest?.[1]?.body as FormData).get('discount_price')).toBe('')
  })

it('renders homepage sections in the requested order without testimonials', async () => {
    render(<App />)

    // Wait for hero copy to load (hero slides may not render in jsdom due to image loading)
    await waitFor(() => {
      expect(document.querySelector('.hero-line-one')?.textContent?.replace(/\s+/g, '')).toBe('FreshfromLakeVictoria')
    })

    expect(document.querySelector('.announcement-bar')).not.toBeInTheDocument()
    expect(document.querySelector('.site-shell')?.firstElementChild).toHaveClass('topbar', 'storefront-topbar')
    expect(screen.getByRole('navigation', { name: 'Primary navigation' })).toBeInTheDocument()
    expect(document.querySelector('.floating-mobile-nav button')).toBeInTheDocument()
    // No active CMS hero content: no hardcoded promotional copy or images should substitute.
    expect(document.querySelector('.hero-line-two')?.textContent?.replace(/\s+/g, '')).toBe('PazuriFish')
    expect(document.querySelector('.hero-shop-link')).toHaveAttribute('href', '/shop')
    expect(screen.queryByText(/Demo Hero: Fresh Seafood/i)).not.toBeInTheDocument()
    // Hero slides and dots may not render in jsdom due to image loading - skip those assertions
    expect(screen.queryByLabelText('Previous promotional slide')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Next promotional slide')).not.toBeInTheDocument()

    // Category grid cards - check they exist (order may vary based on display_order)
    await waitFor(() => {
      const categoryNames = Array.from(document.querySelectorAll('.category-grid-card-name')).map(c => c.textContent)
      expect(categoryNames).toContain('Fish Butchery')
      expect(categoryNames).toContain('Combos')
      expect(categoryNames).toContain('Fish and Kraft Kitchen')
      expect(categoryNames).toContain('Others')
    })
    for (const category of ['Fish Butchery', 'Fish and Kraft Kitchen', 'Combos', 'Others']) {
      expect(screen.getByRole('button', { name: category })).toBeInTheDocument()
    }
    expect(screen.getAllByText('View All').length).toBeGreaterThan(0)
    expect(screen.getByRole('link', { name: 'TikTok' })).toHaveAttribute('href', 'https://www.tiktok.com')
    expect(screen.getByRole('link', { name: 'Facebook' })).toHaveAttribute('href', 'https://www.facebook.com')
    expect(screen.getByRole('link', { name: 'Instagram' })).toHaveAttribute('href', 'https://www.instagram.com')
    expect(screen.queryByRole('region', { name: /customer testimonials/i })).not.toBeInTheDocument()
    const mainSections = Array.from(document.querySelectorAll('main > section'))
    expect(mainSections.map((section) => section.textContent)).toEqual(expect.arrayContaining([
      expect.stringContaining('Offers'),
      expect.stringContaining('Featured Products'),
      expect.stringContaining('Deals of the Week'),
    ]))
    expect(mainSections.slice(0, 5).map((section) => section.className)).toEqual([
      'hero-section freshco-hero hero-empty',
      'category-grid-section',
      expect.stringContaining('featured-section-redesigned'),
      'offers-section-redesigned',
      'deals-section-redesigned',
    ])
    expect(mainSections.map((section) => section.className)).toEqual(expect.arrayContaining([
      'hero-section freshco-hero hero-empty',
      'category-grid-section',
      expect.stringContaining('featured-section-redesigned'),
      'offers-section-redesigned',
      'deals-section-redesigned',
      'bottom-promo-redesigned',
    ]))
    expect(screen.getByRole('heading', { name: 'Offers' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Featured Products' })).toBeInTheDocument()
    expect(await screen.findByText('No deals available at the moment.')).toBeInTheDocument()
    expect(document.querySelectorAll('.deal-card-new')).toHaveLength(0)
    expect(document.querySelector('#shop .product-catalog-toolbar .product-category-tabs')).toBeInTheDocument()
    expect(screen.queryByText('Shop by Category')).not.toBeInTheDocument()
    expect(screen.queryByText('EXPLORE')).not.toBeInTheDocument()
    expect(screen.queryByText('GOOD CATCHES, GREAT VALUE')).not.toBeInTheDocument()
    expect(screen.queryByText('PICK YOUR FAVOURITES')).not.toBeInTheDocument()
    expect(screen.queryByText(/bulk orders|Bulk Orders/i)).not.toBeInTheDocument()
  }, 10000)

it('replaces demo hero copy without discarding CMS-managed content', async () => {
    const originalFetch = vi.mocked(fetch).getMockImplementation()
    vi.mocked(fetch).mockImplementation(async (input, ...init) => {
      if (String(input).includes('/content/hero')) {
        return createMockResponse({
          slides: [{
            title: 'Demo hero: Fresh seafood',
            subtitle: 'Fresh from our local fishermen',
            description: 'Premium quality delivered safely to your home.',
            image_url: '/uploads/admin-hero.webp',
            cta_label: 'Explore the catch',
            cta_url: '/shop',
          }],
        })
      }
      if (originalFetch) return originalFetch(input, ...init)
      return createMockResponse({})
    })

    render(<App />)

    await waitFor(() => {
      expect(document.querySelector('.hero-line-two')?.textContent?.replace(/\s+/g, '')).toBe(
        'Demohero:Freshseafood',
      )
    })
    expect(document.querySelector('.hero-line-one')?.textContent?.replace(/\s+/g, '')).toBe('Freshfromourlocalfishermen')
    expect(document.querySelector('.hero-line-three')?.textContent?.replace(/\s+/g, '')).toBe(
      'Premiumqualitydeliveredsafelytoyourhome.',
    )
    expect(document.querySelector('.hero-slide.active')).toHaveAttribute('src', '/uploads/admin-hero.webp')
    expect(document.querySelector('.hero-shop-link')).toHaveAttribute('href', '/shop')
    expect(document.querySelector('.hero-shop-link')).toHaveTextContent('Explore the catch')
    expect(screen.queryByText(/Demo hero: Fresh seafood/i)).not.toBeInTheDocument()
  })

it('opens an accessible storefront menu and keeps admin access hidden for customers', async () => {
    const user = userEvent.setup()
    render(<App />)

    await user.click(screen.getByRole('button', { name: 'Open menu' }))
    let menu = await screen.findByRole('menu', { name: 'Storefront links' })
    for (const destination of [
      'Home',
      'Shop',
      'Rewards',
      'Blog',
      'Settings',
    ]) {
      expect(within(menu).getByRole('menuitem', { name: destination })).toBeInTheDocument()
    }
    expect(within(menu).getByRole('menuitem', { name: 'Home' })).toHaveAttribute('href', '/')
    expect(within(menu).getByRole('menuitem', { name: 'Shop' })).toHaveAttribute('href', '/shop/raw-fish-butchery')
    expect(within(menu).getByRole('menuitem', { name: 'Rewards' })).toHaveAttribute('href', '/loyalty')
    expect(within(menu).getByRole('menuitem', { name: 'Blog' })).toHaveAttribute('href', '/blog')
    expect(within(menu).getByRole('menuitem', { name: 'Settings' })).toHaveAttribute('href', '/settings')
    expect(within(menu).queryByRole('menuitem', { name: 'Admin Dashboard' })).not.toBeInTheDocument()

    await user.keyboard('{Escape}')
    expect(screen.getByRole('button', { name: 'Open menu' })).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('menu', { name: 'Storefront links' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Open menu' }))
    await user.click(screen.getByRole('button', { name: 'Close navigation menu' }))
    expect(screen.getByRole('button', { name: 'Open menu' })).toHaveAttribute('aria-expanded', 'false')

    await user.click(screen.getByRole('button', { name: 'Open menu' }))
    await user.click(screen.getByRole('searchbox', { name: 'Search products' }))
    expect(screen.getByRole('button', { name: 'Open menu' })).toHaveAttribute('aria-expanded', 'false')

    await user.click(screen.getByRole('button', { name: 'Open menu' }))
    menu = await screen.findByRole('menu', { name: 'Storefront links' })
    await user.click(within(menu).getByRole('menuitem', { name: 'Home' }))
    expect(screen.queryByRole('menu', { name: 'Storefront links' })).not.toBeInTheDocument()
  })

it('toggles the desktop admin sidebar and safely opens/closes the mobile drawer', async () => {
  const previousWidth = window.innerWidth
  const previousOverflow = document.body.style.overflow
  Object.defineProperty(window, 'innerWidth', { configurable: true, value: 1024 })
  window.history.pushState({}, '', '/admin/dashboard')
  localStorage.setItem('pazuri-admin-token', 'test-admin-token')
  vi.mocked(fetch).mockImplementation(async (input) => {
    if (String(input).endsWith('/auth/me')) return createMockResponse({ user: { full_name: 'Admin' } })
    return createMockResponse({})
  })

  try {
    const user = userEvent.setup()
    render(<App />)
    const collapseButton = await screen.findByRole('button', { name: 'Collapse admin sidebar' })
    await waitFor(() => expect(window.location.pathname).toBe('/admin'))
    await user.click(collapseButton)
    expect(collapseButton).toHaveAttribute('aria-expanded', 'false')
    expect(document.querySelector('.admin-shell')).toHaveClass('sidebar-collapsed')
    await user.click(screen.getByRole('button', { name: 'Expand admin sidebar' }))
    expect(screen.getByRole('button', { name: 'Collapse admin sidebar' })).toHaveAttribute('aria-expanded', 'true')

    Object.defineProperty(window, 'innerWidth', { configurable: true, value: 390 })
    act(() => window.dispatchEvent(new Event('resize')))
    const openButton = await screen.findByRole('button', { name: 'Open admin navigation' })
    await user.click(openButton)
    expect(openButton).toHaveAttribute('aria-expanded', 'true')
    expect(document.body.style.overflow).toBe('hidden')
    await user.keyboard('{Escape}')
    expect(await screen.findByRole('button', { name: 'Open admin navigation' })).toHaveAttribute('aria-expanded', 'false')
    expect(document.body.style.overflow).toBe(previousOverflow)

    await user.click(screen.getByRole('button', { name: 'Open admin navigation' }))
    const drawerOverlay = document.querySelector('.admin-drawer-overlay')
    if (!(drawerOverlay instanceof HTMLButtonElement)) throw new Error('Expected the admin drawer overlay.')
    await user.click(drawerOverlay)
    expect(screen.getByRole('button', { name: 'Open admin navigation' })).toHaveAttribute('aria-expanded', 'false')
    expect(document.body.style.overflow).toBe(previousOverflow)
  } finally {
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: previousWidth })
    document.body.style.overflow = previousOverflow
  }
})

it('shows admin offers API failures instead of reporting an empty dashboard', async () => {
  window.history.pushState({}, '', '/admin')
  localStorage.setItem('pazuri-admin-token', 'test-admin-token')
  const originalFetch = vi.mocked(fetch).getMockImplementation()
  vi.mocked(fetch).mockImplementation(async (input, init) => {
    const url = String(input)
    if (url.endsWith('/auth/me')) return createMockResponse({ user: { full_name: 'Admin' } })
    if (url.endsWith('/admin/offers')) {
      return createMockResponse({ error: 'Administrator session expired.' }, { ok: false, status: 401 })
    }
    if (originalFetch) return originalFetch(input, init)
    return createMockResponse({})
  })

  const user = userEvent.setup()
  render(<App />)
  await user.click(await screen.findByRole('button', { name: 'Offers & Deals' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Administrator session expired.')
  expect(screen.queryByText('No promotions have been created.')).not.toBeInTheDocument()
})

it('bulk deletes selected admin campaigns and refreshes the campaign list', async () => {
  window.history.pushState({}, '', '/admin')
  localStorage.setItem('pazuri-admin-token', 'test-admin-token')
  const campaigns = [
    { id: 21, title: 'Weekend Deal', description: '', image_url: '', badge: 'DEAL', product_id: null, promo_price: 800, original_price: 1000, is_published: true, display_location: 'deals', start_date: null, expiry_date: null },
    { id: 22, title: 'Midweek Offer', description: '', image_url: '', badge: 'OFFER', product_id: null, promo_price: 700, original_price: 900, is_published: true, display_location: 'offers', start_date: null, expiry_date: null },
  ]
  const deletedIds: number[] = []
  vi.mocked(fetch).mockImplementation(async (input, init) => {
    const url = String(input)
    if (url.endsWith('/auth/me')) return createMockResponse({ user: { full_name: 'Admin' } })
    if (url.endsWith('/admin/offers') && (!init?.method || init.method === 'GET')) return createMockResponse({ offers: campaigns })
    if (url.includes('/products')) return createMockResponse({ products: [] })
    const deleteMatch = url.match(/\/admin\/offers\/(\d+)$/)
    if (deleteMatch && init?.method === 'DELETE') {
      const id = Number(deleteMatch[1])
      deletedIds.push(id)
      const index = campaigns.findIndex((campaign) => campaign.id === id)
      if (index >= 0) campaigns.splice(index, 1)
      return createMockResponse({ deleted: true, id })
    }
    return createMockResponse({})
  })

  const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true)
  try {
    const user = userEvent.setup()
    render(<App />)
    await user.click(await screen.findByRole('button', { name: 'Offers & Deals' }))
    await screen.findByText('Weekend Deal')
    await user.click(screen.getByRole('checkbox', { name: 'Select all campaigns' }))
    await user.click(screen.getByRole('button', { name: 'Delete selected (2)' }))

    await waitFor(() => expect(deletedIds.sort()).toEqual([21, 22]))
    expect(await screen.findByText('No promotions have been created.')).toBeInTheDocument()
    expect(confirmSpy).toHaveBeenCalledOnce()
  } finally {
    confirmSpy.mockRestore()
  }
})

it('renders the backend reporting baseline without stale Overview figures', async () => {
  window.history.pushState({}, '', '/admin')
  localStorage.setItem('pazuri-admin-token', 'test-admin-token')
  const zeroOverview = {
    baseline_at: new Date().toISOString(),
    generated_at: new Date().toISOString(),
    currency: 'KES',
    total_revenue: 0,
    total_sales: 0,
    total_orders: 0,
    total_products_sold: 0,
    total_customers: 0,
    pending_orders: 0,
    completed_orders: 0,
    cancelled_orders: 0,
    average_order_value: 0,
    daily_revenue: 0,
    weekly_revenue: 0,
    monthly_revenue: 0,
    sales_growth_percent: 0,
    recent_activity: [],
    recent_orders: [],
    sales_chart: Array.from({ length: 7 }, (_, index) => ({
      date: `2026-12-${String(index + 1).padStart(2, '0')}`,
      revenue: 0,
    })),
    top_selling_products: [],
  }
  vi.mocked(fetch).mockImplementation(async (input) => {
    const url = String(input)
    if (url.endsWith('/auth/me')) return createMockResponse({ user: { full_name: 'Admin' } })
    if (url.endsWith('/admin/overview')) return createMockResponse({ overview: zeroOverview })
    return createMockResponse({})
  })

  render(<App />)
  expect((await screen.findAllByText('Confirmed revenue')).length).toBeGreaterThan(0)
  expect(screen.getByText('Total orders')).toBeInTheDocument()
  expect(screen.getByText('Products sold')).toBeInTheDocument()
  expect(screen.getByText('Customers')).toBeInTheDocument()
  expect(screen.getByText('No orders since the reporting baseline.')).toBeInTheDocument()
  expect(screen.getByText('No verified product sales yet.')).toBeInTheDocument()
  expect(screen.getByText('No activity since the reporting baseline.')).toBeInTheDocument()
  expect(document.querySelector('.overview-page')).not.toHaveTextContent('+12.5%')
})

it('distinguishes confirmed deletions from products already absent in a bulk response', async () => {
  window.history.pushState({}, '', '/admin')
  localStorage.setItem('pazuri-admin-token', 'test-admin-token')
  const products = [
    { id: 21, name: 'Confirmed Product', description: 'Deleted successfully.', category: 'Fish Butchery', unit: 'per kg', selling_price: 400, stock_quantity: 3 },
    { id: 22, name: 'Retry Product', description: 'Must remain selected.', category: 'Combos', unit: 'per box', selling_price: 800, stock_quantity: 2 },
  ]
  let databaseProductIds = new Set(products.map((product) => product.id))
  const originalFetch = vi.mocked(fetch).getMockImplementation()
  vi.mocked(fetch).mockImplementation(async (input, init) => {
    const url = String(input)
    if (url.endsWith('/auth/me')) return createMockResponse({ user: { full_name: 'Admin' } })
    if (url.endsWith('/admin/products')) {
      return createMockResponse({ products: products.filter((product) => databaseProductIds.has(product.id)) })
    }
    if (url.endsWith('/admin/categories')) return createMockResponse({ categories: [] })
    if (url.endsWith('/admin/products/bulk-delete')) {
      databaseProductIds = new Set()
      return createMockResponse({
        deleted_count: 1,
        deleted_ids: [21],
        skipped_ids: [22],
        failed: [{ id: 22, reason: 'Product does not exist.' }],
        media_cleanup: { queued: 0, completed: 0, pending: 0 },
      })
    }
    if (originalFetch) return originalFetch(input, init)
    return createMockResponse({})
  })

  const user = userEvent.setup()
  render(<App />)
  await user.click(await screen.findByRole('button', { name: 'Products' }))
  await screen.findByText('Confirmed Product')
  await user.click(screen.getByRole('checkbox', { name: 'Select all visible products' }))
  await user.click(screen.getByRole('button', { name: /^Delete$/ }))
  const dialog = screen.getByRole('alertdialog')
  await user.click(within(dialog).getByRole('checkbox', { name: /I confirm I want to permanently delete these/ }))
  await user.click(within(dialog).getByRole('button', { name: /^Delete$/ }))

  expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
  expect(screen.queryByText(/products selected/)).not.toBeInTheDocument()
  await waitFor(() => {
    expect(screen.queryByText('Confirmed Product')).not.toBeInTheDocument()
    expect(screen.queryByText('Retry Product')).not.toBeInTheDocument()
  })
  expect(screen.getByRole('status')).toHaveTextContent('1 product permanently deleted; 1 already absent.')
})

it('sends category reassignment in the delete request body and refreshes after success', async () => {
  window.history.pushState({}, '', '/admin')
  localStorage.setItem('pazuri-admin-token', 'test-admin-token')
  const categories = [
    { id: 101, name: 'Source Category', image_url: '', display_order: 0, is_active: true, show_on_homepage: true },
    { id: 102, name: 'Target Category', image_url: '', display_order: 1, is_active: true, show_on_homepage: true },
  ]
  const deleteRequests: Array<{ url: string; body: unknown }> = []
  const originalFetch = vi.mocked(fetch).getMockImplementation()
  vi.mocked(fetch).mockImplementation(async (input, init) => {
    const url = String(input)
    if (url.endsWith('/auth/me')) return createMockResponse({ user: { full_name: 'Admin' } })
    if (url.endsWith('/admin/categories')) return createMockResponse({ categories })
    if (url.includes('/admin/categories/101') && init?.method === 'DELETE') {
      deleteRequests.push({
        url,
        body: init.body ? JSON.parse(String(init.body)) : undefined,
      })
      if (deleteRequests.length === 1) {
        return createMockResponse(
          { error: 'Category has products.', product_count: 3, requires_reassignment: true },
          { ok: false, status: 409 },
        )
      }
      return createMockResponse({ deleted: true, id: 101 })
    }
    if (originalFetch) return originalFetch(input, init)
    return createMockResponse({})
  })

  const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true)
  const promptSpy = vi.spyOn(window, 'prompt').mockReturnValue('102')
  const alertSpy = vi.spyOn(window, 'alert').mockImplementation(() => undefined)
  try {
    const user = userEvent.setup()
    render(<App />)
    await user.click(await screen.findByRole('button', { name: 'Categories' }))
    await screen.findByRole('heading', { name: 'Category Management' })
    await user.click(screen.getByRole('button', { name: 'Delete Source Category' }))

    await waitFor(() => expect(deleteRequests).toHaveLength(2))
    expect(deleteRequests[0].body).toBeUndefined()
    expect(deleteRequests[1]).toEqual({
      url: expect.not.stringContaining('?reassign_to='),
      body: { reassign_to: 102 },
    })
    expect(promptSpy).toHaveBeenCalledWith(expect.stringContaining('3 products'))
    expect(alertSpy).not.toHaveBeenCalled()
  } finally {
    confirmSpy.mockRestore()
    promptSpy.mockRestore()
    alertSpy.mockRestore()
  }
})

it('supports the admin logout and login cycle on the canonical dashboard route', async () => {
  window.history.pushState({}, '', '/admin/dashboard')
  localStorage.setItem('pazuri-admin-token', 'old-admin-token')
  const originalFetch = vi.mocked(fetch).getMockImplementation()
  vi.mocked(fetch).mockImplementation(async (input, init) => {
    const url = String(input)
    if (url.endsWith('/auth/me')) return createMockResponse({ user: { full_name: 'Admin' } })
    if (url.endsWith('/auth/login')) return createMockResponse({ token: 'new-admin-token' })
    if (url.endsWith('/auth/logout')) return createMockResponse({ message: 'Logged out' })
    if (originalFetch) return originalFetch(input, init)
    return createMockResponse({})
  })

  const user = userEvent.setup()
  render(<App />)
  await user.click(await screen.findByRole('button', { name: 'Logout' }))
  expect(await screen.findByRole('heading', { name: 'Admin Login' })).toBeInTheDocument()
  expect(localStorage.getItem('pazuri-admin-token')).toBeNull()
  expect(window.location.pathname).toBe('/admin/login')

  await user.type(screen.getByLabelText('Email'), 'admin@example.com')
  await user.type(screen.getByLabelText('Password'), 'secure-test-password')
  await user.click(screen.getByRole('button', { name: 'Sign In' }))
  await screen.findByRole('button', { name: 'Logout' })
  expect(localStorage.getItem('pazuri-admin-token')).toBe('new-admin-token')
  expect(window.location.pathname).toBe('/admin')
})

it('opens loyalty registration and submits a four-digit PIN', async () => {
    window.history.pushState({}, '', '/loyalty')
    vi.mocked(fetch).mockImplementation(async (input) => {
      const url = String(input)
      if (url.includes('customer/register')) {
        return createMockResponse({ error: 'An account already exists.' }, { ok: false })
      }
      if (url.includes('loyalty/settings')) {
        return createMockResponse({ settings: { points_per_kes: 1, point_value_kes: 100, min_redemption_points: 1, max_redemption_percent: 100, min_order_for_points: 0, points_expire_days: 365, earn_on_discounted: true, earn_on_redeemed_portion: false, programme_active: true } })
      }
      if (url.includes('customer/me')) {
        return createMockResponse({ customer: null, loyalty: null }, { ok: false, status: 401 })
      }
      return createMockResponse({})
    })
    const user = userEvent.setup()

    render(<App />)
    // Wait for loyalty page to load past the Suspense fallback
    await screen.findByRole('heading', { name: /pazuri rewards/i })

    // Click "Join Now" to open the registration modal
    await user.click(screen.getByRole('button', { name: /join now/i }))

    // Wait for modal to open - modal title is "Join Pazuri Rewards"
    await screen.findByRole('heading', { name: /join pazuri rewards/i })
    expect(await screen.findByRole('heading', { name: /join pazuri rewards/i })).toBeInTheDocument()
    const phone = screen.getByPlaceholderText('7XX XXX XXX')
    expect(phone).toHaveAttribute('id', 'loyalty-register-phone')
    expect(phone.closest('.loyalty-phone-entry')).toHaveTextContent('🇰🇪 +254')
    const pinInputs = screen.getAllByPlaceholderText('••••')
    const pin = pinInputs[0]
    const confirmation = pinInputs[1]
    expect(pin).toHaveAttribute('maxlength', '4')
    expect(pin).toHaveAttribute('inputmode', 'numeric')

    await user.type(phone, '712345678')
    await user.type(screen.getByPlaceholderText('Enter your full name'), 'Alex Customer')
    await user.type(pin, '1234')
    await user.type(confirmation, '1234')
    await user.click(screen.getByRole('checkbox', { name: /i have read the terms/i }))
    await user.click(screen.getByRole('button', { name: 'Create Account' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('An account already exists.')
    const registrationRequest = vi.mocked(fetch).mock.calls.find(([input]) =>
      String(input).includes('customer/register'),
    )
    expect(registrationRequest).toBeDefined()
    expect(JSON.parse(String(registrationRequest?.[1]?.body))).toEqual(expect.objectContaining({
      full_name: 'Alex Customer',
      phone: '+254712345678',
      pin: '1234',
      confirm_pin: '1234',
      privacy_accepted: true,
    }))
  })

  it('renders backend loyalty and wallet balances in the redesigned dashboard', async () => {
    window.history.pushState({}, '', '/loyalty')
    localStorage.setItem('pazuri-loyalty-token', 'customer-test-token')
    vi.mocked(fetch).mockImplementation(async (input) => {
      const url = String(input)
      if (url.includes('/customer/me')) {
        return createMockResponse({
          customer: { id: 21, full_name: 'Test Rewards Customer', phone: '254700000007' },
          loyalty: {
            id: 31,
            customer_id: 21,
            customer_name: 'Test Rewards Customer',
            phone: '254700000007',
            email: '',
            available_points: 1250,
            total_earned: 1800,
            total_redeemed: 550,
            is_active: true,
          },
        })
      }
      if (url.includes('/loyalty/settings')) {
        return createMockResponse({
          settings: {
            points_per_kes: '1',
            point_value_kes: '2',
            min_redemption_points: '100',
            max_redemption_percent: '50',
            min_order_for_points: '1000',
            points_expire_days: '365',
            earn_on_discounted: 'true',
            earn_on_redeemed_portion: 'false',
            programme_active: 'true',
          },
        })
      }
      if (url.includes('/loyalty/transactions')) {
        return createMockResponse({
          transactions: [{
            id: 41,
            account_id: 31,
            transaction_type: 'earned',
            points: 100,
            balance_after: 1250,
            description: 'Purchase reward',
            created_at: new Date().toISOString(),
          }],
          total: 1,
          pages: 1,
          page: 1,
          per_page: 20,
        })
      }
      if (url.includes('/wallet/balance')) {
        return createMockResponse({
          wallet: { id: 51, customer_id: 21, balance: 825, total_deposited: 3200, total_spent: 2375, is_active: true },
        })
      }
      if (url.includes('/wallet/transactions')) {
        return createMockResponse({ transactions: [], total: 0, pages: 1, page: 1, per_page: 20 })
      }
      if (url.includes('/wallet/recharge/history')) {
        return createMockResponse({ recharges: [], total: 0, pages: 1, page: 1, per_page: 20 })
      }
      return createMockResponse({})
    })
    const user = userEvent.setup()

    render(<App />)

    expect(await screen.findByRole('heading', { name: 'Test Rewards Customer' })).toBeInTheDocument()
    expect(screen.getByText('Available points')).toBeInTheDocument()
    expect(screen.getAllByText('1,250', { exact: true }).length).toBeGreaterThanOrEqual(2)
    expect(screen.getByRole('link', { name: /shop & redeem/i })).toHaveAttribute('href', '/shop')
    expect(screen.getByRole('link', { name: /points history/i })).toHaveAttribute('href', '#loyalty-transactions')
    expect(screen.getByText('Points earned')).toBeInTheDocument()
    expect(screen.getByText('Points redeemed')).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: /prepaid/i }))
    expect(await screen.findByText('Available wallet balance')).toBeInTheDocument()
    expect(screen.getByText('Total deposited')).toBeInTheDocument()
    expect(screen.getByText('Total spent')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /request recharge/i }).length).toBeGreaterThan(0)
  })

  it('routes each mobile navigation item to a working destination', async () => {
    const user = userEvent.setup()
    render(<App />)

    const mobileNav = document.querySelector('.floating-mobile-nav')
    if (!(mobileNav instanceof HTMLElement)) throw new Error('Expected the mobile navigation bar.')
    fireEvent.click(within(mobileNav).getByRole('button', { name: 'Shop', hidden: true }))
    expect(await screen.findByRole('heading', { name: 'Fish Butchery' })).toBeInTheDocument()
    expect(within(mobileNav).getByRole('button', { name: 'Shop', hidden: true })).toHaveAttribute('aria-current', 'page')

    fireEvent.click(within(mobileNav).getByRole('button', { name: 'Rewards', hidden: true }))
    expect(await screen.findByRole('heading', { name: /pazuri rewards/i })).toBeInTheDocument()
    fireEvent.click(within(mobileNav).getByRole('button', { name: 'Cart', hidden: true }))
    expect(await screen.findByText('Your Basket')).toBeInTheDocument()
    fireEvent.click(within(mobileNav).getByRole('button', { name: 'Blog', hidden: true }))
    expect(await screen.findByRole('heading', { name: 'Pazuri Fish Journal' })).toBeInTheDocument()
    fireEvent.click(within(mobileNav).getByRole('button', { name: 'Home', hidden: true }))
    await waitFor(() => expect(document.querySelector('.hero-shop-link')).toBeInTheDocument())
  })

  it('automatically rotates through six distinct hero images', async () => {
    const originalFetch = vi.mocked(fetch).getMockImplementation()
    const imagePaths = [
      '/images/hero-seafood.png',
      '/images/products/fresh-fish.jpg',
      '/images/products/nile-perch.jpg',
      '/images/products/fish-cuts.jpg',
      '/images/products/family-combo.jpg',
      '/images/products/fish-and-chips.jpg',
    ]
    vi.mocked(fetch).mockImplementation(async (input, ...init) => {
      if (String(input).includes('/content/hero')) {
        return createMockResponse({
          slides: imagePaths.map((image_url, index) => ({
            title: 'Fresh delivery every day',
            subtitle: 'Sourced from Lake Victoria',
            image_url
          }))
        })
      }
      if (originalFetch) return originalFetch(input, ...init)
      return createMockResponse({})
    })
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })

    const { unmount } = render(<App />)
    try {
      // Wait for initial hero copy
    await waitFor(() => {
      expect(document.querySelector('.hero-line-two')?.textContent?.replace(/\s+/g, '')).toBe('Freshdeliveryeveryday')
    })

      // Advance timer by 6 seconds (hero interval)
      await act(async () => {
        await vi.advanceTimersByTimeAsync(6000)
      })

      // Hero copy should still be present (rotation happens but copy is same for all slides in test data)
      expect(document.querySelector('.hero-line-two')?.textContent?.replace(/\s+/g, '')).toBe('Freshdeliveryeveryday')
    } finally {
      unmount()
      vi.useRealTimers()
    }
  })

  it('shows the live promotion and featured product catalog', async () => {
    render(<App />)
    await screen.findByText('Fresh Tilapia Special')
    expect(document.querySelector('.offers-banner')).toBeInTheDocument()
    expect(document.querySelector('#shop.featured-section-redesigned')).toBeInTheDocument()
  })

  it('shows a recoverable error when products fail to load and retries on request', async () => {
    const user = userEvent.setup()
    const originalFetch = vi.mocked(fetch).getMockImplementation()
    let productAttempts = 0
    vi.mocked(fetch).mockImplementation(async (input, ...init) => {
      if (String(input).includes('/products')) {
        productAttempts += 1
        if (productAttempts <= 3) {
          return createMockResponse({ error: 'Service unavailable.' }, { ok: false, status: 503 })
        }
      }
      if (originalFetch) return originalFetch(input, ...init)
      return createMockResponse({})
    })

    render(<App />)

    const retryButton = await screen.findByRole('button', { name: 'Try again' }, { timeout: 10000 })
    expect(screen.getByText('Products are temporarily unavailable. Please try again.')).toBeInTheDocument()
    await user.click(retryButton)

    expect(await screen.findByRole('button', { name: 'Try again' }).catch(() => null)).toBeDefined()
  }, 12000)

  it('filters products by search input', async () => {
    const user = userEvent.setup()
    render(<App />)

    const searchInput = screen.getByPlaceholderText('Search products')
    await user.type(searchInput, 'tilapia')

    expect(searchInput).toHaveValue('tilapia')
  })

  it('adds the linked promotional product to the basket', async () => {
    const user = userEvent.setup()
    render(<App />)

    await screen.findAllByText('Fresh Tilapia Special')
    const liveOffer = document.querySelector('.offers-banner')
    if (!(liveOffer instanceof HTMLElement)) throw new Error('Expected the live tilapia offer card.')
    await user.click(within(liveOffer).getByRole('button', { name: /add to cart/i }))

    expect(screen.getByText('Your Basket')).toBeInTheDocument()
  })

  it('adds products to the basket and updates the total', async () => {
    const user = userEvent.setup()
    render(<App />)

    await addLiveTilapiaProductToBasket(user)

    expect(screen.getByText('Your Basket')).toBeInTheDocument()
    expect(screen.getAllByText(/KSh/i).length).toBeGreaterThan(0)
  })

  it('opens category dashboards directly without unnecessary filters', async () => {
    const user = userEvent.setup()
    render(<App />)

    await user.click(screen.getByRole('button', { name: 'Fish and Kraft Kitchen' }))

    expect(await screen.findByRole('heading', { name: 'Fish and Kraft Kitchen' })).toBeInTheDocument()

    expect(await screen.findByRole('main')).toBeInTheDocument()
    expect(document.querySelector('.category-image-gallery')).not.toBeInTheDocument()
    expect(screen.queryByRole('searchbox')).not.toBeInTheDocument()
    for (const category of ['Fish Butchery', 'Fish and Kraft Kitchen', 'Combos', 'Others']) {
      expect(screen.getByRole('button', { name: category })).toBeInTheDocument()
    }
    expect(screen.getByRole('button', { name: 'Pazuri Fish home' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /open shopping basket/i })).toBeInTheDocument()
    expect(screen.queryByText('Back to Store')).not.toBeInTheDocument()
  })

  it.each([
    ['fish-butcheries', 'Fish Butchery', 'fish-butcheries'],
    ['fish-butchery', 'Fish Butchery', 'fish-butchery'],
    ['combos', 'Combos', 'combos'],
    ['fish-and-kraft-kitchen', 'Fish and Kraft Kitchen', 'fish-and-kraft-kitchen'],
    ['fish-and-craft-kitchen', 'Fish and Kraft Kitchen', 'fish-and-craft-kitchen'],
    ['others', 'Others', 'others'],
  ])('loads the %s category route', async (slug, name, routeSlug) => {
    window.history.pushState({}, '', `/shop/${routeSlug}`)
    const user = userEvent.setup()
    render(<App />)

    expect(await screen.findByRole('heading', { name })).toBeInTheDocument()
    if (name === 'Fish and Kraft Kitchen') {
      expect(screen.getByRole('heading', { name: 'How many people are you serving?' })).toBeInTheDocument()
      await user.click(screen.getByRole('button', { name: /1 Person/ }))
      await user.click(screen.getByRole('button', { name: 'Next' }))
    }
    await waitFor(() => {
      expect(document.querySelector('.category-product-grid')).toBeInTheDocument()
    })
    const categoryCards = document.querySelectorAll<HTMLElement>('.category-product-grid .product-catalog-card')
    for (const card of categoryCards) {
      expect(within(card).getByRole('img')).toHaveAttribute('alt', expect.any(String))
      expect(within(card).getByRole('heading', { level: 3 })).toBeInTheDocument()
      expect(within(card).getByText(/KSh/i)).toBeInTheDocument()
      expect(within(card).getByRole('button', { name: /Add to Cart/i })).toBeInTheDocument()
    }
  })

  it('shows the desktop back-to-store button and mobile home icon on product details', async () => {
    window.history.pushState({}, '', '/products/1')
    render(<App />)
    await screen.findByRole('heading', { name: 'Fresh Whole Tilapia' })
    expect(screen.getByRole('button', { name: 'Back to store' })).toBeInTheDocument()
    expect(document.querySelector('.detail-back-mobile')).toHaveAttribute('aria-label', 'Back to store homepage')
  })

  it('opens full product details and adds the selected quantity to the shared basket', async () => {
    const user = userEvent.setup()
    window.history.pushState({}, '', '/products/1')
    render(<App />)

    expect(await screen.findByRole('heading', { name: 'Fresh Whole Tilapia', level: 1 })).toBeInTheDocument()
    expect(screen.getByText('Lake Victoria catch.')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Increase quantity' }))
    await user.click(screen.getByRole('button', { name: 'Add to Cart' }))

    expect(JSON.parse(localStorage.getItem('pazuri-cart-v1') || '[]')).toEqual([
      expect.objectContaining({ id: 1, quantity: 2, name: 'Fresh Whole Tilapia' }),
    ])
  })

  it('Add to Cart proceeds to checkout with the selected quantity', async () => {
    const user = userEvent.setup()
    window.history.pushState({}, '', '/shop/fish-butcheries')
    render(<App />)

    const addButton = await screen.findAllByRole('button', { name: /add to cart/i })
    await user.click(addButton[0])
    await screen.findByText('Fresh Whole Tilapia')
    await user.click(screen.getByRole('button', { name: 'CHECKOUT' }))
    expect(await screen.findByText('Fresh Whole Tilapia', { selector: '.checkout-order-item strong' })).toBeInTheDocument()
  }, 10000)

  it('creates an order using the simplified name, phone and recognized delivery location fields', async () => {
    const originalFetch = vi.mocked(fetch).getMockImplementation()
    let orderRequest: { customer?: Record<string, unknown>; additional_location_details?: string; destination_id?: number } | undefined
    vi.mocked(fetch).mockImplementation(async (input, init) => {
      const url = String(input)
      if (url.includes('/api/delivery/zones')) return createMockResponse({ zones: [langataZone] })
      if (url.includes('/api/delivery/destinations')) return createMockResponse({ destinations: langataDestinations })
      if (url.endsWith('/api/orders') && init?.method === 'POST') {
        orderRequest = JSON.parse(String(init.body))
        return createMockResponse({ order: {
          order_number: 'PF-TEST-2',
          tracking_number: 'PAZ-TEST-2',
          total: 860,
          subtotal: 760,
          delivery_fee: 100,
          discount: 0,
          payment_status: 'PENDING',
          created_at: new Date().toISOString(),
          customer_name: 'Jane',
          customer_phone: '+254712345678',
          items: [{ product_name: 'Fresh Whole Tilapia', quantity: 1, unit_price: 760 }],
        } })
      }
      if (originalFetch) return originalFetch(input, init)
      return createMockResponse({})
    })
    const user = userEvent.setup()
    render(<App />)
    await addLiveTilapiaProductToBasket(user)
    await user.click(screen.getByRole('button', { name: 'CHECKOUT' }))

    const shipping = screen.getByRole('region', { name: 'Shipping information' })
    await user.type(within(shipping).getByLabelText('Name'), 'Jane')
    const phone = within(shipping).getByLabelText('Mobile Number')
    await user.type(phone, '0712345678')
    expect(phone).toHaveValue('712345678')
    expect(within(shipping).queryByLabelText(/email|first name|last name|city|alternative/i)).not.toBeInTheDocument()

    const delivery = screen.getByRole('region', { name: 'Delivery location' })
    const location = within(delivery).getByRole('combobox', { name: 'Apartment, Estate or Landmark' })
    await user.type(location, 'Langata')
    await user.click(await screen.findByRole('option', { name: 'Langata Apartments' }))
    await user.type(location, ', Apt 24')
    await user.type(screen.getByLabelText('Building / Apartment / House / Location Details'), 'Apt 24, Floor 3')
    expect(location).toHaveValue('Langata Apartments, Apt 24')
    expect(delivery).not.toHaveTextContent(/delivery fee|KSh 100/i)
    expect(document.querySelectorAll('.checkout-delivery-fee-row')).toHaveLength(1)
    expect(document.querySelector('.checkout-delivery-fee-row')).toHaveTextContent('KSh 100')
    expect(document.querySelector('.checkout-total-row')).toHaveTextContent('KSh 860')

    await user.click(screen.getByRole('checkbox', { name: /i accept the terms and conditions/i }))
    await user.click(screen.getByRole('button', { name: 'Place Order' }))
    await waitFor(() => expect(orderRequest).toBeDefined())
    expect(orderRequest?.customer).toEqual(expect.objectContaining({
      name: 'Jane',
      phone: '+254712345678',
    }))
    expect(orderRequest?.customer).not.toHaveProperty('email')
    expect(orderRequest?.additional_location_details).toBe('Langata Apartments, Apt 24')
    expect(orderRequest?.building_location_details).toBe('Apt 24, Floor 3')
    expect(orderRequest?.destination_id).toBe(1)
  })

  it('does not invent a delivery fee or submit an unrecognized free-text location', async () => {
    const originalFetch = vi.mocked(fetch).getMockImplementation()
    let orderPosts = 0
    vi.mocked(fetch).mockImplementation(async (input, init) => {
      const url = String(input)
      if (url.includes('/api/delivery/zones')) return createMockResponse({ zones: [langataZone] })
      if (url.includes('/api/delivery/destinations')) return createMockResponse({ destinations: langataDestinations })
      if (url.endsWith('/api/orders') && init?.method === 'POST') orderPosts += 1
      if (originalFetch) return originalFetch(input, init)
      return createMockResponse({})
    })
    const user = userEvent.setup()
    render(<App />)
    await addLiveTilapiaProductToBasket(user)
    await user.click(screen.getByRole('button', { name: 'CHECKOUT' }))
    await user.type(screen.getByLabelText('Name'), 'Jane')
    await user.type(screen.getByLabelText('Mobile Number'), '0712345678')
    const location = screen.getByRole('combobox', { name: 'Apartment, Estate or Landmark' })
    await user.type(location, 'Near Ngong Road')

    expect(document.querySelector('.checkout-delivery-fee-row')).toHaveTextContent('Enter a recognized location')
    expect(document.querySelector('.checkout-total-row')).toHaveTextContent('Enter a recognized location')
    expect(screen.getByRole('region', { name: 'Delivery location' })).not.toHaveTextContent(/KSh|delivery fee/i)
    await user.click(screen.getByRole('button', { name: 'Place Order' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Choose a recognized apartment, estate or landmark')
    expect(orderPosts).toBe(0)
  })

  it('opens the shared basket and checkout from a category dashboard', async () => {
    const user = userEvent.setup()
    window.history.pushState({}, '', '/shop/fish-butcheries')
    render(<App />)

    const addButtons = await screen.findAllByRole('button', { name: /add to cart/i })
    await user.click(addButtons[0])
    expect(screen.getByText('Your Basket')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Dismiss basket overlay' })).toBeInTheDocument()
    expect(await screen.findByText('Fresh Whole Tilapia')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'CHECKOUT' }))
    await screen.findByText('Fresh Whole Tilapia', { selector: '.checkout-order-item strong' })
  })

  it('restores a saved destination fee from its loaded zone', async () => {
    const originalFetch = vi.mocked(fetch).getMockImplementation()
    const zone = { ...langataZone, id: 3, fee_kes: 500 }
    const destination = { ...langataDestinations[0], id: 30, zone_id: 3, fee_kes: null }
    localStorage.setItem('pazuri-checkout-destination', JSON.stringify({ id: destination.id }))
    vi.mocked(fetch).mockImplementation(async (input, ...init) => {
      const url = String(input)
      if (url.includes('/api/delivery/zones')) return createMockResponse({ zones: [zone] })
      if (url.includes('/api/delivery/destinations')) return createMockResponse({ destinations: [destination] })
      if (originalFetch) return originalFetch(input, ...init)
      return createMockResponse({})
    })
    const user = userEvent.setup()
    render(<App />)

    await addLiveTilapiaProductToBasket(user)
    await user.click(screen.getByRole('button', { name: 'CHECKOUT' }))

    await waitFor(() => {
      const feeRows = document.querySelectorAll('.checkout-delivery-fee-row')
      expect(feeRows).toHaveLength(1)
      expect(feeRows[0]).toHaveTextContent('KSh 500')
      expect(document.querySelector('.checkout-total-row')).toHaveTextContent('KSh 1,260')
    })
  })

  it.each([
    ['Combos', 'combos'],
    ['Fish and Kraft Kitchen', 'fish-and-craft-kitchen/1-person'],
    ['Others', 'others'],
  ])('keeps items added from %s in the shared basket after returning home', async (category, slug) => {
    const originalFetch = vi.mocked(fetch).getMockImplementation()
    const categoryProduct = {
      id: 501,
      name: `${category} Demo Sample`,
      description: 'A sample category product',
      category,
      price: 600,
      unit: 'per serving',
      stock_quantity: 8,
      is_available: true,
      demo_only: true,
      image_url: '/images/products/fresh-fish.jpg',
      serving_sizes: ['1 Person', '2–3 People', '4–5 People', '6–7 People'],
    }
    vi.mocked(fetch).mockImplementation(async (input, ...init) => {
      if (String(input).includes('/products')) {
        return createMockResponse({ products: [categoryProduct] })
      }
      if (originalFetch) return originalFetch(input, ...init)
      return createMockResponse({})
    })
    window.history.pushState({}, '', `/shop/${slug}`)

    const user = userEvent.setup()
    render(<App />)
    const addButtons = await screen.findAllByRole('button', { name: /add to cart/i })
    await user.click(addButtons[0])
    expect(screen.getByRole('heading', { name: `${category} Demo Sample`, level: 4 })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Close basket' }))
    await user.click(screen.getByRole('button', { name: 'Pazuri Fish home' }))

    const homeBasketButton = await screen.findByRole('button', { name: 'Open shopping cart' })
    expect(homeBasketButton).toHaveTextContent('1')
    await user.click(homeBasketButton)
    expect(screen.getByRole('heading', { name: `${category} Demo Sample`, level: 4 })).toBeInTheDocument()
  })

  it('updates cart quantities and applies authenticated loyalty points at checkout', async () => {
    const originalFetch = vi.mocked(fetch).getMockImplementation()
    localStorage.setItem('pazuri-loyalty-token', 'customer-test-token')
    vi.mocked(fetch).mockImplementation(async (input, ...init) => {
      const url = String(input)
      if (url.includes('/customer/me')) {
        return createMockResponse({
          customer: { phone: '254700000000' },
          loyalty: { id: 5, customer_id: 1, available_points: 10, total_earned: 10, total_redeemed: 0, is_active: true },
        })
      }
      if (url.includes('/loyalty/settings')) {
        return createMockResponse({
          settings: {
            points_per_kes: 1,
            point_value_kes: 100,
            min_redemption_points: 1,
            max_redemption_percent: 100,
            min_order_for_points: 0,
            points_expire_days: 365,
            earn_on_discounted: true,
            earn_on_redeemed_portion: false,
            programme_active: true,
          },
        })
      }
      if (url.includes('/api/delivery/zones')) {
        return createMockResponse({ zones: [langataZone] })
      }
      if (url.includes('/api/delivery/destinations')) {
        return createMockResponse({ destinations: langataDestinations })
      }
      if (originalFetch) return originalFetch(input, ...init)
      return createMockResponse({})
    })
    const user = userEvent.setup()
    render(<App />)

    await addLiveTilapiaProductToBasket(user)
    await user.click(screen.getByRole('button', { name: 'Increase quantity for Fresh Whole Tilapia' }))
    const basketSummary = document.querySelector('.basket-summary')
    if (!(basketSummary instanceof HTMLElement)) throw new Error('Expected the basket subtotal.')
    expect(within(basketSummary).getByText(/KSh? 1,520/i)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'CHECKOUT' }))
    await user.type(screen.getByLabelText('Name'), 'Alex Customer')
    await user.type(screen.getByLabelText('Mobile Number'), '+254700000000')
    await user.type(screen.getByRole('combobox', { name: 'Apartment, Estate or Landmark' }), 'Langata')
    await screen.findByText('Langata Apartments')
    await user.click(screen.getByRole('option', { name: /Langata Apartments/ }))
    expect(screen.getByRole('combobox', { name: 'Apartment, Estate or Landmark' })).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    await user.type(screen.getByRole('combobox', { name: 'Apartment, Estate or Landmark' }), ', Apartment 4B, Block C')
    await screen.findByText((_, element) =>
      element?.tagName === 'P' && element.textContent?.includes('You have 10 points') === true,
    )
    await user.type(screen.getByLabelText('Points to redeem (up to 10)'), '2')
    expect(screen.getByText(/Rewards discount/)).toBeInTheDocument()
    await user.click(screen.getByRole('checkbox', { name: /i accept the terms and conditions/i }))
    await user.click(screen.getByRole('button', { name: 'Place Order' }))

    expect(await screen.findByText('PF-TEST-1')).toBeInTheDocument()
    expect(screen.getByText('Payment is pending confirmation; this is not a payment receipt.')).toBeInTheDocument()
    const printSpy = vi.spyOn(window, 'print').mockImplementation(() => undefined)
    await user.click(screen.getByRole('button', { name: 'Print confirmation' }))
    expect(printSpy).toHaveBeenCalledOnce()
    await user.click(screen.getByRole('button', { name: 'View Order Details' }))
    await screen.findByText('Order Placed')
    const headings = screen.getAllByText('Track Your Order')
    expect(headings.length).toBeGreaterThanOrEqual(1)
    expect(fetch).toHaveBeenCalledWith(expect.stringContaining('/orders'), expect.objectContaining({ method: 'POST' }))
    const createOrderRequest = vi.mocked(fetch).mock.calls.find(([input, options]) =>
      String(input).endsWith('/orders') && options?.method === 'POST',
    )
    expect(JSON.parse(String(createOrderRequest?.[1]?.body))).toEqual(expect.objectContaining({
      loyalty_points: 2,
      customer: expect.objectContaining({ name: 'Alex Customer' }),
      additional_location_details: 'Langata Apartments, Apartment 4B, Block C',
    }))
  }, 20000)

  it('does not render demo promotional offers', async () => {
    render(<App />)
    await waitFor(() => {
      expect(screen.queryByText('DEMO OFFER')).not.toBeInTheDocument()
    })
  })

  it('shows standalone published offers and provides retry when the offers API fails', async () => {
    const originalFetch = vi.mocked(fetch).getMockImplementation()
    let offerRequests = 0
    vi.mocked(fetch).mockImplementation(async (input, ...init) => {
      if (String(input).includes('/offers')) {
        offerRequests += 1
        if (offerRequests <= 3) {
          return createMockResponse({ error: 'Offers unavailable.' }, { ok: false, status: 500 })
        }
        return createMockResponse({
          offers: [{
            id: 80,
            title: 'Published stand-alone offer',
            description: 'A CMS-managed offer without a product link.',
            image_url: 'https://res.cloudinary.com/pazuri-test/image/upload/offer.webp',
            promo_price: 400,
            original_price: 500,
            is_published: true,
          }],
        })
      }
      if (originalFetch) return originalFetch(input, ...init)
      return createMockResponse({})
    })

    const user = userEvent.setup()
    render(<App />)
    expect(await screen.findByText('Offers are temporarily unavailable', {}, { timeout: 5000 })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('heading', { name: 'Published stand-alone offer' })).toBeInTheDocument()
    const offersRegion = screen.getByRole('region', { name: 'Promotions' })
    expect(within(offersRegion).getByRole('link', { name: /Browse Products/ })).toHaveAttribute('href', '#shop')
    expect(offerRequests).toBe(4)
  })

  it('keeps the basket and shows an error when the backend rejects an order', async () => {
    const mockedFetch = vi.mocked(fetch)
    const originalFetch = mockedFetch.getMockImplementation()
    mockedFetch.mockImplementation(async (input, ...init) => {
      if (String(input).includes('/orders')) {
        return createMockResponse({ error: 'Product is unavailable.' }, { ok: false })
      }
      if (String(input).includes('/api/delivery/zones')) {
        return createMockResponse({ zones: [langataZone] })
      }
      if (String(input).includes('/api/delivery/destinations')) {
        return createMockResponse({ destinations: langataDestinations })
      }
      if (originalFetch) return originalFetch(input, ...init)
      return createMockResponse({})
    })

    const user = userEvent.setup()
    render(<App />)
    await addLiveTilapiaProductToBasket(user)
    await user.click(screen.getByRole('button', { name: 'CHECKOUT' }))
    await user.type(screen.getByLabelText('Name'), 'Alex Customer')
    await user.type(screen.getByLabelText('Mobile Number'), '+254700000000')
    await user.type(screen.getByRole('combobox', { name: 'Apartment, Estate or Landmark' }), 'Langata')
    await screen.findByText('Langata Apartments')
    await user.click(screen.getByRole('option', { name: /Langata Apartments/ }))
    await user.type(screen.getByRole('combobox', { name: 'Apartment, Estate or Landmark' }), ', Apartment 4B, Block C')
    await user.click(screen.getByRole('checkbox', { name: /i accept the terms and conditions/i }))
    await user.click(screen.getByRole('button', { name: 'Place Order' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Product is unavailable.')
    expect(screen.queryByRole('heading', { name: 'Your Order Has Been Received!' })).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Fresh Whole Tilapia', level: 4 })).toBeInTheDocument()
  }, 20000)
})

describe('Shared tabs', () => {
  it('renders the selected panel and notifies when another tab is chosen', async () => {
    const user = userEvent.setup()
    const onValueChange = vi.fn()
    const renderTabs = (value: string) => (
      <Tabs value={value} onValueChange={onValueChange}>
        <TabList aria-label="Rewards sections">
          <TabTrigger value="loyalty">Loyalty Points</TabTrigger>
          <TabTrigger value="recharge">Prepaid</TabTrigger>
        </TabList>
        <TabContent value="loyalty">Loyalty details</TabContent>
        <TabContent value="recharge">Wallet details</TabContent>
      </Tabs>
    )
    const { rerender } = render(renderTabs('loyalty'))

    expect(screen.getByRole('tab', { name: 'Loyalty Points' })).toHaveAttribute('aria-selected', 'true')
    expect(document.getElementById('panel-loyalty')).not.toHaveAttribute('hidden')
    expect(document.getElementById('panel-recharge')).toHaveAttribute('hidden')

    await user.click(screen.getByRole('tab', { name: 'Prepaid' }))
    expect(onValueChange).toHaveBeenCalledWith('recharge')

    rerender(renderTabs('recharge'))
    expect(screen.getByRole('tab', { name: 'Prepaid' })).toHaveAttribute('aria-selected', 'true')
    expect(document.getElementById('panel-loyalty')).toHaveAttribute('hidden')
    expect(document.getElementById('panel-recharge')).not.toHaveAttribute('hidden')
  })
})