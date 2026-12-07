import { lazy, Suspense } from 'react'
import { Routes, Route } from 'react-router'
import { AppLayout } from './components/layout/AppLayout'
import Dashboard from './pages/Dashboard'
import Payments from './pages/Payments'
import Transactions from './pages/Transactions'
import Payroll from './pages/Payroll'
import Escrow from './pages/Escrow'
import Settings from './pages/Settings'
import Admin from './pages/Admin'
import Checkout from './pages/Checkout'
import { AppProviders } from './providers/AppProvider'
import { MotionConfig } from 'framer-motion'
import Landing from './pages/Landing'
import Sites from './pages/Sites'

const SiteEditor = lazy(() => import('./pages/SiteEditor'))
const PublicSite = lazy(() => import('./pages/PublicSite'))

function App() {
  return (
    <MotionConfig reducedMotion="user">
      <Routes>
        <Route
          path="/:slug"
          element={
            <Suspense fallback={<main className="min-h-screen bg-white" />}>
              <PublicSite />
            </Suspense>
          }
        />
        <Route element={<AppProviders />}>
          <Route path="/" element={<Landing />} />
          <Route element={<AppLayout />}>
            <Route path="/app" element={<Dashboard />} />
            <Route path="/sites" element={<Sites />} />
            <Route
              path="/sites/:siteId/edit"
              element={
                <Suspense fallback={<p className="py-12 text-center text-sm">Loading editor…</p>}>
                  <SiteEditor />
                </Suspense>
              }
            />
            <Route path="/payments" element={<Payments />} />
            <Route path="/transactions" element={<Transactions />} />
            <Route path="/payroll" element={<Payroll />} />
            <Route path="/escrow" element={<Escrow />} />
            <Route path="/admin" element={<Admin />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/pay/:id" element={<Checkout />} />
          </Route>
        </Route>
      </Routes>
    </MotionConfig>
  )
}

export default App
