import { Fragment, type ReactNode } from 'react'

const INLINE_PATTERN = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[[^\]]+\]\([^)]+\))/g

function isSafeHref(href: string): boolean {
  if (href.startsWith('/')) return true
  try {
    const parsed = new URL(href)
    return parsed.protocol === 'http:' || parsed.protocol === 'https:'
  } catch {
    return false
  }
}

function renderInline(text: string): ReactNode[] {
  const parts = text.split(INLINE_PATTERN)
  return parts.map((part, index) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={index}>{part.slice(2, -2)}</strong>
    }
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
      return <em key={index}>{part.slice(1, -1)}</em>
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code
          key={index}
          className="rounded bg-surface-muted px-1.5 py-0.5 font-mono text-sm"
        >
          {part.slice(1, -1)}
        </code>
      )
    }
    if (part.startsWith('[') && part.includes('](') && part.endsWith(')')) {
      const splitAt = part.indexOf('](')
      const label = part.slice(1, splitAt)
      const href = part.slice(splitAt + 2, -1).trim()
      if (isSafeHref(href)) {
        return (
          <a
            key={index}
            href={href}
            target={href.startsWith('http') ? '_blank' : undefined}
            rel={href.startsWith('http') ? 'noreferrer noopener' : undefined}
            className="text-brand underline underline-offset-2"
          >
            {label}
          </a>
        )
      }
      return <Fragment key={index}>{label}</Fragment>
    }
    return <Fragment key={index}>{part}</Fragment>
  })
}

export type MarkdownPreviewProps = {
  source: string
  emptyText?: string
}

/** Safe, dependency-free Markdown renderer that produces React elements without raw HTML. */
export default function MarkdownPreview({
  source,
  emptyText = 'Nothing to preview yet.',
}: MarkdownPreviewProps) {
  const trimmed = source.trim()
  if (!trimmed) {
    return <p className="text-sm text-ink-muted">{emptyText}</p>
  }

  const lines = source.replace(/\r\n/g, '\n').split('\n')
  const blocks: ReactNode[] = []
  let i = 0

  while (i < lines.length) {
    const line = lines[i] ?? ''

    if (!line.trim()) {
      i += 1
      continue
    }

    if (line.trimStart().startsWith('```')) {
      const codeLines: string[] = []
      i += 1
      while (i < lines.length && !(lines[i] ?? '').trimStart().startsWith('```')) {
        codeLines.push(lines[i] ?? '')
        i += 1
      }
      i += 1
      blocks.push(
        <pre
          key={blocks.length}
          className="overflow-x-auto rounded-lg bg-surface-muted p-3 font-mono text-sm"
        >
          <code>{codeLines.join('\n')}</code>
        </pre>,
      )
      continue
    }

    if (line.startsWith('### ')) {
      blocks.push(
        <h3 key={blocks.length} className="font-display text-lg font-semibold text-ink">
          {renderInline(line.slice(4))}
        </h3>,
      )
      i += 1
      continue
    }
    if (line.startsWith('## ')) {
      blocks.push(
        <h2 key={blocks.length} className="font-display text-xl font-bold text-ink">
          {renderInline(line.slice(3))}
        </h2>,
      )
      i += 1
      continue
    }
    if (line.startsWith('# ')) {
      blocks.push(
        <h1 key={blocks.length} className="font-display text-2xl font-bold text-ink">
          {renderInline(line.slice(2))}
        </h1>,
      )
      i += 1
      continue
    }

    if (line.startsWith('> ')) {
      const quoteLines: string[] = []
      while (i < lines.length && (lines[i] ?? '').startsWith('> ')) {
        quoteLines.push((lines[i] ?? '').slice(2))
        i += 1
      }
      blocks.push(
        <blockquote
          key={blocks.length}
          className="border-l-4 border-brand/50 pl-4 italic text-ink-muted"
        >
          {renderInline(quoteLines.join(' '))}
        </blockquote>,
      )
      continue
    }

    if (/^[-*] /.test(line)) {
      const items: string[] = []
      while (i < lines.length && /^[-*] /.test(lines[i] ?? '')) {
        items.push((lines[i] ?? '').slice(2))
        i += 1
      }
      blocks.push(
        <ul key={blocks.length} className="list-disc space-y-1 pl-6">
          {items.map((item, idx) => (
            <li key={idx}>{renderInline(item)}</li>
          ))}
        </ul>,
      )
      continue
    }

    if (/^\d+\. /.test(line)) {
      const items: string[] = []
      while (i < lines.length && /^\d+\. /.test(lines[i] ?? '')) {
        items.push((lines[i] ?? '').replace(/^\d+\. /, ''))
        i += 1
      }
      blocks.push(
        <ol key={blocks.length} className="list-decimal space-y-1 pl-6">
          {items.map((item, idx) => (
            <li key={idx}>{renderInline(item)}</li>
          ))}
        </ol>,
      )
      continue
    }

    const paraLines: string[] = []
    while (i < lines.length) {
      const current = lines[i] ?? ''
      if (
        !current.trim() ||
        /^#{1,3} /.test(current) ||
        current.startsWith('> ') ||
        current.trimStart().startsWith('```') ||
        /^[-*] /.test(current) ||
        /^\d+\. /.test(current)
      ) {
        break
      }
      paraLines.push(current)
      i += 1
    }
    blocks.push(
      <p key={blocks.length} className="leading-relaxed text-ink">
        {renderInline(paraLines.join(' '))}
      </p>,
    )
  }

  return <div className="space-y-3">{blocks}</div>
}
