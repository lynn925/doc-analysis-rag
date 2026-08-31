import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import { bootstrapTheme } from './hooks/useTheme'
import './index.css'

// M8: 在 React 挂载前同步应用主题，避免首屏闪一下亮色（FOUC）
bootstrapTheme()

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)