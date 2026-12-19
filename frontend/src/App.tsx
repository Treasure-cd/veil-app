import { lazy, Suspense } from 'react'
import { Routes, Route } from 'react-router'
import { AppLayout } from './components/layout/AppLayout'
import Dashboard from './pages/Dashboard'
import Payments from './pages/Payments'
import Transactions from './pages/Transactions'
import Payroll from './pages/Payroll'
import Settings from './pages/Settings'
import Checkout from './pages/Checkout'
import { AppProviders } from './providers/AppProvider'
import { MotionConfig } from 'framer-motion'
import Landing from './pages/Landing'
import Sites from './pages/Sites'
import { isOnChainTreasuryEnabled } from './modules/solana-contracts'

const SiteEditor = lazy(() => import('./pages/SiteEditor'))
const SiteCollections = lazy(() => import('./pages/SiteCollections'))
const SiteInsights = lazy(() => import('./pages/SiteInsights'))
const MyCollections = lazy(() => import('./pages/MyCollections'))
const PublicSite = lazy(() => import('./pages/PublicSite'))
const PublicCollection = lazy(() => import('./pages/PublicCollection'))
const TreasuryPage = lazy(() => import('./modules/solana-contracts/treasury/TreasuryPage'))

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
        <Route
          path="/:siteSlug/collections/:collectionSlug"
          element={
            <Suspense fallback={<main className="min-h-screen bg-white" />}>
              <PublicCollection />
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
            <Route
              path="/sites/:siteId/collections"
              element={
                <Suspense fallback={<p className="py-12 text-center text-sm">Loading collections…</p>}>
                  <SiteCollections />
                </Suspense>
              }
            />
            <Route path="/sites/:siteId/insights" element={<Suspense fallback={<p className="py-12 text-center text-sm">Loading insights…</p>}><SiteInsights /></Suspense>} />
            <Route path="/my-collections" element={<Suspense fallback={<p className="py-12 text-center text-sm">Loading receipts…</p>}><MyCollections /></Suspense>} />
            <Route path="/payments" element={<Payments />} />
            <Route path="/transactions" element={<Transactions />} />
            <Route path="/payroll" element={<Payroll />} />
            {isOnChainTreasuryEnabled() && (
              <Route
                path="/treasury"
                element={
                  <Suspense fallback={<p className="py-12 text-center text-sm">Loading treasury…</p>}>
                    <TreasuryPage />
                  </Suspense>
                }
              />
            )}
            <Route path="/settings" element={<Settings />} />
            <Route path="/pay/:id" element={<Checkout />} />
          </Route>
        </Route>
      </Routes>
    </MotionConfig>
  )
}

export default App
