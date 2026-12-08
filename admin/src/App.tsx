import { AdminAuthProvider, useAdminAuth } from './auth/AdminAuthProvider'
import { AdminPortal } from './pages/AdminPortal'
import { LoginPage } from './pages/LoginPage'
import { SolanaProvider } from './providers/SolanaProvider'

function AdminGate() {
  const { status } = useAdminAuth()

  if (status === 'loading') {
    return (
      <main className="flex min-h-dvh items-center justify-center text-sm text-foreground/60">
        Verifying admin session…
      </main>
    )
  }

  if (status !== 'authenticated') {
    return <LoginPage />
  }

  return <AdminPortal />
}

export default function App() {
  return (
    <SolanaProvider>
      <AdminAuthProvider>
        <AdminGate />
      </AdminAuthProvider>
    </SolanaProvider>
  )
}
