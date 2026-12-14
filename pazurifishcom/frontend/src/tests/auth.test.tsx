import { fireEvent, render, screen, waitFor } from '@testing-library/react'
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

describe('Pazuri Fish admin authentication', () => {
  beforeEach(() => {
    clearApiCache()
    localStorage.clear()
    window.history.pushState({}, '', '/admin/login')

    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/auth/me')) return createMockResponse({ user: { full_name: 'Admin', email: 'ian@gmail.com', role: 'administrator' } })
      return createMockResponse({})
    }))
  })

  it('completes a valid login and redirects to the dashboard', async () => {
    let loginBody: Record<string, unknown> | null = null
    vi.mocked(fetch).mockImplementation(async (input: RequestInfo | URL, init) => {
      const url = String(input)
      if (url.endsWith('/auth/login')) {
        loginBody = JSON.parse(String(init?.body))
        return createMockResponse({ token: 'admin-login-token', user: { full_name: 'Ian Admin', email: 'ian@gmail.com', role: 'administrator' } })
      }
      return createMockResponse({})
    })

    const user = userEvent.setup()
    render(<App />)

    await user.type(screen.getByLabelText('Email'), 'ian@gmail.com')
    await user.type(screen.getByLabelText('Password'), 'secure-test-password')
    await user.click(screen.getByRole('button', { name: 'Sign In' }))

    await waitFor(() => expect(localStorage.getItem('pazuri-admin-token')).toBe('admin-login-token'))
    expect(window.location.pathname).toBe('/admin')
    expect(loginBody).toEqual({ email: 'ian@gmail.com', password: 'secure-test-password' })
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('rejects invalid login credentials without storing a token', async () => {
    vi.mocked(fetch).mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/auth/login')) return createMockResponse({ error: 'Invalid credentials' }, { ok: false, status: 401 })
      return createMockResponse({})
    })

    const user = userEvent.setup()
    render(<App />)

    await user.type(screen.getByLabelText('Email'), 'ian@gmail.com')
    await user.type(screen.getByLabelText('Password'), 'wrong-password')
    await user.click(screen.getByRole('button', { name: 'Sign In' }))

    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Invalid credentials'))
    expect(localStorage.getItem('pazuri-admin-token')).toBeNull()
    expect(window.location.pathname).toBe('/admin/login')
  })

  it('prevents duplicate login submissions while loading', async () => {
    let loginCalls = 0
    vi.mocked(fetch).mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/auth/login')) {
        loginCalls += 1
        return new Promise<Response>((resolve) => {
          setTimeout(() => resolve(createMockResponse({ token: 'admin-login-token' })), 50)
        })
      }
      return createMockResponse({})
    })

    const user = userEvent.setup()
    render(<App />)

    await user.type(screen.getByLabelText('Email'), 'ian@gmail.com')
    await user.type(screen.getByLabelText('Password'), 'secure-test-password')
    const signInButton = screen.getByRole('button', { name: 'Sign In' })
    await user.click(signInButton)
    // The submit button is disabled while the request is in flight.
    expect(signInButton).toBeDisabled()
    // A second click while loading must not trigger another request.
    await user.click(signInButton)

    await waitFor(() => expect(localStorage.getItem('pazuri-admin-token')).toBe('admin-login-token'))
    expect(loginCalls).toBe(1)
    expect(window.location.pathname).toBe('/admin')
  })

  it('registers a new administrator account through the register page', async () => {
    window.history.pushState({}, '', '/admin/register')
    let registerBody: Record<string, unknown> | null = null
    vi.mocked(fetch).mockImplementation(async (input: RequestInfo | URL, init) => {
      const url = String(input)
      if (url.endsWith('/auth/register')) {
        registerBody = JSON.parse(String(init?.body))
        return createMockResponse({ message: 'User registered successfully.' }, { status: 201 })
      }
      return createMockResponse({})
    })

    const user = userEvent.setup()
    render(<App />)

    await user.type(screen.getByPlaceholderText('Your name'), 'New Admin')
    await user.type(screen.getByPlaceholderText('admin@pazurifish.local'), 'new-admin@gmail.com')
    await user.type(screen.getByPlaceholderText('At least 8 characters'), 'ChangeMe123!')
    await user.type(screen.getByPlaceholderText('Confirm your password'), 'ChangeMe123!')
    await user.click(screen.getByRole('button', { name: 'Create Account' }))

    await waitFor(() => expect(screen.getByText(/Account created successfully/i)).toBeInTheDocument())
    expect(registerBody).toEqual({ full_name: 'New Admin', email: 'new-admin@gmail.com', password: 'ChangeMe123!' })
  })
})
