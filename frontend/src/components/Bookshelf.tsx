import { useState } from 'react'
import { request, useResource } from '../service'

export function Bookshelf() {
  const [revision, refresh] = useState(0)
  const [error, setError] = useState('')
  const books = useResource<{id:number; title:string; author:string}[]>(
    '/api/student/bookmarks?revision=' + revision, [])
  const notices = useResource<{id:number; message:string; unread:boolean}[]>(
    '/api/student/notifications?revision=' + revision, [])
  async function update(path: string, method: string) {
    try {
      await request(path, {method})
      setError('')
      refresh(value => value + 1)
    } catch (err) { setError((err as Error).message) }
  }
  return <><h2>My bookshelf</h2>
    {books.data.map(book => <div className="row" key={book.id}>
      <a href={'/catalogue/'+book.id}>{book.title}</a> · {book.author}{' '}
      <button onClick={() => void update('/api/student/bookmarks/'+book.id,'DELETE')}>Remove</button>
    </div>)}
    {!books.error && !books.data.length && <p>Save titles from the student catalogue to read later.</p>}
    <h2>Library notifications</h2>
    {notices.data.map(note => <div className="row" key={note.id}>{note.message}{' '}
      {note.unread && <button onClick={() => void update('/api/student/notifications/'+note.id,'PATCH')}>Mark read</button>}
    </div>)}
    <p role="alert">{error || books.error || notices.error}</p>
  </>
}
