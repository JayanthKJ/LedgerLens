import * as React from 'react'
import { Check, Copy, ExternalLink } from 'lucide-react'
import { cn } from '@/lib/utils'

function isSafeHref(raw: string): boolean {
  const trimmed = raw.trim()
  if (!trimmed) return false
  if (trimmed.startsWith('/')) return !trimmed.startsWith('//')
  try {
    const u = new URL(trimmed)
    return u.protocol === 'https:' || u.protocol === 'http:'
  } catch {
    return false
  }
}

function renderInlineNodes(text: string, keyPrefix: string): React.ReactNode[] {
  const tokens: React.ReactNode[] = []
  const pattern =
    /(`[^`\n]+`|\[[^\]]+\]\([^)]+\)|\*\*[^*\n]+\*\*|~~[^~\n]+~~|\*[^*\n]+\*)/g
  let lastIdx = 0
  let match: RegExpExecArray | null
  let partIdx = 0

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIdx) {
      tokens.push(text.slice(lastIdx, match.index))
    }

    const token = match[0]
    const k = `${keyPrefix}-${partIdx++}`

    if (token.startsWith('`') && token.endsWith('`')) {
      tokens.push(
        <code
          key={k}
          className="px-1.5 py-0.5 rounded bg-surface-container-high text-primary font-mono text-[12px] border border-outline-variant/60"
        >
          {token.slice(1, -1)}
        </code>,
      )
    } else if (token.startsWith('[') && token.includes('](')) {
      const splitIdx = token.indexOf('](')
      const label = token.slice(1, splitIdx)
      const url = token.slice(splitIdx + 2, -1).trim()
      if (isSafeHref(url)) {
        tokens.push(
          <a
            key={k}
            href={url}
            target={url.startsWith('/') ? undefined : '_blank'}
            rel={url.startsWith('/') ? undefined : 'noopener noreferrer'}
            className="inline-flex items-center gap-1 text-primary underline underline-offset-2 hover:opacity-85"
          >
            <span>{label}</span>
            {!url.startsWith('/') ? (
              <ExternalLink className="w-3 h-3 inline shrink-0" aria-hidden="true" />
            ) : null}
          </a>,
        )
      } else {
        tokens.push(label)
      }
    } else if (token.startsWith('**') && token.endsWith('**')) {
      tokens.push(
        <strong key={k} className="font-semibold text-on-surface">
          {renderInlineNodes(token.slice(2, -2), `${k}-b`)}
        </strong>,
      )
    } else if (token.startsWith('~~') && token.endsWith('~~')) {
      tokens.push(
        <del key={k} className="opacity-70">
          {renderInlineNodes(token.slice(2, -2), `${k}-d`)}
        </del>,
      )
    } else if (token.startsWith('*') && token.endsWith('*')) {
      tokens.push(
        <em key={k} className="italic">
          {renderInlineNodes(token.slice(1, -1), `${k}-i`)}
        </em>,
      )
    } else {
      tokens.push(token)
    }

    lastIdx = match.index + token.length
  }

  if (lastIdx < text.length) {
    tokens.push(text.slice(lastIdx))
  }

  return tokens
}

function CodeBlock({
  language,
  code,
}: {
  language: string
  code: string
}) {
  const [copied, setCopied] = React.useState(false)

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(code)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      // ignore clipboard errors in restricted frames
    }
  }

  return (
    <div className="my-2.5 rounded-xl border border-outline-variant bg-surface-container-lowest overflow-hidden">
      <div className="px-3 py-1.5 bg-surface-container-low/90 border-b border-outline-variant flex items-center justify-between gap-2">
        <span className="font-mono text-[11px] uppercase tracking-wider text-on-surface-variant">
          {language || 'code'}
        </span>
        <button
          type="button"
          onClick={() => void handleCopy()}
          aria-label={copied ? 'Code copied' : 'Copy code block'}
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-label text-on-surface-variant hover:text-primary hover:bg-surface-container transition-colors cursor-pointer"
        >
          {copied ? (
            <>
              <Check className="w-3 h-3 text-success" aria-hidden="true" />
              <span>Copied</span>
            </>
          ) : (
            <>
              <Copy className="w-3 h-3" aria-hidden="true" />
              <span>Copy</span>
            </>
          )}
        </button>
      </div>
      <pre className="p-3 overflow-x-auto text-xs font-mono text-on-surface leading-relaxed">
        <code>{code}</code>
      </pre>
    </div>
  )
}

function parseTableRow(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, '').replace(/\|$/, '')
  return trimmed.split('|').map((c) => c.trim())
}

function isTableSeparator(line: string): boolean {
  const cleaned = line.trim().replace(/^\|/, '').replace(/\|$/, '')
  if (!cleaned.includes('-')) return false
  return cleaned.split('|').every((cell) => /^:?-{2,}:?$/.test(cell.trim()))
}

export const ChatMarkdown = React.memo(function ChatMarkdown({
  content,
  className,
}: {
  content: string
  className?: string
}) {
  const blocks = React.useMemo(() => {
    const lines = content.replace(/\r\n?/g, '\n').split('\n')
    const nodes: React.ReactNode[] = []
    let i = 0
    let blockKey = 0

    while (i < lines.length) {
      const line = lines[i]
      const trimmed = line.trim()

      // Empty line
      if (!trimmed) {
        i += 1
        continue
      }

      // Fenced code block
      if (trimmed.startsWith('```')) {
        const lang = trimmed.slice(3).trim()
        const codeLines: string[] = []
        i += 1
        while (i < lines.length && !lines[i].trim().startsWith('```')) {
          codeLines.push(lines[i])
          i += 1
        }
        if (i < lines.length && lines[i].trim().startsWith('```')) {
          i += 1
        }
        nodes.push(
          <CodeBlock
            key={`b-${blockKey++}`}
            language={lang}
            code={codeLines.join('\n')}
          />,
        )
        continue
      }

      // Headings
      const headingMatch = /^(#{1,4})\s+(.+)$/.exec(trimmed)
      if (headingMatch) {
        const level = headingMatch[1].length
        const body = renderInlineNodes(headingMatch[2], `h-${blockKey}`)
        const cls =
          level === 1
            ? 'font-headline text-base font-bold text-on-surface mt-3 mb-1.5'
            : level === 2
              ? 'font-headline text-[15px] font-semibold text-on-surface mt-2.5 mb-1'
              : 'font-headline text-sm font-semibold text-on-surface mt-2 mb-1'
        nodes.push(
          <div key={`b-${blockKey++}`} role="heading" aria-level={level} className={cls}>
            {body}
          </div>,
        )
        i += 1
        continue
      }

      // Horizontal rule
      if (/^([-*_]){3,}$/.test(trimmed)) {
        nodes.push(
          <hr
            key={`b-${blockKey++}`}
            className="my-3 border-outline-variant"
          />,
        )
        i += 1
        continue
      }

      // GFM Table
      if (
        trimmed.includes('|') &&
        i + 1 < lines.length &&
        isTableSeparator(lines[i + 1])
      ) {
        const headers = parseTableRow(lines[i])
        i += 2
        const rows: string[][] = []
        while (i < lines.length && lines[i].trim().includes('|')) {
          rows.push(parseTableRow(lines[i]))
          i += 1
        }
        const tKey = `t-${blockKey++}`
        nodes.push(
          <div
            key={tKey}
            className="my-2.5 overflow-x-auto rounded-lg border border-outline-variant"
          >
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="bg-surface-container-low/80 border-b border-outline-variant">
                  {headers.map((h, ci) => (
                    <th
                      key={`${tKey}-h-${ci}`}
                      className="px-3 py-2 font-label text-[11px] uppercase tracking-wider text-on-surface-variant whitespace-nowrap"
                    >
                      {renderInlineNodes(h, `${tKey}-hi-${ci}`)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-outline-variant/60">
                {rows.map((row, ri) => (
                  <tr key={`${tKey}-r-${ri}`}>
                    {headers.map((_, ci) => (
                      <td
                        key={`${tKey}-c-${ri}-${ci}`}
                        className="px-3 py-2 text-on-surface whitespace-nowrap"
                      >
                        {renderInlineNodes(row[ci] ?? '', `${tKey}-ci-${ri}-${ci}`)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>,
        )
        continue
      }

      // Blockquote
      if (trimmed.startsWith('>')) {
        const quoteLines: string[] = []
        while (i < lines.length && lines[i].trim().startsWith('>')) {
          quoteLines.push(lines[i].trim().replace(/^>\s?/, ''))
          i += 1
        }
        const qKey = `q-${blockKey++}`
        nodes.push(
          <blockquote
            key={qKey}
            className="my-2 pl-3 border-l-2 border-primary/60 text-on-surface-variant italic text-body-sm space-y-1"
          >
            {quoteLines.map((ql, qi) => (
              <p key={`${qKey}-${qi}`}>
                {renderInlineNodes(ql, `${qKey}-i-${qi}`)}
              </p>
            ))}
          </blockquote>,
        )
        continue
      }

      // Unordered list
      if (/^[-*+]\s+/.test(trimmed)) {
        const items: string[] = []
        while (i < lines.length && /^[-*+]\s+/.test(lines[i].trim())) {
          items.push(lines[i].trim().replace(/^[-*+]\s+/, ''))
          i += 1
        }
        const lKey = `ul-${blockKey++}`
        nodes.push(
          <ul
            key={lKey}
            className="my-2 list-disc pl-5 space-y-1 text-body-md text-on-surface"
          >
            {items.map((it, li) => (
              <li key={`${lKey}-${li}`}>
                {renderInlineNodes(it, `${lKey}-i-${li}`)}
              </li>
            ))}
          </ul>,
        )
        continue
      }

      // Ordered list
      if (/^\d+\.\s+/.test(trimmed)) {
        const items: string[] = []
        while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
          items.push(lines[i].trim().replace(/^\d+\.\s+/, ''))
          i += 1
        }
        const lKey = `ol-${blockKey++}`
        nodes.push(
          <ol
            key={lKey}
            className="my-2 list-decimal pl-5 space-y-1 text-body-md text-on-surface"
          >
            {items.map((it, li) => (
              <li key={`${lKey}-${li}`}>
                {renderInlineNodes(it, `${lKey}-i-${li}`)}
              </li>
            ))}
          </ol>,
        )
        continue
      }

      // Regular paragraph
      const paraLines: string[] = []
      while (
        i < lines.length &&
        lines[i].trim() &&
        !lines[i].trim().startsWith('```') &&
        !/^(#{1,4})\s+/.test(lines[i].trim()) &&
        !/^[-*+]\s+/.test(lines[i].trim()) &&
        !/^\d+\.\s+/.test(lines[i].trim()) &&
        !lines[i].trim().startsWith('>')
      ) {
        paraLines.push(lines[i].trim())
        i += 1
      }
      const pKey = `p-${blockKey++}`
      nodes.push(
        <p key={pKey} className="my-1.5 text-body-md text-on-surface leading-relaxed">
          {renderInlineNodes(paraLines.join(' '), pKey)}
        </p>,
      )
    }

    return nodes
  }, [content])

  return <div className={cn('space-y-1 break-words', className)}>{blocks}</div>
})
