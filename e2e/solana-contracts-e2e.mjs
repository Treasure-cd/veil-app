import { spawn } from 'node:child_process'
import crypto from 'node:crypto'
import fs from 'node:fs'
import http from 'node:http'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { createRequire } from 'node:module'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')

const require = createRequire(import.meta.url)
// Resolve Playwright from the globally installed @playwright/cli bundle or local node_modules.
function loadPlaywright() {
  for (const candidate of [
    'playwright',
    '/usr/local/lib/node_modules/@playwright/cli/node_modules/playwright',
    '/usr/local/lib/node_modules/@playwright/cli/node_modules/playwright-core',
  ]) {
    try {
      return require(candidate)
    } catch {
      // try next
    }
  }
  throw new Error('Could not resolve playwright package.')
}

const { chromium } = loadPlaywright()
const frontendRequire = createRequire(path.join(ROOT, 'frontend/package.json'))
const web3 = await import(frontendRequire.resolve('@solana/web3.js'))
const { Connection, Keypair, PublicKey, VersionedTransaction } = web3

const CHECKOUT_PROGRAM_ID = '8smeFisqNYAbb28CKCHvxpv8HxEo1nGTSioMcK6P78GQ'
const TREASURY_PROGRAM_ID = '5wDjby7EyZEeRrEPa8NcNyCiqBuKUcWagAwdvGhNk9j7'
const DEVNET_GENESIS_HASH = 'EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG'
const VALIDATOR_RPC_PORT = 18899
const VALIDATOR_FAUCET_PORT = 19900
const FRONTEND_PORT = 5178
const ADMIN_PORT = 5179
const TREASURY_SLUG = 'uniuyo-csc-demo'
const DEMO_INTENT_ID = 'demo-intent-campus'

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function makeUnsignedJwt(sub) {
  const header = Buffer.from(JSON.stringify({ alg: 'HS256', typ: 'JWT' })).toString('base64url')
  const payload = Buffer.from(
    JSON.stringify({ sub, exp: Math.floor(Date.now() / 1000) + 3600 }),
  ).toString('base64url')
  return `${header}.${payload}.e2esig`
}

async function waitForHttp(url, timeoutMs = 30_000) {
  const start = Date.now()
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url)
      if (res.status < 500) return
    } catch {
      // retry
    }
    await sleep(300)
  }
  throw new Error(`Timed out waiting for ${url}`)
}

async function waitForSolanaRpc(url, timeoutMs = 30_000) {
  const start = Date.now()
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'getHealth' }),
      })
      const json = await res.json()
      if (json.result === 'ok') return
    } catch {
      // retry
    }
    await sleep(400)
  }
  throw new Error(`Timed out waiting for Solana RPC at ${url}`)
}

async function airdropAndConfirm(connection, pubkey, lamports) {
  const sig = await connection.requestAirdrop(pubkey, lamports)
  const bh = await connection.getLatestBlockhash('confirmed')
  await connection.confirmTransaction({ signature: sig, ...bh }, 'confirmed')
}

