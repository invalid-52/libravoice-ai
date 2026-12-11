import { useState, type FormEvent } from 'react'

interface Dashboard {
  role: 'admin'|'librarian'|'student'
  login: string
  students: string[]
  loans: {roll:string; title:string; status:string}[]
}

export function Prototype(){
  const [dashboard,setDashboard]=useState<Dashboard>()
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  async function login(event:FormEvent<HTMLFormElement>){
    event.preventDefault()
    const form=event.currentTarget
    const data=new FormData(form)
    setBusy(true);setError('')
    try {
      const response=await fetch('/api/prototype',{method:'POST',credentials:'omit',
        headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(data))})
      if(!response.ok) throw new Error(response.status===401?'Incorrect prototype ID or password.':'Prototype sign-in is temporarily unavailable.')
      const result:Dashboard=await response.json()
      form.reset();setDashboard(result)
    } catch(failure){setError((failure as Error).message)}
    finally{setBusy(false)}
  }
  return <main className="page" style={{maxWidth:'58rem',margin:'3rem auto',padding:'0 1.25rem'}}>
    <a href="/">LibraVoice</a>
    <h1>{dashboard?({admin:'Administrator',librarian:'Librarian',student:'Student'}[dashboard.role]+' prototype dashboard'):'Prototype sign-in'}</h1>
    <p>Use a demo account to explore sample library records.</p>
    {dashboard ? <>
      <p>Signed in as {dashboard.login} <button onClick={()=>setDashboard(undefined)}>Sign out</button></p>
      {dashboard.role==='admin' && <details><summary>{dashboard.students.length} sample student accounts</summary>
        <ul>{dashboard.students.map(id=><li key={id}>{id}</li>)}</ul></details>}
      <h2>{dashboard.role==='student'?'My sample circulation':'Sample circulation'}</h2>
      {dashboard.loans.length===0 ? <p>No sample loans or reservations for this account.</p> :
        <table><thead><tr><th>Student</th><th>Book</th><th>Status</th></tr></thead>
          <tbody>{dashboard.loans.map(item=><tr key={item.roll}><td>{item.roll}</td><td>{item.title}</td><td>{item.status}</td></tr>)}</tbody></table>}
    </> : <form onSubmit={login}>
      <label>Prototype login ID<input name="login" required autoComplete="off" maxLength={64}/></label>
      <label>Prototype password<input name="password" type="password" required autoComplete="off" maxLength={256}/></label>
      <button disabled={busy}>{busy?'Signing in…':'Sign in to prototype'}</button>
      {error && <p role="alert">{error}</p>}
    </form>}
  </main>
}
