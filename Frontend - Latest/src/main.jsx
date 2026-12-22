import React from 'react'
import ReactDOM from 'react-dom/client'
import { PrimeReactProvider } from 'primereact/api'
import { BrowserRouter } from 'react-router-dom'
import App from './App.jsx'
import ErrorBoundary, { reloadForUpdate } from './components/ErrorBoundary'
import './index.css'
import { initInstall } from './lib/install'
import { initLang } from './i18n/hinglish'
import { initTableExport } from './lib/tableExportDom'
import { initUomHint } from './lib/uomHint'
import { initTooltip } from './lib/tooltip'

// A page file the new version no longer has (the app was updated while this tab was open): reload once to get it.
window.addEventListener('vite:preloadError', (e) => { e.preventDefault(); reloadForUpdate(); });

// Before React renders: the browser's install offer can arrive early and is only sent once.
initInstall()
// Saved language choice (English / Hinglish); applied after the first render.
setTimeout(initLang, 0)
// An Excel button on every plain table (the app's DataTable has its own).
setTimeout(initTableExport, 0)
// A hover hint 'Unit of measurement' on every UOM heading.
setTimeout(initUomHint, 0)
// One wrapped hover hint in place of the browser's plain tooltip, everywhere.
initTooltip()

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    {/* cssLayer: PrimeReact's built-in styles go in the "primereact" layer, so Tailwind classes win (see index.css). */}
    <PrimeReactProvider value={{ cssLayer: true, ripple: false }}>
      <ErrorBoundary>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </ErrorBoundary>
    </PrimeReactProvider>
  </React.StrictMode>,
)
