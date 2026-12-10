import { useState } from 'react'
import { request, useResource } from '../service'

interface Student {
  email?: string
  activation_status?: string
  academic_year?: string
  department?: string
  classroom?: string
  section?: string
  institutional?: boolean
  registration_number: string
  is_active: boolean
  must_change_password: boolean
}

export function StudentManagement() {
  const [file, setFile] = useState<File>()
  const [previewed, setPreviewed] = useState(false)
  const [revision, setRevision] = useState(0)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [temporary, setTemporary] = useState<{ registration: string; password: string }>()
  const { data: students, error } = useResource<Student[]>(`/api/admin/students?refresh=${revision}`, [])

  async function manage(student: Student, reset: boolean) {
    if (busy) return
    const registration = student.registration_number
    if (reset && !window.confirm(`Reset the password for ${registration}?`)) return
    setBusy(true)
    setMessage('')
    setTemporary(undefined)
    try {
      const url = `/api/admin/students/${encodeURIComponent(registration)}`
      if (reset) {
        const result = await request<{ temporary_password: string }>(url + '/reset-password', { method: 'POST' })
        setTemporary({ registration, password: result.temporary_password })
      } else {
        await request(url, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ is_active: !student.is_active }),
        })
        setMessage(`${registration} ${student.is_active ? 'disabled' : 'enabled'}.`)
      }
      setRevision(value => value + 1)
    } catch (err) {
      setMessage((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return <>
    <h2>Student accounts</h2>
    <form onSubmit={async event => {
      event.preventDefault()
      if (!file || busy) return
      setBusy(true)
      try {
        const result = await request<{valid:number; flagged:number; inserted:number}>(
          '/api/admin/students/import?apply='+previewed, {method:'POST', body:file,
          headers:{'Content-Type':file.name.toLowerCase().endsWith('.pdf') ? 'application/pdf' : 'text/csv'}})
        setMessage(previewed ? result.inserted+' roster records added.' :
          result.valid+' valid rows. '+result.flagged+' rows require review.')
        setPreviewed(!previewed && result.valid > 0)
      } catch (error) { setMessage((error as Error).message) }
      finally { setBusy(false) }
    }}>
      <label>Institutional roster<input type="file" accept=".pdf,.csv" disabled={busy} required
        onChange={event => {setFile(event.target.files?.[0]); setPreviewed(false)}}/></label>
      <button disabled={!file || busy}>{previewed ? 'Import validated records' : 'Preview roster'}</button>
    </form>
    <p role="alert">{error}</p>
    <p role="status">{message}</p>
    {temporary && <section className="surface">
      <p>Temporary password for {temporary.registration} <code>{temporary.password}</code></p>
      <button type="button" onClick={() => setTemporary(undefined)}>Hide password</button>
    </section>}
    {!students.length && !error && <p>No student accounts are listed.</p>}
    {students.some(student=>student.institutional) && <p>{students.filter(student=>student.activation_status==='eligible').length} roster members eligible for an individual invitation.</p>}
    {students.map(student => <section className="row" key={student.registration_number}>
      <strong>{student.registration_number}</strong>{' '}
      {student.institutional && <p>{student.email} · {student.activation_status?.replaceAll('_',' ')}</p>}
      {student.institutional && <details><summary>{student.academic_year} · {student.classroom || 'Classroom unassigned'}</summary>
        <form onSubmit={async event => {
          event.preventDefault()
          const data = new FormData(event.currentTarget)
          setBusy(true)
          try {
            await request('/api/admin/students/'+encodeURIComponent(student.registration_number)+'/classroom',{
              method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(data))})
            setRevision(value=>value+1);setMessage('Classroom assignment saved.')
          } catch (error) {setMessage((error as Error).message)}
          finally {setBusy(false)}
        }}>
          <label>Department<input name="department" defaultValue={student.department || ''} maxLength={120}/></label>
          <label>Classroom<input name="classroom" defaultValue={student.classroom || ''} maxLength={120}/></label>
          <label>Section<input name="section" defaultValue={student.section || ''} maxLength={120}/></label>
          <button disabled={busy}>Save assignment</button>
        </form></details>}
      <span className="suggestion-status" data-status={student.is_active ? 'APPROVED' : 'REJECTED'}>
        {student.is_active ? 'Active' : 'Disabled'}
      </span>{' '}
      {student.must_change_password && <span className="suggestion-status">Password change required</span>}
      <div className="route-actions">
        <button disabled={busy} onClick={() => void manage(student, false)}>{student.is_active ? 'Disable' : 'Enable'}</button>
        {student.institutional ? <button disabled={busy || !student.is_active} onClick={async () => {
          setBusy(true)
          const url = '/api/admin/students/'+encodeURIComponent(student.registration_number)+'/invitation'
          const invite = (confirm: boolean) => request<{state:string}>(url, {method:'POST',
            headers:{'Content-Type':'application/json'}, body:JSON.stringify({confirm})})
          try {
            let result = await invite(false)
            if (result.state === 'eligible' && window.confirm('Send one activation email for '+student.registration_number+'?')) {
              result = await invite(true)
            }
            setMessage(result.state.replaceAll('_',' '))
          } catch (error) { setMessage((error as Error).message) }
          finally { setBusy(false) }
        }}>Check invitation</button> : <button disabled={busy} onClick={() => void manage(student, true)}>Reset password</button>}
      </div>
    </section>)}
  </>
}
