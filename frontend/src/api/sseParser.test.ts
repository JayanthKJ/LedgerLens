/// <reference types="node" />
import assert from 'node:assert/strict'
import test from 'node:test'
import {
  consumeChatSseStream,
  createSseFrameParser,
  decodeChatSseFrame,
  type ParsedSseFrame,
} from './sseParser.ts'
import type { ChatSseEvent } from '../types/chat.ts'

test('parses split SSE chunks across event and JSON boundaries', () => {
  const frames: ParsedSseFrame[] = []
  const parser = createSseFrameParser((frame) => frames.push(frame))

  parser.feed('event: message_st')
  parser.feed('art\n')
  parser.feed('data: {"user_message_id":"u1",')
  parser.feed('"assistant_message_id":"a1"}\n\n')
  parser.feed('event: text_de')
  parser.feed('lta\ndata: {"text":"INR "}\r\n')
  parser.feed('\r\n')
  parser.flush()

  assert.equal(frames.length, 2)
  assert.equal(frames[0].event, 'message_start')
  assert.deepEqual(decodeChatSseFrame(frames[0]), {
    event: 'message_start',
    data: { user_message_id: 'u1', assistant_message_id: 'a1' },
  })
  assert.deepEqual(decodeChatSseFrame(frames[1]), {
    event: 'text_delta',
    data: { text: 'INR ' },
  })
})

test('handles split CRLF (\\r at chunk end, \\n at start of next chunk) and multi-line data', () => {
  const frames: ParsedSseFrame[] = []
  const parser = createSseFrameParser((frame) => frames.push(frame))

  parser.feed(': keep-alive heartbeat\r')
  parser.feed('\nevent: text_delta\r')
  parser.feed('\ndata: {"text":\r\ndata: "hello\\nworld"}\r')
  parser.feed('\n\r\n')
  parser.flush()

  assert.equal(frames.length, 1)
  assert.equal(frames[0].event, 'text_delta')
  assert.equal(frames[0].data, '{"text":\n"hello\\nworld"}')
  assert.deepEqual(decodeChatSseFrame(frames[0]), {
    event: 'text_delta',
    data: { text: 'hello\nworld' },
  })
})

test('consumes full Frozen Contract v1.0 ReadableStream with all 5 event types', async () => {
  const encoder = new TextEncoder()
  const chunks = [
    'event: message_start\ndata: {"user_message_id":"u-9","assistant_mes',
    'sage_id":"a-9"}\n\nevent: text_delta\ndata: {"text":"INV-2601 "}\n',
    '\nevent: sources\ndata: {"sources":[{"source_id":"s1","source_type":"invoice",',
    '"label":"INV-2601","document_id":"d1","chunk_id":null,"excerpt":"Total INR 15,42,240.00","relevance_score":0.94}]}\n\n',
    'event: message_complete\ndata: {"assistant_message_id":"a-9","status":"complete","metadata":{"tokens":42}}\n\n',
    'event: error\ndata: {"code":"RATE_LIMIT","message":"Retry shortly"}\n\n',
  ]

  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const c of chunks) {
        controller.enqueue(encoder.encode(c))
      }
      controller.close()
    },
  })

  const events: ChatSseEvent[] = []
  await consumeChatSseStream(stream, (ev) => events.push(ev))

  assert.equal(events.length, 5)
  assert.equal(events[0].event, 'message_start')
  assert.equal(events[1].event, 'text_delta')
  assert.equal(events[2].event, 'sources')
  if (events[2].event === 'sources') {
    assert.equal(events[2].data.sources[0].label, 'INV-2601')
  }
  assert.equal(events[3].event, 'message_complete')
  assert.equal(events[4].event, 'error')
})

test('supports AbortController cancellation mid-stream without throwing', async () => {
  const encoder = new TextEncoder()
  const ac = new AbortController()
  let enqueued = 0

  const stream = new ReadableStream<Uint8Array>({
    pull(controller) {
      enqueued += 1
      if (enqueued === 1) {
        controller.enqueue(
          encoder.encode('event: text_delta\ndata: {"text":"first"}\n\n'),
        )
      } else {
        ac.abort()
        controller.enqueue(
          encoder.encode('event: text_delta\ndata: {"text":"second"}\n\n'),
        )
      }
    },
  })

  const received: ChatSseEvent[] = []
  await consumeChatSseStream(stream, (ev) => received.push(ev), ac.signal)

  assert.equal(received.length, 1)
  assert.deepEqual(received[0], {
    event: 'text_delta',
    data: { text: 'first' },
  })
})
