import { useEffect, useState } from 'react'
import { api, request } from '../service'

interface Source {
  source: string
  status: string
  checked_at: string
  cached: boolean
  records: {title: string; author: string; access: string; url: string}[]
}

export function DigitalDiscovery({ query, canSave = false }: { query: string; canSave?: boolean }) {
  const q = query.trim()
  const [feedback,setFeedback] = useState('')
  const [result, setResult] = useState<{query: string; sources: Source[]; error?: string}>()
  useEffect(() => {
    if (q.length < 2 || q.length > 160) return
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      try {
        const url = import.meta.env.DEV && api
          ? api+'/api/search/unified?q='+encodeURIComponent(q)
          : '/api/discover?q='+encodeURIComponent(q)
        const response = await fetch(url, {signal:controller.signal})
        if (!response.ok) throw new Error('Online catalogue search is temporarily unavailable.')
        const data: {sources: Source[]} = await response.json()
        if (!controller.signal.aborted) setResult({query: q, sources: data.sources})
      } catch (error) {
        if (!controller.signal.aborted) setResult({query: q, sources: [], error: (error as Error).message})
      }
    }, 650)
    return () => { clearTimeout(timer); controller.abort() }
  }, [q])
  if (q.length < 2 || q.length > 160) return null
  const current = result?.query === q ? result : undefined
  const matches = (current?.sources.flatMap(source=>source.records.map(book=>({...book,source:source.source}))) || [])
    .sort((a,b)=>Number(b.title.toLowerCase().startsWith(q.toLowerCase()))-Number(a.title.toLowerCase().startsWith(q.toLowerCase())))
  const encoded = encodeURIComponent(q)
  return <section aria-label="Digital discovery">
    <h2>Digital libraries</h2>
    <p role="status">{current?.error || (!current ? 'Checking digital catalogues…' :
      matches.length ? matches.length+' online catalogue records' : 'No matching records returned by the responding catalogues.')}</p>
    {matches.slice(0,3).map(book=><article className="row" key={book.url}>
      <a href={book.url} target="_blank" rel="noreferrer"><strong>{book.title}</strong></a>
      <p>{book.author} · {book.source} · {book.access}</p>
    </article>)}
    {current?.sources.map(source => <details key={source.source}>
      <summary>{source.source} · {source.status === 'ok' ? source.records.length + ' matches' : source.status}</summary>
      <p>{source.cached ? 'Cached' : 'Checked'} {new Date(source.checked_at).toLocaleString()}</p>
      {source.records.map(book => <p key={book.url}><a href={book.url} target="_blank" rel="noreferrer">
        {book.title}</a> · {book.author} · {book.access}{' '}
        {canSave && <button onClick={async ()=>{
          try {await request('/api/student/reading',{method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({title:book.title,url:book.url})});setFeedback('Saved '+book.title+' to your bookshelf.')}
          catch (err) {setFeedback((err as Error).message)}
        }}>Save to reading list</button>}</p>)}
    </details>)}
    {feedback && <p role="status">{feedback}</p>}
    <p>Search directly for “{q}” on{' '}
      <a href={'https://openlibrary.org/search?q='+encoded} target="_blank" rel="noreferrer">Open Library</a>,{' '}
      <a href={'https://books.google.com/books?q='+encoded} target="_blank" rel="noreferrer">Google Books</a> or{' '}
      <a href={'https://search.worldcat.org/search?q='+encoded} target="_blank" rel="noreferrer">WorldCat</a>.
    </p>
    <p><a href={'/student/suggestions?title=' + encodeURIComponent(q)}>Request this title for the library</a></p>
  </section>
}

