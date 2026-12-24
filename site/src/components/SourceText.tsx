import { Fragment, createElement, type ReactNode } from 'react'

const KEEP = new Set(['p', 'h2', 'h3', 'h4', 'ul', 'ol', 'li', 'strong', 'b', 'em', 'i', 'br', 'a', 'table', 'thead', 'tbody', 'tr', 'th', 'td', 'blockquote'])
const DROP = new Set(['script', 'style', 'noscript', 'iframe', 'object', 'embed', 'form', 'button', 'input', 'select', 'textarea', 'svg', 'img', 'nav', 'template'])
const CONTAINER = new Set(['ul', 'ol', 'table', 'thead', 'tbody', 'tr', 'body'])
const HEADING: Record<string, string> = { h1: 'h3', h2: 'h3', h3: 'h4', h4: 'h4', h5: 'h4', h6: 'h4' }

/**
 * Text from a source website. Sources send either plain text or HTML; HTML is rebuilt from a
 * small allowlist of elements as React nodes (never injected), and links are made absolute
 * against the source page, with only http(s) and mailto allowed.
 */
export default function SourceText({ text, base }: { text: string; base: string }) {
  if (!/<[a-z][\s\S]*>/i.test(text)) {
    return <p style={{ whiteSpace: 'pre-line' }}>{decode(text)}</p>
  }
  const doc = new DOMParser().parseFromString(text, 'text/html')
  let n = 0
  const walk = (node: Node): ReactNode => {
    if (node.nodeType === Node.TEXT_NODE) {
      const t = node.textContent || ''
      if (t.trim()) return t
      // Whitespace between list items or table cells isn't allowed there; between words it's a space.
      return CONTAINER.has((node.parentNode as Element | null)?.tagName?.toLowerCase() || '') ? null : ' '
    }
    if (node.nodeType !== Node.ELEMENT_NODE) return null
    const el = node as Element
    let tag = el.tagName.toLowerCase()
    if (DROP.has(tag)) return null
    const kids = [...el.childNodes].map(walk).filter((k) => k !== null && k !== '')
    tag = HEADING[tag] || tag
    if (!KEEP.has(tag)) return kids.length ? createElement(Fragment, { key: n++ }, ...kids) : null
    if (tag === 'br') return <br key={n++} />
    if (tag === 'a') {
      const href = safeHref(el.getAttribute('href'), base)
      return href ? <a key={n++} href={href} target="_blank" rel="noopener">{kids}</a> : <span key={n++}>{kids}</span>
    }
    if (!kids.length && tag !== 'td' && tag !== 'th') return null
    return createElement(tag, { key: n++ }, ...kids)
  }
  return <div className="source-text">{[...doc.body.childNodes].map(walk)}</div>
}

function safeHref(href: string | null, base: string) {
  if (!href) return null
  try {
    const h = href.trim().replace(/(%20|\s)+(\/?)$/i, '$2')
    // Sources sometimes publish an email address as a web link ("http://name@dept.gov.uk").
    const email = h.replace(/^(https?:\/\/|www\.)/i, '').replace(/\/$/, '').replace(/%20/gi, ' ').trim()
    if (/^[^\s/@:]+@[^\s/@]+\.[a-z]{2,}$/i.test(email)) return `mailto:${email}`
    const u = new URL(h, base)
    return ['http:', 'https:', 'mailto:'].includes(u.protocol) ? u.href : null
  } catch {
    return null
  }
}

function decode(s: string) {
  if (!s.includes('&')) return s
  const t = document.createElement('textarea')
  t.innerHTML = s
  return t.value
}
