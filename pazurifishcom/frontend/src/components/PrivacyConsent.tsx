import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { X } from 'lucide-react'
import {
  readPrivacyConsent,
  writePrivacyConsent,
  PRIVACY_CONSENT_EVENT,
  type PrivacyConsentRecord,
  type PrivacyPreferences,
} from '../lib/privacy-consent'

export function PrivacyConsent() {
  const [open, setOpen] = useState(() => !readPrivacyConsent())
  const [customizing, setCustomizing] = useState(false)
  const [preferences, setPreferences] = useState<PrivacyPreferences>({
    essential: true,
    functional: false,
    analytics: false,
    marketing: false,
  })

  useEffect(() => {
    const existing = readPrivacyConsent()
    if (existing) setPreferences(existing.preferences)
  }, [])

  useEffect(() => {
    const showSettings = () => {
      setCustomizing(false)
      setOpen(true)
    }
    window.addEventListener(PRIVACY_CONSENT_EVENT, showSettings)
    return () => window.removeEventListener(PRIVACY_CONSENT_EVENT, showSettings)
  }, [])

  const save = (status: PrivacyConsentRecord['status'], next: PrivacyPreferences) => {
    writePrivacyConsent({
      status,
      preferences: { essential: true, ...next },
      timestamp: new Date().toISOString(),
      policyVersion: '1.0',
      mechanismVersion: '1',
    })
    setPreferences(next)
    setOpen(false)
  }

  if (!open) return null

  return (
    <div className="privacy-consent-backdrop" role="presentation">
      <section className="privacy-consent-dialog" role="dialog" aria-modal="true" aria-labelledby="privacy-consent-title">
        <button type="button" className="privacy-consent-close" aria-label="Close privacy settings" onClick={() => setOpen(false)}>
          <X size={18} aria-hidden="true" />
        </button>
        <p className="privacy-consent-eyebrow">PAZURI FISH PRIVACY</p>
        <h2 id="privacy-consent-title">Your Privacy Matters to Us</h2>
        <p>
          We use essential technologies for website and shopping cart functionality. Optional cookies are not activated until you choose to allow them.
        </p>
        <p className="privacy-consent-links">
          <Link to="/privacy-policy">Read Full Privacy Policy</Link>
        </p>

        {customizing ? (
          <div className="privacy-preferences">
            <label><input type="checkbox" checked disabled /><span><strong>Essential Cookies</strong><small>Required for basic website functionality, security and shopping cart operations.</small></span></label>
            <label><input type="checkbox" checked={preferences.functional} onChange={(event) => setPreferences({ ...preferences, functional: event.target.checked })} /><span><strong>Functional Cookies</strong><small>Remember preferences and improve website functionality.</small></span></label>
            <label><input type="checkbox" checked={preferences.analytics} onChange={(event) => setPreferences({ ...preferences, analytics: event.target.checked })} /><span><strong>Analytics Cookies</strong><small>Help us understand website usage and improve performance.</small></span></label>
            <label><input type="checkbox" checked={preferences.marketing} onChange={(event) => setPreferences({ ...preferences, marketing: event.target.checked })} /><span><strong>Marketing Cookies</strong><small>Support advertising and marketing where applicable.</small></span></label>
            <button type="button" className="privacy-save" onClick={() => save('customized', preferences)}>Save preferences</button>
          </div>
        ) : (
          <div className="privacy-consent-actions">
            <button type="button" className="privacy-accept" onClick={() => save('accepted', { essential: true, functional: true, analytics: true, marketing: true })}>Accept All</button>
            <button type="button" className="privacy-reject" onClick={() => save('rejected', { essential: true, functional: false, analytics: false, marketing: false })}>Reject Optional Cookies</button>
            <button type="button" className="privacy-customize" onClick={() => setCustomizing(true)}>Customize Preferences</button>
          </div>
        )}
      </section>
    </div>
  )
}
