import { matchesCatalogue } from '../catalogueSearch'
import { lazy, Suspense, useEffect, useState, type FormEvent } from 'react'
import { ArrowRight, BookOpen, CalendarCheck, BookPlus, KeyRound, LogOut, Mic, MessageSquare } from 'lucide-react'
import { api, request, studentLinks, useResource } from '../service'
import { ChatAssistant } from './ChatAssistant'
import { DigitalDiscovery } from './DigitalDiscovery'
import { Bookshelf } from './Bookshelf'

const Voice = lazy(() =>
  import('./VoiceAssistantPanel').then((m) => ({ default: m.VoiceAssistantPanel })),
)

interface BookItem {
  id: number
  title: string
  author: string
  branch: string
  category: string
  total_copies: number
  available_copies: number
  shelf_location: string
}

interface ReservationItem {
  reservation_id: string
  student_id: string
  book_id: number
  book_title: string
  book_author: string
  book_branch: string
  accession_number: string | null
  shelf_location: string | null
  status: string
  due_at?: string
  returned_at?: string
  requested_at: string
  cancellation_reason: string | null
}

export function StudentPortal({ path, books }: { path: string; books: BookItem[] }) {
  const [allowed, setAllowed] = useState(false)
  const [checking, setChecking] = useState(Boolean(api))
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [recoveryMessage, setRecoveryMessage] = useState('')
  const [mustChange, setMustChange] = useState(false)
  const [newPassword, setNewPassword] = useState('')
  const [changeMessage, setChangeMessage] = useState('')

  useEffect(() => {
    if (!api) return
    let active = true
    request<{ authenticated: boolean; role?: string; username: string; must_change_password?: boolean }>('/api/auth/student/session')
      .then((session) => {
        if (!active) return
        if (!session.authenticated || (import.meta.env.PROD && session.role !== 'student')) throw new Error('Verified student session required.')
        setAllowed(true)
        setMustChange(Boolean(session.must_change_password))
        setUsername(session.username)
        setChecking(false)
        if (path === '/student/login' && !session.must_change_password) {
          location.replace('/student/dashboard')
        }
      })
      .catch(() => {
        if (!active) return
        setAllowed(false)
        setChecking(false)
        if (path !== '/student/login') {
          location.replace('/student/login')
        }
      })
    return () => {
      active = false
    }
  }, [path])

  const handleLogin = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const loginResult = await request<{must_change_password?:boolean}>('/api/auth/student/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
      })
      if (loginResult.must_change_password) { setMustChange(true); setAllowed(true) } else location.replace('/student/dashboard')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Student sign-in failed.')
    } finally {
      setBusy(false)
    }
  }

  const handleLogout = async () => {
    try {
      await request('/api/auth/student/logout', { method: 'POST' })
    } finally {
      location.replace('/student/login')
    }
  }

  if (!api) {
    return (
      <section className="service-panel">
        <KeyRound />
        <div>
          <h2>Student portal</h2>
          <p>The live library service is unavailable on this site. Sign-in, reservations and book suggestions require the deployed library API.</p>
        </div>
      </section>
    )
  }

  if (checking) {
    return <p role="status">Checking student session…</p>
  }

  if (!allowed) {
    return (
      <>
        <div className="page-heading">
          <div>
            <h1>Student login</h1>
            <p>
              Sign in with your activated PVPSIT email and password. Local classroom accounts use a registration number.
            </p>
          </div>
        </div>

        <form onSubmit={(e) => void handleLogin(e)}>
          <label>
            Institutional email or registration number
            <input
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="Your institutional email"
              autoComplete="username"
              required
            />
          </label>
          <label>
            Password
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Your password"
              autoComplete="current-password"
              required
            />
          </label>
          <button type="submit" disabled={busy}>
            {busy ? 'Signing in…' : 'Sign in'}
          </button>
          <button type="button" disabled={busy} onClick={async () => {
            setRecoveryMessage('')
            if (!username.trim().toLowerCase().endsWith('@pvpsit.ac.in')) {
              setRecoveryMessage('Enter your institutional email above to request recovery.')
              return
            }
            setBusy(true)
            try {
              const result = await request<{message:string}>('/api/auth/student/recover', {
                method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({email:username})})
              setRecoveryMessage(result.message)
            } catch (failure) {setRecoveryMessage((failure as Error).message)}
            finally {setBusy(false)}
          }}>Forgot password?</button>
        </form>
        <p role="status">{recoveryMessage}</p>
        <a href="/student/activate">Activate with a library desk code</a>
        {error && <p role="alert">{error}</p>}
      </>
    )
  }

  if (mustChange) {
    return <>
      <div className="page-heading">
        <h1>Set your new password</h1>
        <p>Change your temporary password to continue.</p>
      </div>
      <form onSubmit={async event => {
        event.preventDefault()
        if (busy) return
        setBusy(true)
        setChangeMessage('')
        try {
          await request('/api/auth/student/change-password', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ current_password: password, new_password: newPassword }),
          })
          location.replace('/student/dashboard')
        } catch (err) {
          setChangeMessage((err as Error).message)
        } finally {
          setBusy(false)
        }
      }}>
        <label>Temporary password
          <input type="password" autoComplete="current-password" required value={password}
            onChange={event => setPassword(event.target.value)} />
        </label>
        <label>New password (at least 12 characters)
          <input type="password" autoComplete="new-password" required minLength={12} maxLength={256}
            value={newPassword} onChange={event => setNewPassword(event.target.value)} />
        </label>
        <button disabled={busy}>Update password</button>
        <button type="button" onClick={() => void handleLogout()}>Sign out</button>
        <p role="alert">{changeMessage}</p>
      </form>
    </>
  }

  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Student portal</h1>
          <p>
            Signed in as <strong>{username}</strong>
          </p>
        </div>
        <button type="button" onClick={() => void handleLogout()}>
          <LogOut size={15} /> Logout
        </button>
      </div>

      <div className="staff-workspace">
        <aside className="staff-rail">
          <nav className="staffnav" aria-label="Student portal navigation">
            {studentLinks.filter(([url]) => username !== 'student' || !['/student/suggestions','/student/bookshelf'].includes(url)).map(([url, label]) => (
              <a
                key={url}
                href={url}
                aria-current={path === url ? 'page' : undefined}
              >
                {label}
                <ArrowRight size={13} />
              </a>
            ))}
          </nav>
        </aside>

        <div className="staff-body">
          {path === '/student/dashboard' && <StudentOverview books={books} registered={username !== 'student'} />}
          {path === '/student/assistant' && <StudentAssistantView />}
          {path === '/student/catalogue' && <StudentCatalogueView books={books} registered={username !== 'student'} />}
          {path === '/student/bookshelf' && username !== 'student' && <Bookshelf />}
          {path === '/student/reservations' && <StudentReservationsView />}
          {path === '/student/suggestions' && (username === 'student'
            ? <p>Sign in with your college registration number to submit a book suggestion.</p>
            : <StudentSuggestionsView />)}
        </div>
      </div>
    </>
  )
}

