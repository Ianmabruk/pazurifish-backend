import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, beforeEach } from 'vitest'
import { PrivacyConsent } from './PrivacyConsent'
import { PRIVACY_CONSENT_STORAGE_KEY } from '../lib/privacy-consent'

describe('PrivacyConsent', () => {
  beforeEach(() => localStorage.clear())

  it('allows rejecting optional cookies and persists the choice', () => {
    render(<MemoryRouter><PrivacyConsent /></MemoryRouter>)

    fireEvent.click(screen.getByRole('button', { name: 'Reject Optional Cookies' }))

    expect(screen.queryByRole('dialog', { name: 'Your Privacy Matters to Us' })).not.toBeInTheDocument()
    const saved = JSON.parse(localStorage.getItem(PRIVACY_CONSENT_STORAGE_KEY) || '{}')
    expect(saved.status).toBe('rejected')
    expect(saved.preferences).toEqual({ essential: true, functional: false, analytics: false, marketing: false })
  })

  it('does not reopen for a returning visitor', () => {
    localStorage.setItem(PRIVACY_CONSENT_STORAGE_KEY, JSON.stringify({
      status: 'rejected',
      preferences: { essential: true, functional: false, analytics: false, marketing: false },
      timestamp: new Date().toISOString(),
      policyVersion: '1.0',
      mechanismVersion: '1',
    }))

    render(<MemoryRouter><PrivacyConsent /></MemoryRouter>)
    expect(screen.queryByText('Your Privacy Matters to Us')).not.toBeInTheDocument()
  })
})
