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
const VALIDATOR_RPC_PORT = 18999
const VALIDATOR_FAUCET_PORT = 19910
const FRONTEND_PORT = 5188
const ADMIN_PORT = 5189
const TREASURY_SLUG = 'uniuyo-csc-demo'
const DEMO_INTENT_ID = 'demo-intent-campus'

function resolveTestValidatorBin() {
  const v422 = path.join(
    os.homedir(),
    '.local/share/solana/install/releases/4.2.2/solana-release/bin/solana-test-validator',
  )
  return fs.existsSync(v422) ? v422 : 'solana-test-validator'
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function makeUnsignedJwt(sub) {
  const header = Buffer.from(JSON.stringify({ alg: 'HS256', typ: 'JWT' })).toString('base64url')
  const payload = Buffer.from(
    JSON.stringify({ sub, exp: Math.floor(Date.now() / 1000) + 3600 }),
  ).toString('base64url')
  return `${header}.${payload}.guidesig`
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

async function showTitleCard(page, { kicker, title, subtitle, pills = [], durationMs = 3200 }) {
  await page.evaluate(
    ({ kicker, title, subtitle, pills }) => {
      document.getElementById('veil-guide-card')?.remove()
      const overlay = document.createElement('div')
      overlay.id = 'veil-guide-card'
      overlay.style.cssText = [
        'position:fixed;inset:0;z-index:2147483647;display:flex;align-items:center;justify-content:center;',
        'background:radial-gradient(circle at top right, #2e0042 0%, #0c0712 72%);color:#f4ecf8;',
        'font-family:system-ui,-apple-system,sans-serif;padding:48px;transition:opacity 300ms ease;',
      ].join('')
      const pillsHtml = pills
        .map(
          (p) =>
            `<span style="display:inline-flex;align-items:center;padding:8px 16px;border-radius:9999px;background:rgba(196,138,255,0.14);border:1px solid rgba(196,138,255,0.35);color:#e9d5ff;font-size:14px;font-weight:600;font-family:ui-monospace,monospace;">${p}</span>`,
        )
        .join('')
      overlay.innerHTML = `
        <div style="max-width:860px;text-align:center;">
          <div style="display:inline-block;padding:6px 16px;border-radius:9999px;background:#f59e0b;color:#1c1917;font-size:13px;font-weight:800;letter-spacing:0.12em;text-transform:uppercase;">${kicker}</div>
          <h1 style="margin:22px 0 0;font-size:48px;font-weight:800;line-height:1.12;letter-spacing:-0.02em;color:#ffffff;">${title}</h1>
          <p style="margin:18px auto 0;max-width:680px;font-size:20px;line-height:1.55;color:#d8c8e8;">${subtitle}</p>
          ${pillsHtml ? `<div style="margin-top:28px;display:flex;flex-wrap:wrap;gap:12px;justify-content:center;">${pillsHtml}</div>` : ''}
        </div>
      `
      document.body.appendChild(overlay)
    },
    { kicker, title, subtitle, pills },
  )
  await sleep(durationMs)
  await page.evaluate(() => {
    const el = document.getElementById('veil-guide-card')
    if (el) el.remove()
  })
}

async function setCaption(page, stepBadge, text) {
  await page.evaluate(
    ({ stepBadge, text }) => {
      let box = document.getElementById('veil-guide-caption')
      if (!box) {
        box = document.createElement('div')
        box.id = 'veil-guide-caption'
        box.style.cssText = [
          'position:fixed;bottom:24px;left:50%;transform:translateX(-50%);z-index:2147483646;',
          'max-width:960px;width:calc(100% - 64px);display:flex;align-items:center;gap:14px;',
          'padding:14px 20px;border-radius:16px;background:rgba(15,8,24,0.92);color:#f8f5fc;',
          'border:1px solid rgba(196,138,255,0.45);box-shadow:0 14px 40px rgba(0,0,0,0.42);',
          'backdrop-filter:blur(10px);font-family:system-ui,-apple-system,sans-serif;',
        ].join('')
        document.body.appendChild(box)
      }
      box.innerHTML = `
        <span style="flex-shrink:0;padding:5px 12px;border-radius:9999px;background:#7322c4;color:#ffffff;font-size:12px;font-weight:800;letter-spacing:0.08em;text-transform:uppercase;">${stepBadge}</span>
        <span style="font-size:15px;font-weight:500;line-height:1.4;color:#f4ecf8;">${text}</span>
      `
    },
    { stepBadge, text },
  )
}

async function run() {
  const ledgerDir = fs.mkdtempSync(path.join(os.tmpdir(), 'veil-guide-ledger-'))
  const videoDir = fs.mkdtempSync(path.join(os.tmpdir(), 'veil-guide-video-'))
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
    const validatorBin = resolveTestValidatorBin()
    console.log(`[guide] Starting ${validatorBin} with veil_checkout & veil_treasury...`)
    const validator = spawn(
      validatorBin,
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

    const connection = new Connection(validatorRpc, 'confirmed')
    const privyExec = await Keypair.generate()
    const admin2 = await Keypair.generate()
    const payer = await Keypair.generate()
    const feeWallet = await Keypair.generate()
    const vendorDest = await Keypair.generate()

    await Promise.all([
      airdropAndConfirm(connection, privyExec.publicKey, 5_000_000_000),
      airdropAndConfirm(connection, admin2.publicKey, 2_000_000_000),
      airdropAndConfirm(connection, payer.publicKey, 5_000_000_000),
    ])

    const walletsByName = { admin2, payer }
    let activeWalletName = 'payer'
    let privyWalletProvisioned = false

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

    console.log('[guide] Starting frontend & admin Vite dev servers...')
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
    procs.push(frontendProc, adminProc)

    await Promise.all([
      waitForHttp(`http://127.0.0.1:${FRONTEND_PORT}`),
      waitForHttp(`http://127.0.0.1:${ADMIN_PORT}`),
    ])

    console.log('[guide] Launching headed Chromium for guided walkthrough recording...')
    const browser = await chromium.launch({
      headless: false,
      slowMo: 240,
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
      return connection.sendRawTransaction(tx.serialize(), { skipPreflight: false })
    })
    await page.exposeFunction('__e2eSignTransaction', async (serializedBytes) => {
      const kp = walletsByName[activeWalletName]
      const tx = VersionedTransaction.deserialize(Uint8Array.from(serializedBytes))
      await tx.sign([kp])
      return Array.from(tx.serialize())
    })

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
        name: 'Veil Demo Wallet',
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

    await page.route('**/v1/**', async (route) => {
      const url = route.request().url()
      const method = route.request().method()

      if (url.includes('/v1/multisig/privy/status')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            enabled: true,
            treasuryProgramId: TREASURY_PROGRAM_ID,
            network: 'devnet',
          }),
        })
      }
      if (url.includes('/v1/multisig/privy/wallet') && method === 'GET') {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            wallet: privyWalletProvisioned
              ? {
                  id: 'privy-rec-1',
                  privyWalletId: 'privy_sol_guide_1',
                  address: privyExec.publicKey.toBase58(),
                  provider: 'privy',
                }
              : null,
          }),
        })
      }
      if (url.includes('/v1/multisig/privy/wallet') && method === 'POST') {
        privyWalletProvisioned = true
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            created: true,
            wallet: {
              id: 'privy-rec-1',
              privyWalletId: 'privy_sol_guide_1',
              address: privyExec.publicKey.toBase58(),
              provider: 'privy',
            },
          }),
        })
      }
      if (url.includes('/v1/multisig/privy/sign-and-send') && method === 'POST') {
        const body = route.request().postDataJSON()
        const raw = Buffer.from(body.transactionBase64, 'base64')
        const tx = VersionedTransaction.deserialize(new Uint8Array(raw))
        await tx.sign([privyExec])
        const signature = await connection.sendRawTransaction(tx.serialize(), {
          skipPreflight: false,
        })
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            signature,
            signerAddress: privyExec.publicKey.toBase58(),
            provider: 'privy',
          }),
        })
      }
      if (url.includes('/v1/auth/me')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            id: 'user-exec-wa',
            address: 'whatsapp:+2348012345678',
            hasWallet: false,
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
      if (url.includes('/v1/admin/auth/me')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            session: { setupOnly: false },
            admin: {
              id: 'admin-guide-2',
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
            solana: { ok: true, slot: 534707850 },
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
      return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' })
    })

    async function setNonWalletExecSession() {
      await page.evaluate(
        ({ token }) => {
          localStorage.removeItem('walletName')
          localStorage.setItem(
            'veil_session',
            JSON.stringify({
              token,
              authMethod: 'whatsapp',
              user: { id: 'user-exec-wa', address: 'whatsapp:+2348012345678', hasWallet: false },
            }),
          )
          localStorage.removeItem('veil-devnet-notice-dismissed')
        },
        { token: makeUnsignedJwt('user-exec-wa') },
      )
    }

    // -----------------------------------------------------------------------
    // INTRO TITLE CARD
    // -----------------------------------------------------------------------
    await page.goto(`http://127.0.0.1:${FRONTEND_PORT}/`, { waitUntil: 'domcontentloaded' })
    await setNonWalletExecSession()
    await showTitleCard(page, {
      kicker: 'Solana Devnet · Modular Smart Contract Guide',
      title: 'Veil × Solana Programs',
      subtitle:
        'Atomic Checkout Router + M-of-N Departmental Treasury & Refund Multisig + Privy Embedded Exec Wallets. Fiat-only sites stay 100% unplugged.',
      pills: ['veil_checkout · 8smeFi…6P78GQ', 'veil_treasury · 5wDjby…Nk9j7', 'Privy Embedded Signer'],
      durationMs: 3600,
    })

    // -----------------------------------------------------------------------
    // CHAPTER 1: Privy Embedded Exec Wallet + Departmental Treasury
    // -----------------------------------------------------------------------
    await page.goto(`http://127.0.0.1:${FRONTEND_PORT}/treasury`, { waitUntil: 'networkidle' })
    await page.getByTestId('testnet-highlight-banner').waitFor({ state: 'visible', timeout: 15_000 })
    await setCaption(
      page,
      'Step 1 · Privy Exec Wallet',
      'Campus execs without Phantom sign in via WhatsApp/email and activate a Privy Embedded Solana Wallet in one click.',
    )
    await sleep(1600)

    await page.getByRole('button', { name: 'Activate Privy Exec Wallet' }).click()
    await page.getByText('Active Signer').waitFor({ timeout: 15_000 })
    await setCaption(
      page,
      'Step 1 · 2-of-2 Treasury',
      'The exec creates a 2-of-2 Departmental Treasury PDA combining their Privy wallet and an Ops Admin co-signer.',
    )
    await sleep(1200)

    await page
      .locator('input[placeholder="UNIUYO CSC Executive Treasury"]')
      .fill('UNIUYO CSC Executive Treasury')
    await page.locator('input[type="number"]').fill('2')
    await page
      .locator('textarea')
      .fill(`${privyExec.publicKey.toBase58()}\n${admin2.publicKey.toBase58()}`)
    await page.getByRole('button', { name: 'Create Multi-Admin Treasury' }).click()
    await page.getByText('Multi-admin treasury created on Solana.').waitFor({ timeout: 20_000 })
    await sleep(1400)

    await setCaption(
      page,
      'Step 1 · Vault Deposit',
      'Copy the Receiving Vault PDA for collections/checkout, or seed the treasury directly with 0.5 SOL.',
    )
    await page.locator('input[placeholder="0.05"]').fill('0.5')
    await page.getByRole('button', { name: 'Deposit SOL' }).click()
    await page.getByText('Deposited 0.5 SOL into treasury vault.').waitFor({ timeout: 20_000 })
    await sleep(1600)

    // -----------------------------------------------------------------------
    // CHAPTER 2: Atomic Checkout Router (veil_checkout)
    // -----------------------------------------------------------------------
    await showTitleCard(page, {
      kicker: 'Chapter 2 · veil_checkout',
      title: 'Atomic Checkout & Fee-Split Router',
      subtitle:
        'Single-payment PaymentReceipt PDA prevents double-paying links, splits platform fees atomically, and settles straight into the Treasury Vault PDA.',
      pills: ['Zero double-pays', 'Atomic 2% fee split', 'Verifiable Receipt PDA'],
      durationMs: 2800,
    })

    activeWalletName = 'payer'
    await page.evaluate(() => {
      localStorage.setItem('walletName', JSON.stringify('Veil Demo Wallet'))
    })
    await page.goto(`http://127.0.0.1:${FRONTEND_PORT}/pay/${DEMO_INTENT_ID}`, {
      waitUntil: 'networkidle',
    })
    await page.getByTestId('testnet-highlight-banner').waitFor({ state: 'visible', timeout: 15_000 })
    await setCaption(
      page,
      'Step 2 · On-Chain Checkout',
      'Testnet banner highlights Devnet + active veil_checkout program. Student pays 1 SOL straight into the department Vault PDA.',
    )
    await sleep(1400)

    const connectPayerBtn = page.getByRole('button', { name: /Continue with Veil Demo Wallet/i })
    if (await connectPayerBtn.isVisible().catch(() => false)) {
      await connectPayerBtn.click()
      await sleep(700)
    }

    await page.getByRole('button', { name: /Pay .*SOL now/i }).first().click()
    await page.getByText('Payment complete').waitFor({ timeout: 25_000 })
    await page.getByText(/On-chain receipt verified/).waitFor({ timeout: 20_000 })
    await setCaption(
      page,
      'Step 2 · Receipt Verified',
      'Settled atomically! On-chain PaymentReceipt PDA is verified on Solana Explorer and guards against duplicate payment.',
    )
    await sleep(2400)

    // -----------------------------------------------------------------------
    // CHAPTER 3: Privy Exec proposes Withdrawal & Refund (1/2)
    // -----------------------------------------------------------------------
    await showTitleCard(page, {
      kicker: 'Chapter 3 · veil_treasury',
      title: 'Multisig Withdrawals & Refunds',
      subtitle:
        'Neither a single executive nor Veil alone can move vault funds. Both vendor payouts and payment-referenced refunds require M-of-N approvals.',
      pills: ['Withdrawal Proposals', 'Refund Proposals + Intent Hash', 'Signed via Privy'],
      durationMs: 2800,
    })

    await setNonWalletExecSession()
    await page.goto(`http://127.0.0.1:${FRONTEND_PORT}/treasury`, { waitUntil: 'networkidle' })
    await page.getByText('1.5').waitFor({ timeout: 15_000 })
    await setCaption(
      page,
      'Step 3 · Propose Withdrawal',
      'Vault balance jumped to 1.5 SOL. The non-wallet exec proposes a 0.4 SOL vendor withdrawal via Privy (1/2 approvals).',
    )
    await sleep(1200)

    await page.getByTestId('proposal-kind-withdrawal').click()
    await page
      .locator('input[placeholder="Destination wallet address"]')
      .fill(vendorDest.publicKey.toBase58())
    await page.locator('input[placeholder="Amount"]').fill('0.4')
    await page.locator('input[placeholder*="Lab supplies"]').fill('Semester lab projector')
    await page.getByRole('button', { name: 'Create Withdrawal Proposal' }).click()
    await page.getByText('Withdrawal proposal created').waitFor({ timeout: 20_000 })
    await sleep(1200)

    await setCaption(
      page,
      'Step 3 · Propose Refund',
      'Next, the exec toggles to Refund and proposes returning 0.25 SOL to the payer—hashed on-chain to the original Payment Intent ID.',
    )
    await page.getByTestId('proposal-kind-refund').click()
    await page
      .locator('input[placeholder="Payer refund wallet address"]')
      .fill(payer.publicKey.toBase58())
    await page.locator('input[placeholder="Amount"]').fill('0.25')
    await page
      .locator('input[placeholder*="Duplicate dues payment"]')
      .fill('Overpaid campus dues refund')
    await page.locator('input[placeholder*="Payment Intent ID"]').fill(DEMO_INTENT_ID)
    await page.getByRole('button', { name: 'Create Refund Proposal' }).click()
    await page.getByText('Refund proposal created').waitFor({ timeout: 20_000 })
    await sleep(1600)

    // -----------------------------------------------------------------------
    // CHAPTER 4: Admin Portal Co-Signs & Executes Both On-Chain
    // -----------------------------------------------------------------------
    await showTitleCard(page, {
      kicker: 'Chapter 4 · Veil Admin Portal',
      title: 'Admin Multisig Co-Signing & Execution',
      subtitle:
        'A second authorized admin opens the modular On-Chain Multisig tab in the Admin Portal to co-sign (2/2) and release both payouts.',
      pills: ['2-of-2 Enforced On-Chain', 'Refund + Withdrawal Queue', 'Live Vault Balances'],
      durationMs: 2800,
    })

    activeWalletName = 'admin2'
    await page.goto(`http://127.0.0.1:${ADMIN_PORT}/`, { waitUntil: 'domcontentloaded' })
    await page.evaluate(
      ({ token, walletAddress }) => {
        localStorage.setItem(
          'veil_admin_session_v1',
          JSON.stringify({
            accessToken: token,
            refreshToken: token,
            setupOnly: false,
            admin: {
              id: 'admin-guide-2',
              email: 'ops@veil.xyz',
              walletAddress,
              role: 'super_admin',
              mfaEnabled: true,
            },
          }),
        )
      },
      { token: makeUnsignedJwt('admin-guide-2'), walletAddress: admin2.publicKey.toBase58() },
    )
    await page.reload({ waitUntil: 'networkidle' })
    await page.getByTestId('admin-testnet-banner').waitFor({ state: 'visible', timeout: 15_000 })
    await setCaption(
      page,
      'Step 4 · Admin Multisig',
      'Admin Portal displays the Devnet Testnet highlight and the feature-flagged On-Chain Multisig tab.',
    )
    await sleep(1200)

    await page.getByRole('tab', { name: 'On-Chain Multisig' }).click()
    await page.getByText('UNIUYO CSC Executive Treasury').waitFor({ timeout: 15_000 })
    await sleep(1000)

    await page.getByRole('button', { name: /Select Wallet/i }).click()
    await page.getByRole('button', { name: /Veil Demo Wallet/i }).click()
    await sleep(500)
    const triggerBtn = page.locator('button.wallet-adapter-button-trigger').first()
    if (/connect/i.test((await triggerBtn.innerText().catch(() => '')).trim())) {
      await triggerBtn.click()
    }
    await page.getByRole('button', { name: 'Co-Sign Approve' }).first().waitFor({ timeout: 15_000 })

    await setCaption(
      page,
      'Step 4 · Co-Sign & Execute Refund',
      'Admin 2 co-signs the Refund proposal (2/2) and executes 0.25 SOL back to the student directly from the Vault PDA.',
    )
    await page.getByRole('button', { name: 'Co-Sign Approve' }).first().click()
    await page.getByText('Approved #1.').waitFor({ timeout: 20_000 })
    await sleep(900)
    await page.getByRole('button', { name: 'Execute Refund' }).first().click()
    await page.getByText('Executed #1.').waitFor({ timeout: 20_000 })
    await sleep(1200)

    await setCaption(
      page,
      'Step 4 · Co-Sign & Execute Withdrawal',
      'Admin 2 co-signs and executes the 0.4 SOL Withdrawal to the vendor. Vault balance settles cleanly to 0.85 SOL.',
    )
    await page.getByRole('button', { name: 'Co-Sign Approve' }).first().click()
    await page.getByText('Approved #0.').waitFor({ timeout: 20_000 })
    await sleep(900)
    await page.getByRole('button', { name: 'Execute Withdrawal' }).first().click()
    await page.getByText('Executed #0.').waitFor({ timeout: 20_000 })
    await page.getByText('0.85 SOL').waitFor({ timeout: 15_000 })
    await sleep(2200)

    // -----------------------------------------------------------------------
    // OUTRO SUMMARY CARD
    // -----------------------------------------------------------------------
    await showTitleCard(page, {
      kicker: 'Live on Solana Devnet',
      title: 'Plug In When Needed. Unplug Anytime.',
      subtitle:
        'Unset VITE_VEIL_* env flags and Veil falls back cleanly to fiat-first rails and standard transfers—zero lock-in.',
      pills: [
        `Checkout: ${CHECKOUT_PROGRAM_ID.slice(0, 8)}…`,
        `Treasury: ${TREASURY_PROGRAM_ID.slice(0, 8)}…`,
        'Privy + Wallet Standard',
      ],
      durationMs: 3600,
    })

    const videoPath = await page.video()?.path()
    await context.close()
    await browser.close()

    if (videoPath && fs.existsSync(videoPath)) {
      const mp4Dir = path.join(ROOT, 'videos', 'guides')
      fs.mkdirSync(mp4Dir, { recursive: true })
      const mp4Out = path.join(mp4Dir, 'solana-contracts-guide.mp4')
      console.log(`[guide] Converting recorded guide video to ${mp4Out}...`)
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
      console.log(`[guide] SUCCESS! Guide video saved to ${mp4Out}`)
    }
  } finally {
    cleanup()
  }
  process.exit(0)
}

run().catch((err) => {
  console.error('[guide] FAILED:', err)
  process.exit(1)
})
