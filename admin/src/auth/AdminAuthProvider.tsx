import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import bs58 from 'bs58'
import { useWallet } from '@solana/wallet-adapter-react'
import { configureAdminApi } from '../services/api'
import {
  adminLogout,
  adminMe,
  adminPasswordLogin,
  adminSetupCredentials,
  adminVerifyTotp,
  adminWalletChallenge,
  adminWalletLogin,
  type AdminUser,
} from '../services/admin'

const STORAGE_KEY = 'veil_admin_session_v1'
const BASE_URL = (process.env.API_URL || 'http://localhost:8000').replace(/\/+$/, '')

interface StoredSession {
  accessToken: string
  refreshToken: string
  setupOnly: boolean
  admin: AdminUser
}

interface AdminAuthContextValue {
  status: 'loading' | 'guest' | 'setup_required' | 'authenticated'
  admin: AdminUser | null
  mfaToken: string | null
  error: string | null
  busy: boolean
  clearError: () => void
  cancelMfa: () => void
  loginWithPassword: (email: string, password: string) => Promise<void>
  loginWithWallet: () => Promise<void>
  verifyTotp: (code: string) => Promise<void>
  completeCredentialSetup: (email: string, password: string, fullName?: string) => Promise<void>
  refreshProfile: () => Promise<void>
  logout: () => Promise<void>
}

const AdminAuthContext = createContext<AdminAuthContextValue | null>(null)

function loadStored(): StoredSession | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    return JSON.parse(raw) as StoredSession
  } catch {
    return null
  }
}

