import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import Entry from './pages/Entry'
import ChatPage from './pages/ChatPage'
import Layout from './ops/Layout'
import Settings from './ops/Settings'
import Dashboard from './ops/Dashboard'
import Cases from './ops/Cases'
import '@fontsource-variable/inter'
import './styles/app.css'

const queries = new QueryClient({
  defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
})
createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={queries}>
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Entry />} />
        <Route path="/chat" element={<ChatPage />} />
        <Route path="/ops" element={<Layout />}>
          <Route index element={<Dashboard />} />
          <Route path="shipments" element={<Cases key="shipments" queue="shipments" />} />
          <Route path="conversations" element={<Cases key="inbox" queue="conversations" />} />
          <Route path="review" element={<Cases key="review" queue="review" />} />
          <Route path="analytics" element={<Dashboard analytics />} />
          <Route path="settings" element={<Settings />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  </QueryClientProvider>,
)
