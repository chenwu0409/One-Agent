import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import './index.css'
import App from './app'
import { TooltipProvider } from '@/components/ui/tooltip'

const container = document.getElementById('root')
if (!container) throw new Error('找不到挂载点 #root')

createRoot(container).render(
  <StrictMode>
    <TooltipProvider>
      <App />
    </TooltipProvider>
  </StrictMode>,
)