function StudentOverview({ books, registered }: { books: BookItem[]; registered: boolean }) {
  const { data: reservations } = useResource<ReservationItem[]>(
    '/api/student/reservations',
    [],
  )
  const availableCopies = books.reduce((s, b) => s + b.available_copies, 0)

  return (
    <>
      <h2>Welcome to LibraVoice</h2>
      {registered && <section className="service-panel">
        <BookPlus />
        <div>
          <h3>Suggest a book</h3>
          <p>Recommend a title and track the library’s decision.</p>
          <a className="action-pill" href="/student/suggestions">Open suggestion box <ArrowRight size={15} /></a>
        </div>
      </section>}

      <div className="journey">
        <section>
          <BookOpen />
          <h3>Explore catalogue</h3>
          <p>
            {books.length} titles · {availableCopies} available physical copies
          </p>
          <a className="action-pill" href="/student/catalogue">
            Browse books <ArrowRight size={15} />
          </a>
        </section>

        <section>
          <Mic />
          <h3>Chat &amp; Voice AI</h3>
          <p>Ask questions or reserve books via text chat or Gemini Live voice.</p>
          <a className="action-pill" href="/student/assistant">
            Open assistant <ArrowRight size={15} />
          </a>
        </section>

        <section>
          <CalendarCheck />
          <h3>My reservations</h3>
          <p>{reservations.length} reservation(s) on your account.</p>
          <a className="action-pill" href="/student/reservations">
            View reservations <ArrowRight size={15} />
          </a>
        </section>
      </div>
    </>
  )
}

function StudentAssistantView() {
  const [mode, setMode] = useState<'chat' | 'voice'>('chat')
  return (
    <>
      <h2>AI Library Assistant</h2>
      <p>
        Switch between continuous text chat and live browser voice. Both modes use the
        real library database and support demo book reservations.
      </p>
      <div className="mode-tabs" role="tablist" aria-label="Assistant mode">
        <button
          type="button"
          aria-pressed={mode === 'chat'}
          onClick={() => setMode('chat')}
        >
          <MessageSquare size={15} /> Chat mode
        </button>
        <button
          type="button"
          aria-pressed={mode === 'voice'}
          onClick={() => setMode('voice')}
        >
          <Mic size={15} /> Voice mode
        </button>
      </div>
      {mode === 'chat' ? (
        <ChatAssistant />
      ) : (
        <Suspense fallback={<p>Loading voice assistant…</p>}>
          <Voice apiBaseUrl={api} />
        </Suspense>
      )}
    </>
  )
}

