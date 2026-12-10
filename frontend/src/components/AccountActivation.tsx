import { useEffect, useState } from 'react'

export function AccountActivation() {
  const [password, setPassword] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [token] = useState(() => new URLSearchParams(location.hash.slice(1)).get('access_token'))
  useEffect(() => { history.replaceState(null, '', location.pathname) }, [])
  if (!token) return <><h1>Activation link unavailable</h1>
    <p>Open the most recent invitation or recovery email from the library.</p></>
  return <><h1>Set your institutional password</h1>
    <form onSubmit={async event => {
      event.preventDefault()
      setBusy(true)
      try {
        const url = import.meta.env.VITE_SUPABASE_URL
        const key = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY
        if (!url || !key) throw new Error('Institutional activation is awaiting configuration.')
        const result = await fetch(url+'/auth/v1/user', {method:'PUT', redirect:'error',
          headers:{Authorization:'Bearer '+token, apikey:key, 'Content-Type':'application/json'},
          body:JSON.stringify({password})})
        if (!result.ok) throw new Error('Password update failed. Check the link expiry and password requirements.')
        location.replace('/student/login')
      } catch (error) { setMessage((error as Error).message) }
      finally { setBusy(false) }
    }}>
      <label>New password<input type="password" autoComplete="new-password" minLength={12}
        maxLength={256} required value={password} onChange={event => setPassword(event.target.value)}/></label>
      <button disabled={busy}>Set password</button>
      <p role="alert">{message}</p>
    </form></>
}
