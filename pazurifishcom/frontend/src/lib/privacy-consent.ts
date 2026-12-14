export type PrivacyPreferences = {
  essential: true
  functional: boolean
  analytics: boolean
  marketing: boolean
}

export type PrivacyConsentRecord = {
  status: 'accepted' | 'rejected' | 'customized'
  preferences: PrivacyPreferences
  timestamp: string
  policyVersion: '1.0'
  mechanismVersion: '1'
}

export const PRIVACY_CONSENT_STORAGE_KEY = 'pazuri-privacy-consent-v1'
export const PRIVACY_CONSENT_EVENT = 'pazuri:open-privacy-settings'

export function readPrivacyConsent(): PrivacyConsentRecord | null {
  if (typeof window === 'undefined') return null
  try {
    const value = window.localStorage.getItem(PRIVACY_CONSENT_STORAGE_KEY)
    return value ? JSON.parse(value) as PrivacyConsentRecord : null
  } catch {
    return null
  }
}

export function writePrivacyConsent(record: PrivacyConsentRecord): void {
  if (typeof window === 'undefined') return
  window.localStorage.setItem(PRIVACY_CONSENT_STORAGE_KEY, JSON.stringify(record))
}
