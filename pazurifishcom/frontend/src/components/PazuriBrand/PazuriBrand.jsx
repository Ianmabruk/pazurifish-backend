import './PazuriBrand.css'

export function PazuriFishIcon({ className = '' }) {
  return (
    <img
      className={`pazuri-fish-icon site-logo ${className}`.trim()}
      src="/images/Modern Blue and Orange Fish Logo.png"
      alt="Pazuri Fish"
      style={{ objectFit: 'contain' }}
    />
  )
}

export default function PazuriBrand({ className = '', light = false }) {
  return (
    <span
      className={`pazuri-brand${light ? ' pazuri-brand-light' : ''}${className ? ` ${className}` : ''}`}
      role="img"
      aria-label="Pazuri Fish - Fresh Delivery Every Day"
    >
      <PazuriFishIcon />
      <span className="pazuri-brand-copy" aria-hidden="true">
        <strong>Pazuri Fish</strong>
        <small>Fresh Delivery Every Day</small>
      </span>
    </span>
  )
}
