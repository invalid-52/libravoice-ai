import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { Prototype } from './components/Prototype.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {location.pathname.replace(/\/$/,'')==='/prototype' ? <Prototype/> : <App />}
  </StrictMode>,
)