async function run() {
  const ledgerDir = fs.mkdtempSync(path.join(os.tmpdir(), 'veil-e2e-ledger-'))
  const videoDir = fs.mkdtempSync(path.join(os.tmpdir(), 'veil-e2e-video-'))
  const procs = []
  let rpcProxy = null

  const cleanup = () => {
    if (rpcProxy) {
      try {
        rpcProxy.close()
      } catch {
        // ignore
      }
    }
    for (const p of procs) {
      try {
        p.kill('SIGTERM')
      } catch {
        // ignore
      }
    }
    try {
      fs.rmSync(ledgerDir, { recursive: true, force: true })
    } catch {
      // ignore
    }
  }
  process.on('SIGINT', () => {
    cleanup()
    process.exit(1)
  })

  try {
    console.log('[e2e] Starting local solana-test-validator with veil_checkout & veil_treasury...')
    const validator = spawn(
      'solana-test-validator',
      [
        '--ledger',
        ledgerDir,
        '--rpc-port',
        String(VALIDATOR_RPC_PORT),
        '--faucet-port',
        String(VALIDATOR_FAUCET_PORT),
        '--bpf-program',
        CHECKOUT_PROGRAM_ID,
        path.join(ROOT, 'contract/target/deploy/veil_checkout.so'),
        '--bpf-program',
        TREASURY_PROGRAM_ID,
        path.join(ROOT, 'contract/target/deploy/veil_treasury.so'),
        '--quiet',
      ],
      { stdio: 'ignore' },
    )
    procs.push(validator)

    const validatorRpc = `http://127.0.0.1:${VALIDATOR_RPC_PORT}`
    await waitForSolanaRpc(validatorRpc)

    // Tiny RPC proxy that forwards everything to solana-test-validator,
    // except `getGenesisHash` which returns the Devnet genesis hash so
    // Checkout's cluster-safety check passes against our local validator.
    const proxyPort = VALIDATOR_RPC_PORT + 10
    rpcProxy = http.createServer(async (req, res) => {
      res.setHeader('Access-Control-Allow-Origin', '*')
      res.setHeader('Access-Control-Allow-Methods', 'POST, OPTIONS')
      res.setHeader('Access-Control-Allow-Headers', 'Content-Type, Solana-Client')
      if (req.method === 'OPTIONS') {
        res.writeHead(204)
        res.end()
        return
      }
      const chunks = []
      for await (const chunk of req) chunks.push(chunk)
      const bodyStr = Buffer.concat(chunks).toString('utf8')
      try {
        const parsed = JSON.parse(bodyStr)
        if (!Array.isArray(parsed) && parsed.method === 'getGenesisHash') {
          res.writeHead(200, { 'Content-Type': 'application/json' })
          res.end(JSON.stringify({ jsonrpc: '2.0', id: parsed.id, result: DEVNET_GENESIS_HASH }))
          return
        }
      } catch {
        // forward raw
      }
      const upstream = await fetch(validatorRpc, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: bodyStr,
      })
      const text = await upstream.text()
      res.writeHead(upstream.status, { 'Content-Type': 'application/json' })
      res.end(text)
    })
    await new Promise((resolve) => rpcProxy.listen(proxyPort, '127.0.0.1', resolve))
    const proxyRpcUrl = `http://127.0.0.1:${proxyPort}`

    // Generate & fund E2E actors
    const connection = new Connection(validatorRpc, 'confirmed')
    const admin1 = await Keypair.generate()
    const admin2 = await Keypair.generate()
    const payer = await Keypair.generate()
    const feeWallet = await Keypair.generate()
    const vendorDest = await Keypair.generate()

    console.log('[e2e] Airdropping test SOL to Admin 1, Admin 2, and Payer...')
    await Promise.all([
      airdropAndConfirm(connection, admin1.publicKey, 5_000_000_000),
      airdropAndConfirm(connection, admin2.publicKey, 2_000_000_000),
      airdropAndConfirm(connection, payer.publicKey, 5_000_000_000),
    ])

    const walletsByName = { admin1, admin2, payer }
    let activeWalletName = 'admin1'

    const sharedEnv = {
      ...process.env,
      VITE_SOLANA_NETWORK: 'devnet',
      SOLANA_NETWORK: 'devnet',
      VITE_SOLANA_RPC_URL: proxyRpcUrl,
      SOLANA_RPC_URL: proxyRpcUrl,
      VITE_SOLANA_WS_URL: `ws://127.0.0.1:${VALIDATOR_RPC_PORT + 1}`,
      SOLANA_WS_URL: `ws://127.0.0.1:${VALIDATOR_RPC_PORT + 1}`,
      VITE_API_URL: 'http://127.0.0.1:8000',
      API_URL: 'http://127.0.0.1:8000',
      VITE_VEIL_CHECKOUT_PROGRAM_ID: CHECKOUT_PROGRAM_ID,
      VITE_VEIL_TREASURY_PROGRAM_ID: TREASURY_PROGRAM_ID,
      VITE_VEIL_FEE_WALLET: feeWallet.publicKey.toBase58(),
      VITE_VEIL_FEE_BPS: '200',
    }

    console.log('[e2e] Starting frontend & admin Vite dev servers...')
    const frontendProc = spawn(
      'pnpm',
      ['vite', '--host', '127.0.0.1', '--port', String(FRONTEND_PORT), '--strictPort'],
      { cwd: path.join(ROOT, 'frontend'), env: sharedEnv, stdio: 'pipe' },
    )
    const adminProc = spawn(
      'pnpm',
      ['vite', '--host', '127.0.0.1', '--port', String(ADMIN_PORT), '--strictPort'],
      { cwd: path.join(ROOT, 'admin'), env: sharedEnv, stdio: 'pipe' },
    )
    frontendProc.stderr.on('data', (d) => process.stderr.write(`[frontend] ${d}`))
    adminProc.stderr.on('data', (d) => process.stderr.write(`[admin] ${d}`))
    procs.push(frontendProc, adminProc)

    await Promise.all([
      waitForHttp(`http://127.0.0.1:${FRONTEND_PORT}`),
      waitForHttp(`http://127.0.0.1:${ADMIN_PORT}`),
    ])

    console.log('[e2e] Launching HEADED Chromium with video recording...')
    const browser = await chromium.launch({
      headless: false,
      slowMo: 180,
      args: ['--window-size=1440,900'],
    })

    const context = await browser.newContext({
      viewport: { width: 1440, height: 900 },
      recordVideo: {
        dir: videoDir,
        size: { width: 1440, height: 900 },
      },
    })

    const page = await context.newPage()
    page.on('pageerror', (err) => console.error('[pageerror]', err.message))

    // Expose real cryptographic signing bridge to the injected Wallet Standard wallet
    await page.exposeFunction('__e2eGetActiveWallet', () => {
      const kp = walletsByName[activeWalletName]
      return {
        name: activeWalletName,
        address: kp.publicKey.toBase58(),
        publicKeyBytes: Array.from(kp.publicKey.toBytes()),
      }
    })

    await page.exposeFunction('__e2eSignAndSendTransaction', async (serializedBytes) => {
      const kp = walletsByName[activeWalletName]
      const tx = VersionedTransaction.deserialize(Uint8Array.from(serializedBytes))
      await tx.sign([kp])
      const sig = await connection.sendRawTransaction(tx.serialize(), { skipPreflight: false })
      return sig
    })

    await page.exposeFunction('__e2eSignTransaction', async (serializedBytes) => {
      const kp = walletsByName[activeWalletName]
      const tx = VersionedTransaction.deserialize(Uint8Array.from(serializedBytes))
      await tx.sign([kp])
      return Array.from(tx.serialize())
    })

    // Inject Wallet Standard test wallet before any page script executes
    await page.addInitScript(() => {
      const listeners = new Set()
      let accounts = []

      async function refreshAccount() {
        const info = await window.__e2eGetActiveWallet()
        const acct = {
          address: info.address,
          publicKey: new Uint8Array(info.publicKeyBytes),
          chains: ['solana:devnet', 'solana:mainnet', 'solana:localnet'],
          features: ['solana:signAndSendTransaction', 'solana:signTransaction', 'solana:signMessage'],
        }
        accounts = [acct]
        return acct
      }

      const wallet = {
        version: '1.0.0',
        name: 'Veil E2E Wallet',
        icon: 'data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSIzMiIgaGVpZ2h0PSIzMiI+PGNpcmNsZSBjeD0iMTYiIGN5PSIxNiIgcj0iMTQiIGZpbGw9IiM1YzA0OWYiLz48L3N2Zz4=',
        chains: ['solana:devnet', 'solana:mainnet', 'solana:localnet'],
        get accounts() {
          return accounts
        },
        features: {
          'standard:connect': {
            version: '1.0.0',
            async connect() {
              await refreshAccount()
              for (const fn of listeners) fn({ accounts })
              return { accounts }
            },
          },
          'standard:disconnect': {
            version: '1.0.0',
            async disconnect() {
              accounts = []
              for (const fn of listeners) fn({ accounts })
            },
          },
          'standard:events': {
            version: '1.0.0',
            on(event, listener) {
              if (event === 'change') listeners.add(listener)
              return () => listeners.delete(listener)
            },
          },
          'solana:signAndSendTransaction': {
            version: '1.0.0',
            supportedTransactionVersions: ['legacy', 0],
            async signAndSendTransaction(...inputs) {
              const outputs = []
              for (const input of inputs) {
                const sigBase58 = await window.__e2eSignAndSendTransaction(
                  Array.from(input.transaction),
                )
                // Decode base58 signature into 64 bytes
                const ALPHABET = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
                let bytes = [0]
                for (const ch of sigBase58) {
                  let carry = ALPHABET.indexOf(ch)
                  for (let j = 0; j < bytes.length; j += 1) {
                    carry += bytes[j] * 58
                    bytes[j] = carry & 0xff
                    carry >>= 8
                  }
                  while (carry > 0) {
                    bytes.push(carry & 0xff)
                    carry >>= 8
                  }
                }
                for (let k = 0; k < sigBase58.length && sigBase58[k] === '1'; k += 1) {
                  bytes.push(0)
                }
                outputs.push({ signature: new Uint8Array(bytes.reverse()) })
              }
              return outputs
            },
          },
          'solana:signTransaction': {
            version: '1.0.0',
            supportedTransactionVersions: ['legacy', 0],
            async signTransaction(...inputs) {
              const outputs = []
              for (const input of inputs) {
                const signed = await window.__e2eSignTransaction(Array.from(input.transaction))
                outputs.push({ signedTransaction: new Uint8Array(signed) })
              }
              return outputs
            },
          },
          'solana:signMessage': {
            version: '1.0.0',
            async signMessage(...inputs) {
              return inputs.map((input) => ({
                signedMessage: input.message,
                signature: new Uint8Array(64),
              }))
            },
          },
        },
      }

      window.__e2eSwitchWallet = async () => {
        await refreshAccount()
        for (const fn of listeners) fn({ accounts })
      }

      const register = ({ register: registerWallet }) => registerWallet(wallet)
      window.addEventListener('wallet-standard:app-ready', (event) => register(event.detail))
      window.dispatchEvent(
        new CustomEvent('wallet-standard:register-wallet', {
          detail: register,
          bubbles: false,
          cancelable: false,
          composed: false,
        }),
      )
    })

    // Derive the Vault PDA up front so the mocked invoice points directly to the Treasury Vault!
    const slugHash = crypto.createHash('sha256').update(TREASURY_SLUG).digest()
    const [treasuryPda] = await PublicKey.findProgramAddress(
      [Buffer.from('treasury'), slugHash],
      new PublicKey(TREASURY_PROGRAM_ID),
    )
    const [vaultPda] = await PublicKey.findProgramAddress(
      [Buffer.from('vault'), treasuryPda.toBytes()],
      new PublicKey(TREASURY_PROGRAM_ID),
    )

    let invoiceStatus = 'created'
    let invoiceFundSignature = null

    // Mock only Veil REST API endpoints; all Solana RPC traffic goes LIVE to solana-test-validator!
    await page.route('**/v1/**', async (route) => {
      const url = route.request().url()
      const method = route.request().method()

      if (url.includes('/v1/auth/me')) {
        const activeAddr = walletsByName[activeWalletName].publicKey.toBase58()
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            id: `user-${activeWalletName}`,
            address: activeAddr,
            hasWallet: true,
          }),
        })
      }

      if (url.includes('/v1/sites')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify([
            {
              id: 'site-uniuyo-csc',
              name: 'UNIUYO Computer Science',
              slug: TREASURY_SLUG,
              status: 'published',
            },
          ]),
        })
      }

      if (url.includes(`/v1/payments/intents/${DEMO_INTENT_ID}/confirm-fund`) && method === 'POST') {
        const body = route.request().postDataJSON()
        invoiceStatus = 'funded'
        invoiceFundSignature = body.signature
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            id: DEMO_INTENT_ID,
            userId: 'merchant-1',
            merchantRef: 'UNIUYO Computer Science',
            status: 'funded',
            mint: 'So11111111111111111111111111111111111111112',
            amountAtomic: '1000000000',
            amount_ngn: '250000',
            recipientAddress: vaultPda.toBase58(),
            memo: 'UNIUYO CSC Departmental Dues 2026',
            receiveMode: 'public',
            settlementTarget: 'crypto',
            allowFiatCheckout: false,
            fundSignature: invoiceFundSignature,
            expires_at: new Date(Date.now() + 3600_000).toISOString(),
          }),
        })
      }

      if (url.includes(`/v1/payments/intents/${DEMO_INTENT_ID}`)) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            id: DEMO_INTENT_ID,
            userId: 'merchant-1',
            merchantRef: 'UNIUYO Computer Science',
            status: invoiceStatus,
            mint: 'So11111111111111111111111111111111111111112',
            amountAtomic: '1000000000',
            amount_ngn: '250000',
            recipientAddress: vaultPda.toBase58(),
            memo: 'UNIUYO CSC Departmental Dues 2026',
            receiveMode: 'public',
            settlementTarget: 'crypto',
            allowFiatCheckout: false,
            fundSignature: invoiceFundSignature,
            expires_at: new Date(Date.now() + 3600_000).toISOString(),
          }),
        })
      }

      // Admin Portal API mocks
      if (url.includes('/v1/admin/auth/me')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            session: { setupOnly: false },
            admin: {
              id: 'admin-e2e-1',
              email: 'ops@veil.xyz',
              walletAddress: admin2.publicKey.toBase58(),
              role: 'super_admin',
              mfaEnabled: true,
            },
          }),
        })
      }
      if (url.includes('/v1/admin/overview')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            network: 'devnet',
            totalIntents: 1,
            totalVolumeNgn: '250000',
            settledVolumeNgn: '250000',
            inFlightVolumeNgn: '0',
            refundedVolumeNgn: '0',
            pendingRefundCount: 0,
            dualApprovalThresholdNgn: 10000,
            statusCounts: { funded: 1 },
            railCounts: { solana: 1 },
            pajOrderCount: 0,
            pajStatusCounts: {},
            anomalousIntentCount: 0,
            anomalyBreakdown: {},
            unlinkedFiatCount: 0,
            payrollGroupCount: 0,
            merchantCount: 1,
            adminCount: 2,
            traceEventCount: 3,
          }),
        })
      }
      if (url.includes('/v1/admin/health')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            fossapay: { ok: true },
            pajcash: { ok: true },
            solana: { ok: true, slot: 12345 },
          }),
        })
      }
      if (url.includes('/v1/admin/flows')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ items: [], total: 0 }),
        })
      }

      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({}),
      })
    })

    async function selectTestWallet(pageRef) {
      await pageRef.evaluate(() => {
        localStorage.setItem('walletName', JSON.stringify('Veil E2E Wallet'))
      })
    }

    async function setFrontendSession(walletName) {
      const address = walletsByName[walletName].publicKey.toBase58()
      const userId = `user-${walletName}`
      await page.evaluate(
        ({ token, addr, id }) => {
          localStorage.setItem('walletName', JSON.stringify('Veil E2E Wallet'))
          localStorage.setItem(
            'veil_session',
            JSON.stringify({
              token,
              authMethod: 'wallet',
              user: { id, address: addr, hasWallet: true },
            }),
          )
          localStorage.removeItem('veil-devnet-notice-dismissed')
        },
        { token: makeUnsignedJwt(userId), addr: address, id: userId },
      )
    }

    // -----------------------------------------------------------------------
    // SCENE 1: Frontend /treasury — Create 2-of-2 Departmental Treasury (Admin 1)
    // -----------------------------------------------------------------------
    console.log('[e2e] Scene 1: Opening /treasury as Admin 1...')
    activeWalletName = 'admin1'
    await page.goto(`http://127.0.0.1:${FRONTEND_PORT}/`, { waitUntil: 'domcontentloaded' })
    await setFrontendSession('admin1')

    await page.goto(`http://127.0.0.1:${FRONTEND_PORT}/treasury`, { waitUntil: 'networkidle' })
    await page.getByTestId('testnet-highlight-banner').waitFor({ state: 'visible', timeout: 15_000 })
    await page.getByTestId('devnet-notice').waitFor({ state: 'visible', timeout: 10_000 })
    await sleep(800)

    // Create 2-of-2 treasury with Admin 1 + Admin 2
    await page.locator('input[placeholder="UNIUYO CSC Executive Treasury"]').fill('UNIUYO CSC Executive Treasury')
    await page.locator('input[type="number"]').fill('2')
    await page
      .locator('textarea')
      .fill(`${admin1.publicKey.toBase58()}\n${admin2.publicKey.toBase58()}`)
    await page.getByRole('button', { name: 'Create Multi-Admin Treasury' }).click()
    await page.getByText('Multi-admin treasury created on Solana.').waitFor({ timeout: 20_000 })
    await sleep(1000)

    // Quick Deposit 0.5 SOL into Vault PDA
    await page.locator('input[placeholder="0.05"]').fill('0.5')
    await page.getByRole('button', { name: 'Deposit SOL' }).click()
    await page.getByText('Deposited 0.5 SOL into treasury vault.').waitFor({ timeout: 20_000 })
    await sleep(1000)

    // -----------------------------------------------------------------------
    // SCENE 2: On-Chain Checkout into Treasury Vault (/pay/demo-intent-campus, Payer)
    // -----------------------------------------------------------------------
    console.log('[e2e] Scene 2: Paying Veil Checkout intent via veil_checkout into Treasury Vault PDA...')
    activeWalletName = 'payer'
    await page.goto(`http://127.0.0.1:${FRONTEND_PORT}/pay/${DEMO_INTENT_ID}`, {
      waitUntil: 'networkidle',
    })
    await page.getByTestId('testnet-highlight-banner').waitFor({ state: 'visible', timeout: 15_000 })
    await sleep(800)

    const connectBtn = page.getByRole('button', { name: /Continue with Veil E2E Wallet/i })
    if (await connectBtn.isVisible().catch(() => false)) {
      await connectBtn.click()
      await sleep(600)
    }

    const payBtn = page.getByRole('button', { name: /Pay .*SOL now/i }).first()
    try {
      await payBtn.waitFor({ state: 'visible', timeout: 15_000 })
    } catch (e) {
      const bodyText = await page.locator('body').innerText()
      console.error('[e2e] Scene 2 visible body text:\n', bodyText)
      throw e
    }
    await payBtn.click()

    await page.getByText('Payment complete').waitFor({ timeout: 25_000 })
    await page.getByText(/On-chain receipt verified/).waitFor({ timeout: 20_000 })
    await sleep(1500)

    // -----------------------------------------------------------------------
    // SCENE 3: Admin Multisig Withdrawal + Refund Proposals (/treasury)
    // -----------------------------------------------------------------------
    console.log('[e2e] Scene 3: Admin 1 proposes Withdrawal & Refund; Admin 2 co-signs & executes...')
    activeWalletName = 'admin1'
    await setFrontendSession('admin1')
    await page.goto(`http://127.0.0.1:${FRONTEND_PORT}/treasury`, { waitUntil: 'networkidle' })
    await page.getByText('1.5').waitFor({ timeout: 15_000 })
    await sleep(800)

    // Propose Withdrawal #0 (0.4 SOL to Vendor)
    await page.getByTestId('proposal-kind-withdrawal').click()
    await page
      .locator('input[placeholder="Destination wallet address"]')
      .fill(vendorDest.publicKey.toBase58())
    await page.locator('input[placeholder="Amount"]').fill('0.4')
    await page.locator('input[placeholder*="Lab supplies"]').fill('Semester lab projector')
    await page.getByRole('button', { name: 'Create Withdrawal Proposal' }).click()
    await page.getByText('Withdrawal proposal created').waitFor({ timeout: 20_000 })
    await sleep(800)

    // Propose Refund #1 (0.25 SOL back to Payer, referencing DEMO_INTENT_ID)
    await page.getByTestId('proposal-kind-refund').click()
    await page
      .locator('input[placeholder="Payer refund wallet address"]')
      .fill(payer.publicKey.toBase58())
    await page.locator('input[placeholder="Amount"]').fill('0.25')
    await page.locator('input[placeholder*="Duplicate dues payment"]').fill('Overpaid campus dues refund')
    await page.locator('input[placeholder*="Payment Intent ID"]').fill(DEMO_INTENT_ID)
    await page.getByRole('button', { name: 'Create Refund Proposal' }).click()
    await page.getByText('Refund proposal created').waitFor({ timeout: 20_000 })
    await sleep(1000)

    // Switch to Admin 2 to co-sign & execute BOTH proposals!
    activeWalletName = 'admin2'
    await setFrontendSession('admin2')
    await page.reload({ waitUntil: 'networkidle' })
    await sleep(800)

    // Approve & Execute Proposal #1 (Refund - top of list)
    await page.getByRole('button', { name: 'Approve' }).first().click()
    await page.getByText('Approved proposal #1.').waitFor({ timeout: 20_000 })
    await sleep(600)
    await page.getByRole('button', { name: 'Execute Payout' }).first().click()
    await page.getByText('Executed proposal #1.').waitFor({ timeout: 20_000 })
    await sleep(800)

    // Approve & Execute Proposal #0 (Withdrawal)
    await page.getByRole('button', { name: 'Approve' }).first().click()
    await page.getByText('Approved proposal #0.').waitFor({ timeout: 20_000 })
    await sleep(600)
    await page.getByRole('button', { name: 'Execute Payout' }).first().click()
    await page.getByText('Executed proposal #0.').waitFor({ timeout: 20_000 })
    await sleep(1200)

    // Assert exact on-chain balances after both multisig executions!
    const vaultBal = BigInt(await connection.getBalance(vaultPda, 'confirmed'))
    const vendorBal = BigInt(await connection.getBalance(vendorDest.publicKey, 'confirmed'))
    const feeBal = BigInt(await connection.getBalance(feeWallet.publicKey, 'confirmed'))
    if (vaultBal !== 850_000_000n) {
      throw new Error(`Expected vault balance 0.85 SOL, got ${vaultBal}`)
    }
    if (vendorBal !== 400_000_000n) {
      throw new Error(`Expected vendor balance 0.4 SOL, got ${vendorBal}`)
    }
    if (feeBal !== 20_000_000n) {
      throw new Error(`Expected fee balance 0.02 SOL, got ${feeBal}`)
    }

    // -----------------------------------------------------------------------
    // SCENE 4: Admin Portal — Testnet Highlight + On-Chain Multisig Queue
    // -----------------------------------------------------------------------
    console.log('[e2e] Scene 4: Verifying Admin Portal Testnet highlight & On-Chain Multisig tab...')
    await page.goto(`http://127.0.0.1:${ADMIN_PORT}/`, { waitUntil: 'domcontentloaded' })
    await selectTestWallet(page)
    await page.evaluate(
      ({ token, walletAddress }) => {
        localStorage.setItem(
          'veil_admin_session_v1',
          JSON.stringify({
            accessToken: token,
            refreshToken: token,
            setupOnly: false,
            admin: {
              id: 'admin-e2e-1',
              email: 'ops@veil.xyz',
              walletAddress,
              role: 'super_admin',
              mfaEnabled: true,
            },
          }),
        )
      },
      { token: makeUnsignedJwt('admin-e2e-1'), walletAddress: admin2.publicKey.toBase58() },
    )
    await page.reload({ waitUntil: 'networkidle' })
    await page.getByTestId('admin-testnet-banner').waitFor({ state: 'visible', timeout: 15_000 })
    await sleep(800)

    await page.getByRole('tab', { name: 'On-Chain Multisig' }).click()
    await page.getByText('UNIUYO CSC Executive Treasury').waitFor({ timeout: 15_000 })
    await page.getByText('0.85 SOL').waitFor({ timeout: 15_000 })
    await page.getByText('Overpaid campus dues refund').waitFor({ timeout: 15_000 })
    await page.getByText('Semester lab projector').waitFor({ timeout: 15_000 })
    await sleep(2000)

    const videoPath = await page.video()?.path()
    await context.close()
    await browser.close()

    if (videoPath && fs.existsSync(videoPath)) {
      const mp4Out = path.join(ROOT, 'solana-contracts-e2e.mp4')
      console.log(`[e2e] Converting recorded video to ${mp4Out}...`)
      await new Promise((resolve, reject) => {
        const ff = spawn(
          'ffmpeg',
          [
            '-y',
            '-i',
            videoPath,
            '-c:v',
            'libx264',
            '-pix_fmt',
            'yuv420p',
            '-movflags',
            '+faststart',
            mp4Out,
          ],
          { stdio: 'ignore' },
        )
        ff.on('exit', (code) =>
          code === 0 ? resolve() : reject(new Error(`ffmpeg exited with code ${code}`)),
        )
      })
      fs.rmSync(videoDir, { recursive: true, force: true })
      console.log(`[e2e] SUCCESS! Video saved to ${mp4Out}`)
    }
  } finally {
    cleanup()
  }
  process.exit(0)
}

run().catch((err) => {
  console.error('[e2e] FAILED:', err)
  process.exit(1)
})
