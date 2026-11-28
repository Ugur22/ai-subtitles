import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { purgeStoredShareTokens } from './hooks/useJobStorage'

// Before the first render: hooks read localStorage while rendering, so share
// tokens stored by older versions must be gone before any of them runs.
purgeStoredShareTokens()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
