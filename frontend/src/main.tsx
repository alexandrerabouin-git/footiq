import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/plus-jakarta-sans'
import './index.css'
import App from './App.tsx'
import { captureDemoKey } from './demo'
import { ErrorBoundary } from './components/ErrorBoundary'

captureDemoKey()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ErrorBoundary global>
      <App />
    </ErrorBoundary>
  </StrictMode>,
)