export function AdminAuthProvider({ children }: { children: ReactNode }) {
  const { publicKey, signMessage, disconnect } = useWallet()
  const [session, setSession] = useState<StoredSession | null>(() => loadStored())
  const [bootstrapping, setBootstrapping] = useState(() => Boolean(loadStored()))
  const [mfaToken, setMfaToken] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const sessionRef = useRef<StoredSession | null>(session)
  const refreshPromiseRef = useRef<Promise<string | null> | null>(null)

  const applySession = useCallback((next: StoredSession | null) => {
    sessionRef.current = next
    setSession(next)
    try {
      if (next) localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
      else localStorage.removeItem(STORAGE_KEY)
    } catch {
      // ignore storage quota errors
    }
  }, [])

  const tryRefresh = useCallback(async (): Promise<string | null> => {
    if (refreshPromiseRef.current) return refreshPromiseRef.current
    const current = sessionRef.current
    if (!current?.refreshToken) return null

    const run = (async () => {
      try {
        const res = await fetch(`${BASE_URL}/v1/admin/auth/refresh`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ refreshToken: current.refreshToken }),
        })
        if (!res.ok) return null
        const data = (await res.json()) as {
          accessToken: string
          refreshToken: string
          setupOnly: boolean
          admin: AdminUser
        }
        applySession({
          accessToken: data.accessToken,
          refreshToken: data.refreshToken,
          setupOnly: data.setupOnly,
          admin: data.admin,
        })
        return data.accessToken
      } catch {
        return null
      } finally {
        refreshPromiseRef.current = null
      }
    })()

    refreshPromiseRef.current = run
    return run
  }, [applySession])

  useLayoutEffect(() => {
    configureAdminApi({
      getAccessToken: () => sessionRef.current?.accessToken ?? null,
      tryRefresh,
      onUnauthorized: () => applySession(null),
    })
  }, [tryRefresh, applySession])

  const refreshProfile = useCallback(async () => {
    if (!sessionRef.current) return
    const res = await adminMe()
    const current = sessionRef.current
    if (!current) return
    applySession({
      ...current,
      setupOnly: res.session.setupOnly,
      admin: res.admin,
    })
  }, [applySession])

  useEffect(() => {
    if (!sessionRef.current) {
      setBootstrapping(false)
      return
    }
    void refreshProfile()
      .catch(() => applySession(null))
      .finally(() => setBootstrapping(false))
  }, [refreshProfile, applySession])

  const loginWithPassword = useCallback(
    async (email: string, password: string) => {
      setBusy(true)
      setError(null)
      try {
        const res = await adminPasswordLogin(email, password)
        if (res.mfaRequired && res.mfaToken) {
          setMfaToken(res.mfaToken)
          return
        }
        if (res.accessToken && res.refreshToken && res.admin) {
          setMfaToken(null)
          applySession({
            accessToken: res.accessToken,
            refreshToken: res.refreshToken,
            setupOnly: res.setupOnly,
            admin: res.admin,
          })
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Sign-in failed.')
      } finally {
        setBusy(false)
      }
    },
    [applySession],
  )

  const loginWithWallet = useCallback(async () => {
    if (!publicKey || !signMessage) {
      setError('Connect an authorized Solana wallet first.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      const address = publicKey.toBase58()
      const challenge = await adminWalletChallenge(address)
      const sigBytes = await signMessage(new TextEncoder().encode(challenge.message))
      const res = await adminWalletLogin(address, bs58.encode(sigBytes), challenge.message)
      if (res.mfaRequired && res.mfaToken) {
        setMfaToken(res.mfaToken)
        return
      }
      if (res.accessToken && res.refreshToken && res.admin) {
        setMfaToken(null)
        applySession({
          accessToken: res.accessToken,
          refreshToken: res.refreshToken,
          setupOnly: res.setupOnly,
          admin: res.admin,
        })
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Wallet sign-in failed.')
    } finally {
      setBusy(false)
    }
  }, [publicKey, signMessage, applySession])

  const verifyTotp = useCallback(
    async (code: string) => {
      if (!mfaToken) return
      setBusy(true)
      setError(null)
      try {
        const res = await adminVerifyTotp(mfaToken, code)
        if (res.accessToken && res.refreshToken && res.admin) {
          setMfaToken(null)
          applySession({
            accessToken: res.accessToken,
            refreshToken: res.refreshToken,
            setupOnly: res.setupOnly,
            admin: res.admin,
          })
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : '2FA verification failed.')
      } finally {
        setBusy(false)
      }
    },
    [mfaToken, applySession],
  )

  const completeCredentialSetup = useCallback(
    async (email: string, password: string, fullName?: string) => {
      setBusy(true)
      setError(null)
      try {
        const res = await adminSetupCredentials(email, password, fullName)
        const current = sessionRef.current
        if (!current) return
        applySession({
          accessToken: res.accessToken,
          refreshToken: current.refreshToken,
          setupOnly: res.setupOnly,
          admin: res.admin,
        })
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Could not save admin credentials.')
      } finally {
        setBusy(false)
      }
    },
    [applySession],
  )

  const logout = useCallback(async () => {
    try {
      if (sessionRef.current) await adminLogout()
    } catch {
      // best-effort revoke
    } finally {
      applySession(null)
      setMfaToken(null)
      try {
        await disconnect()
      } catch {
        // ignore wallet disconnect errors
      }
    }
  }, [applySession, disconnect])

  const status: AdminAuthContextValue['status'] = bootstrapping
    ? 'loading'
    : !session
      ? 'guest'
      : session.setupOnly || session.admin.mustCompleteSetup
        ? 'setup_required'
        : 'authenticated'

  const value = useMemo<AdminAuthContextValue>(
    () => ({
      status,
      admin: session?.admin ?? null,
      mfaToken,
      error,
      busy,
      clearError: () => setError(null),
      cancelMfa: () => setMfaToken(null),
      loginWithPassword,
      loginWithWallet,
      verifyTotp,
      completeCredentialSetup,
      refreshProfile,
      logout,
    }),
    [
      status,
      session?.admin,
      mfaToken,
      error,
      busy,
      loginWithPassword,
      loginWithWallet,
      verifyTotp,
      completeCredentialSetup,
      refreshProfile,
      logout,
    ],
  )

  return <AdminAuthContext.Provider value={value}>{children}</AdminAuthContext.Provider>
}

export function useAdminAuth() {
  const ctx = useContext(AdminAuthContext)
  if (!ctx) throw new Error('useAdminAuth must be used inside AdminAuthProvider')
  return ctx
}
