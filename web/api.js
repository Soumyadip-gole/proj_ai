export async function request(path, body, method = body ? 'POST' : 'GET') {
  const response = await fetch('/api/' + path, {
    method,
    cache: 'no-store',
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
  })
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    const error = new Error(
      data.error?.message || data.message || 'Request failed. Please try again.',
    )
    error.status = response.status
    throw error
  }
  return response
}

export async function api(...args) {
  return (await request(...args)).json()
}

export function tool(name, args = {}) {
  return api('tools/' + name, args)
}

export async function chat(turn, receive) {
  const response = await request('chat', turn)
  const stream = response.body.pipeThrough(new TextDecoderStream())
  let buffer = ''
  for await (const chunk of stream) {
    buffer += chunk
    const events = buffer.split(/\r?\n\r?\n/)
    buffer = events.pop()
    for (const event of events) {
      const data = event
        .split(/\r?\n/)
        .filter((line) => line.startsWith('data:'))
        .map((line) => line.slice(5))
        .join('\n')
        .trim()
      if (data && data !== '[DONE]') receive(JSON.parse(data))
    }
  }
  if (buffer.startsWith('data:')) receive(JSON.parse(buffer.slice(5)))
}
