import { useEffect, useState } from 'react'
import { api, request } from '../service'

interface Source {
  source: string
  status: string
  checked_at: string
  cached: boolean
  records: {title: string; author: string; access: string; url: string}[]
}

export function DigitalDiscovery({ query }: { query: string }) {
  const q = query.trim()
  const [result, setResult] = useState<{query: string; sources: Source[]; error?: string}>()
  useEffect(() => {
    if (!api || q.length < 2 || q.length > 160) return
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      try {
        const data = await request<{sources: Source[]}>('/api/search/unified?q=' + encodeURIComponent(q),
          {signal: controller.signal})
        if (!controller.signal.aborted) setResult({query: q, sources: data.sources})
      } catch (error) {
        if (!controller.signal.aborted) setResult({query: q, sources: [], error: (error as Error).message})
      }
    }, 650)
    return () => { clearTimeout(timer); controller.abort() }
  }, [q])
  if (q.length < 2 || q.length > 160) return null
  const current = result?.query === q ? result : undefined
  return <section aria-label="Digital discovery">
    <h2>Digital libraries</h2>
    <p role="status">{!api ? 'Digital discovery requires the live library service.' :
      current?.error || (!current ? 'Checking digital catalogues…' : '')}</p>
    {current?.sources.map(source => <details key={source.source}>
      <summary>{source.source} · {source.status === 'ok' ? source.records.length + ' matches' : source.status}</summary>
      <p>{source.cached ? 'Cached' : 'Checked'} {new Date(source.checked_at).toLocaleString()}</p>
      {source.records.map(book => <p key={book.url}><a href={book.url} target="_blank" rel="noreferrer">
        {book.title}</a> · {book.author} · {book.access}</p>)}
    </details>)}
    <p><a href={'/student/suggestions?title=' + encodeURIComponent(q)}>Request this title for the library</a></p>
  </section>
}
