import type { ChatSseEvent } from '../types/chat.ts'

export interface ParsedSseFrame {
  event: string
  data: string
  id?: string
}

/**
 * Incremental line-buffer SSE parser supporting arbitrary chunk splits,
 * multi-line `data:` fields, and CRLF / LF / CR line endings.
 */
export function createSseFrameParser(
  onFrame: (frame: ParsedSseFrame) => void,
) {
  let buffer = ''
  let currentEvent = 'message'
  let currentDataLines: string[] = []
  let currentId: string | undefined

  const dispatchFrame = () => {
    if (currentDataLines.length === 0 && currentEvent === 'message' && !currentId) {
      return
    }
    if (currentDataLines.length > 0) {
      onFrame({
        event: currentEvent || 'message',
        data: currentDataLines.join('\n'),
        id: currentId,
      })
    }
    currentEvent = 'message'
    currentDataLines = []
    currentId = undefined
  }

  const processLine = (rawLine: string) => {
    // Strip trailing \r if CRLF was split awkwardly or processed via \n
    const line = rawLine.endsWith('\r') ? rawLine.slice(0, -1) : rawLine

    if (line === '') {
      dispatchFrame()
      return
    }

    // Comment lines start with ':' (e.g. heartbeats)
    if (line.startsWith(':')) {
      return
    }

    const colonIdx = line.indexOf(':')
    const field = colonIdx === -1 ? line : line.slice(0, colonIdx)
    let value = colonIdx === -1 ? '' : line.slice(colonIdx + 1)
    if (value.startsWith(' ')) {
      value = value.slice(1)
    }

    switch (field) {
      case 'event':
        currentEvent = value || 'message'
        break
      case 'data':
        currentDataLines.push(value)
        break
      case 'id':
        if (!value.includes('\0')) {
          currentId = value
        }
        break
      default:
        // ignore unknown fields such as retry per EventSource spec
        break
    }
  }

  return {
    feed(chunk: string) {
      if (!chunk) return
      // Normalize standalone CR only when not trailing end of chunk (in case next chunk starts with LF)
      buffer += chunk

      while (true) {
        const lfIdx = buffer.indexOf('\n')
        const crIdx = buffer.indexOf('\r')

        if (lfIdx === -1 && crIdx === -1) {
          break
        }

        // If CR is at the very end of the buffer, wait for next chunk to see if LF follows
        if (crIdx !== -1 && crIdx === buffer.length - 1 && lfIdx === -1) {
          break
        }

        if (lfIdx !== -1 && (crIdx === -1 || lfIdx < crIdx)) {
          const line = buffer.slice(0, lfIdx)
          buffer = buffer.slice(lfIdx + 1)
          processLine(line)
        } else if (crIdx !== -1) {
          // CR without immediately following LF, or CR before LF
          const nextChar = buffer[crIdx + 1]
          const line = buffer.slice(0, crIdx)
          buffer = buffer.slice(crIdx + (nextChar === '\n' ? 2 : 1))
          processLine(line)
        }
      }
    },

    flush() {
      if (buffer.length > 0) {
        const rem = buffer.endsWith('\r') ? buffer.slice(0, -1) : buffer
        buffer = ''
        if (rem.length > 0) {
          processLine(rem)
        }
      }
      dispatchFrame()
    },
  }
}

export function decodeChatSseFrame(frame: ParsedSseFrame): ChatSseEvent | null {
  if (!frame.data) return null
  if (frame.data.trim() === '[DONE]') return null

  let parsed: Record<string, unknown>
  try {
    parsed = JSON.parse(frame.data) as Record<string, unknown>
  } catch {
    return null
  }

  const eventName =
    frame.event && frame.event !== 'message'
      ? frame.event
      : typeof parsed.type === 'string'
        ? parsed.type
        : 'text_delta'

  switch (eventName) {
    case 'message_start':
      return {
        event: 'message_start',
        data: {
          user_message_id: String(parsed.user_message_id ?? ''),
          assistant_message_id: String(parsed.assistant_message_id ?? ''),
        },
      }
    case 'text_delta':
      return {
        event: 'text_delta',
        data: {
          text: String(parsed.text ?? ''),
        },
      }
    case 'sources':
      return {
        event: 'sources',
        data: {
          sources: Array.isArray(parsed.sources) ? parsed.sources : [],
        },
      }
    case 'message_complete':
      return {
        event: 'message_complete',
        data: {
          assistant_message_id: String(parsed.assistant_message_id ?? ''),
          status: 'complete',
          metadata:
            parsed.metadata && typeof parsed.metadata === 'object'
              ? (parsed.metadata as Record<string, unknown>)
              : {},
        },
      }
    case 'error':
      return {
        event: 'error',
        data: {
          code: String(parsed.code ?? 'STREAM_ERROR'),
          message: String(
            parsed.message ?? 'The assistant stream encountered an error.',
          ),
        },
      }
    default:
      return null
  }
}

export async function consumeChatSseStream(
  body: ReadableStream<Uint8Array>,
  onEvent: (ev: ChatSseEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const reader = body.getReader()
  const decoder = new TextDecoder('utf-8')
  const parser = createSseFrameParser((frame) => {
    const decoded = decodeChatSseFrame(frame)
    if (decoded) {
      onEvent(decoded)
    }
  })

  try {
    while (true) {
      if (signal?.aborted) {
        await reader.cancel().catch(() => {})
        break
      }
      const { value, done } = await reader.read()
      if (signal?.aborted) {
        await reader.cancel().catch(() => {})
        break
      }
      if (done) break
      if (value) {
        parser.feed(decoder.decode(value, { stream: true }))
      }
    }
    if (!signal?.aborted) {
      const tail = decoder.decode()
      if (tail) parser.feed(tail)
      parser.flush()
    }
  } finally {
    reader.releaseLock()
  }
}
