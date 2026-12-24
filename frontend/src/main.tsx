import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import Entry from './pages/Entry'
import ChatPage from './pages/ChatPage'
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
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  </QueryClientProvider>,
)