function StudentCatalogueView({ books, registered }: { books: BookItem[]; registered: boolean }) {
  const [query, setQuery] = useState('')
  const [branch, setBranch] = useState('')
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [busyId, setBusyId] = useState<number | null>(null)

  const branches = [...new Set(books.map((b) => b.branch))].sort()
  const filtered = books.filter(
    (b) =>
      (!branch || b.branch === branch) &&
      matchesCatalogue(b, query),
  )

  const reserveBook = async (book: BookItem) => {
    setBusyId(book.id)
    setMsg('')
    setErr('')
    try {
      const res = await request<ReservationItem>('/api/student/reservations', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ book_id: book.id }),
      })
      setMsg(
        `Demo reservation ${res.reservation_id} submitted (${res.status}) for "${res.book_title}".`,
      )
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Unable to reserve book.')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <>
      <h2>Explore catalogue &amp; reserve</h2>
      <DigitalDiscovery query={query} canSave={registered} />
      <div className="filters">
        <input
          aria-label="Search books"
          placeholder="Search by title, author, ISBN, or branch…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <select
          aria-label="Branch filter"
          value={branch}
          onChange={(e) => setBranch(e.target.value)}
        >
          <option value="">All branches</option>
          {branches.map((b) => (
            <option key={b}>{b}</option>
          ))}
        </select>
      </div>
      {msg && <p role="status">{msg}</p>}
      {err && <p role="alert">{err}</p>}
      {filtered.map((b) => (
        <div className="row" key={b.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
          <div>
            <strong>{b.title}</strong> · {b.author}
            <br />
            <small>
              #{b.id} · {b.branch} · {b.available_copies} of {b.total_copies} available ·{' '}
              {b.shelf_location}
            </small>
          </div>
          <button
            type="button"
            disabled={b.available_copies === 0 || busyId === b.id}
            onClick={() => void reserveBook(b)}
          >
            {busyId === b.id
              ? 'Reserving…'
              : b.available_copies > 0
                ? 'Reserve (Demo)'
                : 'Unavailable'}
          </button>
          {registered && <button type="button" onClick={async () => {
            try {
              await request('/api/student/bookmarks/'+b.id, {method: 'PUT'})
              setMsg('Saved '+b.title+' to your bookshelf.')
              setErr('')
            } catch (error) { setErr((error as Error).message) }
          }}>Save to bookshelf</button>}
        </div>
      ))}
    </>
  )
}

function StudentReservationsView() {
  const [now,setNow]=useState(Date.now)
  useEffect(()=>{
    const clock=window.setInterval(()=>setNow(Date.now()),60_000)
    return ()=>window.clearInterval(clock)
  },[])
  const [refresh, setRefresh] = useState(0)
  const { data: reservations, error } = useResource<ReservationItem[]>(
    `/api/student/reservations?r=${refresh}`,
    [],
  )
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  const cancel = async (id: string) => {
    setMsg('')
    setErr('')
    try {
      await request(`/api/student/reservations/${id}/cancel`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reason: 'Cancelled by student' }),
      })
      setMsg(`Reservation ${id} cancelled.`)
      setRefresh((n) => n + 1)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Unable to cancel reservation.')
    }
  }

  return (
    <>
      <h2>My reservations</h2>
      <p>
        Demo reservations start as <strong>PENDING</strong> until approved by a librarian.
        They do not mark books as issued.
      </p>
      {error && <p role="alert">{error}</p>}
      {msg && <p role="status">{msg}</p>}
      {err && <p role="alert">{err}</p>}
      {reservations.length === 0 ? (
        <p>No reservations yet.</p>
      ) : (
        reservations.map((r) => (
          <div
            className="row"
            key={r.reservation_id}
            style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}
          >
            <div>
              <strong>{r.book_title}</strong> ({r.reservation_id}) ·{' '}
              <strong>{r.status}</strong>{r.due_at && !r.returned_at && <span> · {new Date(r.due_at).getTime()<now?'Overdue since':'Due'} {new Date(r.due_at).toLocaleString()}</span>}
              <br />
              <small>
                Requested {new Date(r.requested_at).toLocaleString()}
                {r.accession_number ? ` · Copy: ${r.accession_number}` : ''}
                {r.shelf_location ? ` · ${r.shelf_location}` : ''}
              </small>
            </div>
            {(r.status === 'PENDING' || r.status === 'CONFIRMED') && (
              <button type="button" onClick={() => void cancel(r.reservation_id)}>
                Cancel
              </button>
            )}
          </div>
        ))
      )}
    </>
  )
}


interface StudentSuggestion {
  reason: string
  history: {status:string; note:string|null; at:string}[]
  id: number
  title: string
  author: string
  publisher: string | null
  status: string
  admin_note: string | null
}

