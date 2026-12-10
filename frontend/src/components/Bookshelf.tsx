import { useState } from 'react'
import { request, useResource } from '../service'

export function Bookshelf() {
  const [revision, refresh] = useState(0)
  const [error, setError] = useState('')
  const books = useResource<{id:number; title:string; author:string}[]>(
    '/api/student/bookmarks?revision=' + revision, [])
  const notices = useResource<{id:number; message:string; unread:boolean}[]>(
    '/api/student/notifications?revision=' + revision, [])
  const digital = useResource<{id:number;title:string;url:string;collection:string;status:string;notes:string}[]>(
    '/api/student/reading?revision='+revision, [])
  const [message,setMessage] = useState('')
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
    <h2>Digital reading lists</h2>
    {!digital.error && !digital.data.length && <p>Search digital libraries in the student catalogue to save a resource.</p>}
    {digital.data.map(item=><details key={item.id}><summary>{item.collection} · {item.title} · {item.status}</summary>
      <p><a href={item.url} target="_blank" rel="noreferrer">Open catalogue record</a></p>
      <form onSubmit={async event=>{
        event.preventDefault()
        const fields=Object.fromEntries(new FormData(event.currentTarget))
        try {await request('/api/student/reading/'+item.id,{method:'PATCH',headers:{'Content-Type':'application/json'},
          body:JSON.stringify(fields)});refresh(n=>n+1);setError('');setMessage('Saved changes to '+item.title+'.')}
        catch(err){setError((err as Error).message)}
      }}>
        <label>Reading list<input name="collection" defaultValue={item.collection} required maxLength={100}/></label>
        <label>Reading status<select name="status" defaultValue={item.status}><option>Saved</option><option>Reading</option><option>Completed</option></select></label>
        <label>Private notes<textarea name="notes" defaultValue={item.notes} maxLength={2000}/></label>
        <button>Save changes</button>
        <button type="button" onClick={()=>void update('/api/student/reading/'+item.id,'DELETE')}>Remove resource</button>
      </form>
    </details>)}
    <p role="status">{message}</p>
    <h2>Library notifications</h2>
    {notices.data.map(note => <div className="row" key={note.id}>{note.message}{' '}
      {note.unread && <button onClick={() => void update('/api/student/notifications/'+note.id,'PATCH')}>Mark read</button>}
    </div>)}
    <p role="alert">{error || books.error || notices.error || digital.error}</p>
  </>
}
