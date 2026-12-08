import React from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import { App } from './App'
import { getLab } from './store'

// Test hook for the Playwright soak/e2e runs only: opt-in through ?debug in the URL, never active by default.
if (new URLSearchParams(location.search).has('debug')) (window as unknown as { __lab: unknown }).__lab = getLab()

createRoot(document.getElementById('root')!).render(<React.StrictMode><App /></React.StrictMode>)