function StudentSuggestionsView() {
  const categories = ['New book','Additional copies','New edition','Digital resource','Academic textbook',
    'Research resource','Infrastructure','Catalogue correction','Unavailable resource','Application feature','General feedback']
  const [category, setCategory] = useState('New book')
  const bibliographic = categories.indexOf(category) < 6
  const [message, setMessage] = useState('')
  const [revision, setRevision] = useState(0)
  const [submitting, setSubmitting] = useState(false)
  const { data: suggestions, error } = useResource<StudentSuggestion[]>(`/api/student/suggestions?r=${revision}`, [])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting) return
    const form = event.currentTarget
    setSubmitting(true)
    setMessage('')
    try {
      await request('/api/student/suggestions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(Object.fromEntries([...new FormData(form)].filter(([, value]) => value !== ''))),
      })
      form.reset()
      setCategory('New book')
      setMessage('Your suggestion has been sent to the library team.')
      setRevision(value => value + 1)
    } catch (err) {
      setMessage((err as Error).message)
    } finally {
      setSubmitting(false)
    }
  }

  return <>
    <h2>Suggestion Centre</h2>
    <form onSubmit={event => void submit(event)}>
      <label>Request category<select name="category" value={category} onChange={e=>setCategory(e.target.value)}>
        {categories.map(name=><option key={name}>{name}</option>)}</select></label>
      <label>{bibliographic ? 'Book title' : 'Subject'}<input name="title" defaultValue={new URLSearchParams(location.search).get('title')?.slice(0,255) || ''} required minLength={2} maxLength={255} /></label>
      {bibliographic && <>
        <label>Author<input name="author" maxLength={255}/></label>
        <label>Publisher<input name="publisher" maxLength={180}/></label>
        <details><summary>Edition and course details</summary>
          <label>ISBN<input name="isbn" maxLength={20}/></label>
          <label>Edition<input name="edition" maxLength={80}/></label>
          <label>Course or subject<input name="course" maxLength={160}/></label>
          <label>Preferred format<select name="format"><option>Either</option><option>Digital</option><option>Print</option></select></label>
          <label>Number of copies<input name="copies" type="number" min={1} max={100}/></label>
          <label>Academic relevance<textarea name="relevance" maxLength={1000}/></label>
          <label>Additional comments<textarea name="comments" maxLength={1000}/></label>
        </details>
      </>}
      <label>{bibliographic ? 'Why should the library add this book?' : 'Describe your suggestion'}
        <textarea name="reason" required minLength={10} maxLength={2000} />
      </label>
      <button disabled={submitting}>Submit suggestion</button>
    </form>
    <p role="status">{message}</p>
    <h3>My suggestions</h3>
    <p role="alert">{error}</p>
    {!suggestions.length && !error && <p>You haven't submitted any suggestions yet.</p>}
    {suggestions.map(item => <div className="row" key={item.id}>
      <strong>{item.title}</strong> · {item.author}{item.publisher && ' · ' + item.publisher}{' '}
      <span className="suggestion-status" data-status={item.status}>{item.status.replaceAll('_', ' ')}</span>
      {item.admin_note && <p>Library note: {item.admin_note}</p>}
      {item.status==='PENDING' && <details><summary>Edit request</summary>
        <form onSubmit={async event=>{
          event.preventDefault()
          const form=event.currentTarget
          setSubmitting(true)
          try {
            await request('/api/student/suggestions/'+item.id,{method:'PATCH',headers:{'Content-Type':'application/json'},
              body:JSON.stringify(Object.fromEntries(new FormData(form)))})
            setRevision(n=>n+1);setMessage('Request updated.')
          } catch (err) {setMessage((err as Error).message)}
          finally {setSubmitting(false)}
        }}>
          <label>Request title<input name="title" required minLength={2} maxLength={255} defaultValue={item.title}/></label>
          <label>Request details<textarea name="reason" required minLength={10} maxLength={2000} defaultValue={item.reason}/></label>
          <button disabled={submitting}>Save request</button>
        </form></details>}
      {item.history?.length > 0 && <details><summary>Review history</summary><ol>
        {item.history.map((entry,i)=><li key={i}>{new Date(entry.at).toLocaleString()} · {entry.status.replaceAll('_',' ')} {entry.note}</li>)}
      </ol></details>}
      {item.status==='PENDING' && <button onClick={async ()=>{
        if (!window.confirm('Withdraw this pending suggestion?')) return
        try {await request('/api/student/suggestions/'+item.id+'/withdraw',{method:'POST'});setRevision(n=>n+1)}
        catch (err) {setMessage((err as Error).message)}
      }}>Withdraw suggestion</button>}
    </div>)}
  </>
}
