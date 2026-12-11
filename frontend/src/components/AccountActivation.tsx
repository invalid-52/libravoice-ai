import { useEffect, useState } from 'react'
import { request } from '../service'

export function AccountActivation() {
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [completed,setCompleted] = useState(false)
  const [token,setToken] = useState(() => new URLSearchParams(location.hash.slice(1)).get('access_token'))
  useEffect(() => {
    const readNextLink=()=>{
      setToken(new URLSearchParams(location.hash.slice(1)).get('access_token'))
      setPassword('');setCode('');setMessage('');setCompleted(false)
      history.replaceState(null,'',location.pathname)
    }
    history.replaceState(null,'',location.pathname)
    window.addEventListener('hashchange',readNextLink)
    return ()=>window.removeEventListener('hashchange',readNextLink)
  },[])
  if (completed) return <section><h1>Password set</h1><p>Sign in with your institutional account.</p>
    <a href="/student/login">Student login</a>{' · '}<a href="/librarian/login">Librarian login</a></section>
  return <><h1>Set your institutional password</h1>
    <form onSubmit={async event => {
      event.preventDefault()
      setBusy(true)
      try {
        if (!token) {
          await request('/api/auth/student/activate-in-person', {method:'POST',
            headers:{'Content-Type':'application/json'},body:JSON.stringify({code:code.trim(),password})})
          location.replace('/student/login')
          return
        }
        const url = import.meta.env.VITE_SUPABASE_URL
        const key = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY
        if (!url || !key) throw new Error('Institutional activation is awaiting configuration.')
        const result = await fetch(url+'/auth/v1/user', {method:'PUT', redirect:'error',
          headers:{Authorization:'Bearer '+token, apikey:key, 'Content-Type':'application/json'},
          body:JSON.stringify({password})})
        if (!result.ok) throw new Error('Password update failed. Check the link expiry and password requirements.')
        setCompleted(true)
      } catch (error) { setMessage((error as Error).message) }
      finally { setBusy(false) }
    }}>
      {!token && <label>One-time code from the library desk<input required type="password" autoComplete="off"
        value={code} onChange={event=>setCode(event.target.value)} minLength={40} maxLength={128}/></label>}
      <label>New password<input type="password" autoComplete="new-password" minLength={12}
        maxLength={256} required value={password} onChange={event => setPassword(event.target.value)}/></label>
      <button disabled={busy}>Set password</button>
      <p role="alert">{message}</p>
    </form></>
}
