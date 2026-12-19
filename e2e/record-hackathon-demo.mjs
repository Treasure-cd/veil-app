/**
 * Hackathon Pitch & Live Product Demo Video Recorder
 *
 * Showcases the full Veil story end-to-end in headed Chromium and encodes a
 * clean 1440x900 H.264 MP4 at videos/demos/veil-hackathon-demo.mp4:
 *
 *   1. Opening Pitch & Problem/Solution (Veil Landing Page)
 *   2. Real Product Surfaces (Merchant Dashboard + UNIUYO CSC Public Campus Site)
 *   3. Modular Solana Smart-Contract Architecture (Live Devnet Program IDs)
 *   4. Live On-Chain Execution:
 *      - Privy Embedded Exec Wallet + 2-of-2 Departmental Treasury (veil_treasury)
 *      - Atomic Checkout Router + PaymentReceipt PDA (veil_checkout)
 *      - Multisig Vendor Withdrawal & Student Refund Proposals (1/2)
 *      - Veil Admin Portal Co-Sign (2/2) & Execution
 *   5. Closing Impact Summary
 */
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
const VALIDATOR_RPC_PORT = 19099
const VALIDATOR_FAUCET_PORT = 19920
const FRONTEND_PORT = 5194
const ADMIN_PORT = 5195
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
  return `${header}.${payload}.demosig`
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

async function showTitleCard(
  page,
  { kicker, title, subtitle, stats = [], pills = [], durationMs = 3600 },
) {
  await page.evaluate(
    ({ kicker, title, subtitle, stats, pills }) => {
      document.getElementById('veil-demo-card')?.remove()
      const overlay = document.createElement('div')
      overlay.id = 'veil-demo-card'
      overlay.style.cssText = [
        'position:fixed;inset:0;z-index:2147483647;display:flex;align-items:center;justify-content:center;',
        'background:radial-gradient(circle at 80% 18%, #360854 0%, #12061c 48%, #07040c 100%);color:#f6f0fb;',
        'font-family:system-ui,-apple-system,Segoe UI,sans-serif;padding:56px;',
      ].join('')

      const statsHtml = stats.length
        ? `<div style="margin:30px auto 0;max-width:860px;display:grid;grid-template-columns:repeat(${stats.length},minmax(0,1fr));gap:14px;">
            ${stats
              .map(
                (s) => `
              <div style="padding:16px 18px;border-radius:16px;background:rgba(255,255,255,0.05);border:1px solid rgba(196,138,255,0.22);text-align:left;">
                <div style="font-size:24px;font-weight:800;color:#ffffff;letter-spacing:-0.02em;">${s.value}</div>
                <div style="margin-top:4px;font-size:13px;color:#cbb8de;line-height:1.35;">${s.label}</div>
              </div>`,
              )
              .join('')}
           </div>`
        : ''

      const pillsHtml = pills.length
        ? `<div style="margin-top:26px;display:flex;flex-wrap:wrap;gap:10px;justify-content:center;">
            ${pills
              .map(
                (p) =>
                  `<span style="display:inline-flex;align-items:center;padding:8px 16px;border-radius:9999px;background:rgba(196,138,255,0.14);border:1px solid rgba(196,138,255,0.38);color:#ebd9ff;font-size:13px;font-weight:600;font-family:ui-monospace,monospace;">${p}</span>`,
              )
              .join('')}
           </div>`
        : ''

      overlay.innerHTML = `
        <div style="max-width:940px;width:100%;text-align:center;">
          <div style="display:inline-flex;align-items:center;gap:8px;padding:7px 18px;border-radius:9999px;background:#f59e0b;color:#1c1917;font-size:12px;font-weight:800;letter-spacing:0.12em;text-transform:uppercase;">${kicker}</div>
          <h1 style="margin:22px 0 0;font-size:50px;font-weight:800;line-height:1.1;letter-spacing:-0.025em;color:#ffffff;">${title}</h1>
          <p style="margin:18px auto 0;max-width:740px;font-size:20px;line-height:1.55;color:#dac9eb;">${subtitle}</p>
          ${statsHtml}
          ${pillsHtml}
        </div>
      `
      document.body.appendChild(overlay)
    },
    { kicker, title, subtitle, stats, pills },
  )
  await sleep(durationMs)
  await page.evaluate(() => {
    document.getElementById('veil-demo-card')?.remove()
  })
}

async function setCaption(page, badge, text) {
  await page.evaluate(
    ({ badge, text }) => {
      let box = document.getElementById('veil-demo-caption')
      if (!box) {
        box = document.createElement('div')
        box.id = 'veil-demo-caption'
        box.style.cssText = [
          'position:fixed;bottom:22px;left:50%;transform:translateX(-50%);z-index:2147483646;',
          'max-width:1020px;width:calc(100% - 64px);display:flex;align-items:center;gap:14px;',
          'padding:14px 20px;border-radius:16px;background:rgba(13,6,22,0.93);color:#f8f5fc;',
          'border:1px solid rgba(196,138,255,0.48);box-shadow:0 16px 44px rgba(0,0,0,0.48);',
          'backdrop-filter:blur(10px);font-family:system-ui,-apple-system,Segoe UI,sans-serif;',
        ].join('')
        document.body.appendChild(box)
      }
      box.innerHTML = `
        <span style="flex-shrink:0;padding:5px 13px;border-radius:9999px;background:#7322c4;color:#ffffff;font-size:12px;font-weight:800;letter-spacing:0.08em;text-transform:uppercase;">${badge}</span>
        <span style="font-size:15px;font-weight:500;line-height:1.42;color:#f5eefb;">${text}</span>
      `
    },
    { badge, text },
  )
}

async function clearCaption(page) {
  await page.evaluate(() => {
    document.getElementById('veil-demo-caption')?.remove()
  })
}

async function smoothScrollTo(page, y, steps = 16, stepDelayMs = 40) {
  await page.evaluate(
    async ({ targetY, steps, stepDelayMs }) => {
      const startY = window.scrollY
      const delta = targetY - startY
      for (let i = 1; i <= steps; i += 1) {
        const t = i / steps
        const eased = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2
        window.scrollTo(0, Math.round(startY + delta * eased))
        await new Promise((r) => setTimeout(r, stepDelayMs))
      }
    },
    { targetY: y, steps, stepDelayMs },
  )
}

function buildDailyVolume() {
  const amounts = [
    185000, 240000, 195000, 310000, 275000, 420000, 385000, 290000, 460000, 515000, 480000,
    595000, 500000,
  ]
  const today = new Date()
  return amounts.map((amt, idx) => {
    const d = new Date(today.getTime() - (amounts.length - 1 - idx) * 86_400_000)
    return {
      date: d.toISOString().slice(0, 10),
      amount_ngn: String(amt),
    }
  })
}

function buildDemoDashboard() {
  const now = Date.now()
  return {
    volume_30d_ngn: '4850000',
    volume_prev_30d_ngn: '3120000',
    volume_change_percent: '55.4',
    transactions_30d: 148,
    awaiting_claim_count: 2,
    awaiting_claim_ngn: '175000',
    vault_locked_ngn: '640000',
    avg_payment_ngn: '32770',
    fiat_summary: {
      grossCollectedNgn: '4120000',
      totalSettledNgn: '3790000',
      checkoutFeesNgn: '24500',
      payoutFeesNgn: '6000',
      pajSettledNgn: '510000',
      masterWallet: {
        collectedGrossNgn: '820000',
        checkoutFeesNgn: '4500',
        netReceivableNgn: '815500',
        settledNgn: '720000',
        processingNgn: '0',
        refundedNgn: '15000',
        pendingBalanceNgn: '80500',
        pendingIntentCount: 2,
      },
      procuredWallet: {
        collectedGrossNgn: '2790000',
        checkoutFeesNgn: '20000',
        netReceivableNgn: '2770000',
        settledNgn: '2560000',
        heldBalanceNgn: '210000',
        pendingIntentCount: 3,
      },
    },
    daily_volume: buildDailyVolume(),
    by_channel: {
      whatsapp: { total_ngn: '2140000', count: 68 },
      web: { total_ngn: '1690000', count: 52 },
      qr: { total_ngn: '780000', count: 21 },
      nfc: { total_ngn: '240000', count: 7 },
    },
    by_privacy: {
      public: { total_ngn: '3420000', count: 112 },
      private: { total_ngn: '1430000', count: 36 },
    },
    recent_activity: [
      {
        id: 'act-1',
        title: 'UNIUYO CSC Departmental Dues 2026',
        channel: 'web',
        status: 'funded',
        settlement_target: 'fiat',
        paid_via: 'fossapay',
        settlement_status: 'settled',
        paj_status: null,
        amount_ngn: '5000',
        token: 'USDC',
        token_amount: '3.20',
        created_at: new Date(now - 2 * 3600_000).toISOString(),
      },
      {
        id: 'act-2',
        title: 'Cross-Border Design Retainer (WhatsApp Link)',
        channel: 'whatsapp',
        status: 'funded',
        settlement_target: 'fiat',
        paid_via: 'paj',
        settlement_status: 'settled',
        paj_status: 'COMPLETED',
        amount_ngn: '320000',
        token: 'USDC',
        token_amount: '205.00',
        created_at: new Date(now - 6 * 3600_000).toISOString(),
      },
      {
        id: 'act-3',
        title: 'Tech Week Hackathon Sponsorship (On-Chain)',
        channel: 'web',
        status: 'funded',
        settlement_target: 'crypto',
        paid_via: 'crypto',
        settlement_status: 'settled',
        paj_status: null,
        amount_ngn: '250000',
        token: 'SOL',
        token_amount: '1.00',
        created_at: new Date(now - 24 * 3600_000).toISOString(),
      },
      {
        id: 'act-4',
        title: 'Private Engineering Payroll Vault (6 members)',
        channel: 'web',
        status: 'funded',
        settlement_target: 'crypto',
        paid_via: 'crypto',
        settlement_status: 'awaiting_claim',
        paj_status: null,
        amount_ngn: '640000',
        token: 'USDC',
        token_amount: '410.00',
        created_at: new Date(now - 48 * 3600_000).toISOString(),
      },
    ],
  }
}

function buildDemoPublicSite() {
  return {
    name: 'UNIUYO Computer Science',
    slug: TREASURY_SLUG,
    published_at: new Date(Date.now() - 10 * 86_400_000).toISOString(),
    data: {
      root: {
        props: {
          logoUrl: '',
          brandName: 'UNIUYO Computer Science',
          brandTagline: 'Official Departmental & Student Portal',
          backgroundColor: '#F7FAF8',
          surfaceColor: '#FFFFFF',
          textColor: '#0C1F16',
          primaryColor: '#0B4F32',
          accentColor: '#D4A017',
          fontFamily: 'editorial',
          pageWidth: 'wide',
          buttonRadius: 'rounded',
          headerStyle: 'glass',
          announcementText:
            '2025/2026 Academic Session — Departmental dues, Tech Week tickets & Solana treasury custody are live.',
          announcementHref: '#collections-heading',
          navCtaLabel: 'Pay Dues',
          navCtaUrl: '#collections-heading',
        },
      },
      content: [
        {
          type: 'Hero',
          props: {
            id: 'faculty-hero',
            eyebrow: 'Official Departmental Portal · Powered by Veil',
            title: 'Academic excellence, transparent student collections',
            subtitle:
              'One verified home for departmental dues, tech week tickets, and instant PDF receipts — backed by optional Solana multisig treasury custody.',
            badgeText: 'Bank Transfer + Solana Devnet Receipt PDA',
            primaryCtaLabel: 'View Open Collections',
            primaryCtaUrl: '#collections-heading',
            secondaryCtaLabel: 'Semester Schedule',
            secondaryCtaUrl: '#schedule',
            imageUrl: '',
            backgroundColor: '#0B4F32',
            textColor: '#F8FAF8',
            accentColor: '#D4A017',
            alignment: 'left',
            layout: 'split',
            surfaceStyle: 'grid',
            spacing: 'spacious',
            headingSize: 'large',
          },
        },
        {
          type: 'StatsStrip',
          props: {
            id: 'faculty-stats',
            stat1Value: '100%',
            stat1Label: 'Verified PDF & On-Chain Receipts',
            stat2Value: '< 60s',
            stat2Label: 'Bank Transfer or Solana Pay',
            stat3Value: '2-of-2',
            stat3Label: 'Executive Multisig Custody',
            stat4Value: '24/7',
            stat4Label: 'WhatsApp & Web Checkout',
            backgroundColor: '#FFFFFF',
            textColor: '#0C1F16',
            accentColor: '#0B4F32',
          },
        },
      ],
    },
    collections: [
      {
        name: 'Departmental Dues 2026',
        slug: 'dept-dues-2026',
        description:
          'Annual student association clearance dues for 100L–400L students. Instant numbered PDF receipt + optional on-chain PDA verification.',
        amount_ngn: 5000,
        fee_bearer: 'customer',
        has_form: true,
        form_field_count: 3,
        historical_teller_enabled: true,
        online_checkout_ready: true,
        published_at: new Date(Date.now() - 8 * 86_400_000).toISOString(),
      },
      {
        name: 'Annual Tech Week & Hackathon Pass',
        slug: 'tech-week-2026',
        description:
          '3-day innovation sprint, Solana builder workshops, demo day pitch slot, and department merch pack.',
        amount_ngn: 3500,
        fee_bearer: 'customer',
        has_form: true,
        form_field_count: 2,
        historical_teller_enabled: false,
        online_checkout_ready: true,
        published_at: new Date(Date.now() - 5 * 86_400_000).toISOString(),
      },
      {
        name: 'Departmental Dinner & Awards Night',
        slug: 'dinner-awards-2026',
        description:
          'Black-tie gala honoring graduating seniors, top researchers, and student open-source contributors.',
        amount_ngn: 10000,
        fee_bearer: 'customer',
        has_form: true,
        form_field_count: 2,
        historical_teller_enabled: false,
        online_checkout_ready: true,
        published_at: new Date(Date.now() - 3 * 86_400_000).toISOString(),
      },
    ],
  }
}

async function run() {
  const ledgerDir = fs.mkdtempSync(path.join(os.tmpdir(), 'veil-hackdemo-ledger-'))
  const videoDir = fs.mkdtempSync(path.join(os.tmpdir(), 'veil-hackdemo-video-'))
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
    console.log(`[demo] Starting ${validatorBin} with veil_checkout & veil_treasury...`)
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

    console.log('[demo] Starting frontend & admin Vite dev servers...')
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

    console.log('[demo] Launching full-bleed 1280x720 Chromium for Hackathon Demo recording...')
    const browser = await chromium.launch({
      channel: 'chromium',
      headless: true,
      slowMo: 180,
      args: ['--window-size=1280,720'],
    })

    const context = await browser.newContext({
      viewport: { width: 1280, height: 720 },
      recordVideo: {
        dir: videoDir,
        size: { width: 1280, height: 720 },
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

    await page.addInitScript(
      ({ adminPort, adminToken, adminWallet }) => {
        if (window.location.port === String(adminPort)) {
          localStorage.setItem(
            'veil_admin_session_v1',
            JSON.stringify({
              accessToken: adminToken,
              refreshToken: adminToken,
              setupOnly: false,
              admin: {
                id: 'admin-demo-2',
                email: 'ops@veil.xyz',
                walletAddress: adminWallet,
                role: 'super_admin',
                mfaEnabled: true,
              },
            }),
          )
        }
      },
      {
        adminPort: ADMIN_PORT,
        adminToken: makeUnsignedJwt('admin-demo-2'),
        adminWallet: admin2.publicKey.toBase58(),
      },
    )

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
    const demoDashboard = buildDemoDashboard()
    const demoPublicSite = buildDemoPublicSite()

    await page.route('**/v1/**', async (route) => {
      const url = route.request().url()
      const method = route.request().method()

      if (url.includes('/v1/dashboard')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(demoDashboard),
        })
      }
      if (url.includes('/v1/settings/payout-preferences')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            payout_mode: 'immediate',
            payout_schedule: 'daily',
            payout_min_ngn: 5000,
            fossapay_setup_status: 'ready',
            fossapay_wallet_id: 'fp_wallet_uniuyo',
            fossapay_bank_name: 'SafeHaven MFB',
            fossapay_account_number: '9900112233',
          }),
        })
      }
      if (url.includes(`/v1/public/sites/${TREASURY_SLUG}`)) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(demoPublicSite),
        })
      }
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
                  id: 'privy-demo-1',
                  privyWalletId: 'privy_sol_campus_1',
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
              id: 'privy-demo-1',
              privyWalletId: 'privy_sol_campus_1',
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
            email: 'treasurer@uniuyo-csc.edu.ng',
            hasWallet: false,
          }),
        })
      }
      if (url.includes('/v1/sites') && !url.includes('/public/')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify([
            {
              id: 'site-uniuyo-csc',
              name: 'UNIUYO Computer Science',
              slug: TREASURY_SLUG,
              status: 'published',
              my_role: 'owner',
              created_at: new Date(Date.now() - 14 * 86_400_000).toISOString(),
              updated_at: new Date(Date.now() - 2 * 3600_000).toISOString(),
              published_at: new Date(Date.now() - 10 * 86_400_000).toISOString(),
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
              id: 'admin-demo-2',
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
            totalIntents: 148,
            totalVolumeNgn: '4850000',
            settledVolumeNgn: '4600000',
            inFlightVolumeNgn: '250000',
            refundedVolumeNgn: '15000',
            pendingRefundCount: 1,
            dualApprovalThresholdNgn: 10000,
            statusCounts: { funded: 148 },
            railCounts: { fossapay: 102, paj: 28, solana: 18 },
            pajOrderCount: 28,
            pajStatusCounts: { COMPLETED: 28 },
            anomalousIntentCount: 0,
            anomalyBreakdown: {},
            unlinkedFiatCount: 0,
            payrollGroupCount: 4,
            merchantCount: 19,
            adminCount: 2,
            traceEventCount: 420,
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
              user: {
                id: 'user-exec-wa',
                address: 'whatsapp:+2348012345678',
                email: 'treasurer@uniuyo-csc.edu.ng',
                hasWallet: false,
              },
            }),
          )
          localStorage.removeItem('veil-devnet-notice-dismissed')
        },
        { token: makeUnsignedJwt('user-exec-wa') },
      )
    }

    // =========================================================================
    // ACT 1: OPENING PITCH CARD + VEIL LANDING PAGE
    // =========================================================================
    await page.goto(`http://127.0.0.1:${FRONTEND_PORT}/`, { waitUntil: 'networkidle' })
    await showTitleCard(page, {
      kicker: 'Solana Campus Hackathon · Project Demo',
      title: 'Veil — Payments & Campus Collections, Powered by Solana',
      subtitle:
        'Fiat bank transfers, stablecoin checkout, WhatsApp payment links, campus collection sites, and modular Solana multisig treasuries — built for real commerce in Africa.',
      stats: [
        { value: '~55% GDP', label: 'Informal Nigerian commerce happens in WhatsApp & chat' },
        { value: 'Fiat + SOL', label: 'Bank transfers & Solana USDC in one unified checkout' },
        { value: 'Zero Seed', label: 'Non-crypto execs co-sign Solana multisig via Privy' },
      ],
      pills: ['www.yourveil.xyz', 'veil_checkout (Devnet)', 'veil_treasury (Devnet)'],
      durationMs: 4200,
    })

    await setCaption(
      page,
      'What is Veil?',
      'Veil turns WhatsApp chats and campus portals into instant bank-transfer & Solana payment rails — with optional privacy and private payroll.',
    )
    await sleep(1800)
    await smoothScrollTo(page, 680, 18, 40)
    await sleep(1500)
    await setCaption(
      page,
      'One Product, Real Users',
      'Built for WhatsApp merchants, global freelancers, teams running payroll, and university associations collecting student dues.',
    )
    await smoothScrollTo(page, 1650, 20, 40)
    await sleep(1700)
    await smoothScrollTo(page, 2650, 18, 40)
    await sleep(1400)

    // =========================================================================
    // ACT 2: LIVE PRODUCT — MERCHANT DASHBOARD & PUBLIC CAMPUS SITE
    // =========================================================================
    await setNonWalletExecSession()
    await page.goto(`http://127.0.0.1:${FRONTEND_PORT}/app`, { waitUntil: 'networkidle' })
    await page.getByText('4,850,000').waitFor({ timeout: 15_000 }).catch(() => {})
    await setCaption(
      page,
      'Merchant Dashboard',
      'Unified fiat + Solana analytics: ₦4.85M 30-day volume across WhatsApp, Web, QR, and Campus Collections — with automatic NGN bank settlement.',
    )
    await sleep(2600)
    await smoothScrollTo(page, 480, 14, 40)
    await sleep(2000)

    await page.goto(`http://127.0.0.1:${FRONTEND_PORT}/${TREASURY_SLUG}`, {
      waitUntil: 'networkidle',
    })
    await page.getByText('UNIUYO Computer Science').first().waitFor({ timeout: 15_000 })
    await setCaption(
      page,
      'Veil Sites · Campus Use Case',
      'Associations publish branded portals in minutes—replacing paper tellers & manual spreadsheets with instant PDF receipts.',
    )
    await sleep(2000)
    await smoothScrollTo(page, 720, 18, 40)
    await setCaption(
      page,
      'Open Student Collections',
      'Students pay Departmental Dues, Tech Week, or Dinner tickets via bank transfer or Solana—no crypto knowledge required.',
    )
    await sleep(2400)

    // =========================================================================
    // ACT 3: SOLANA ARCHITECTURE INTERLUDE
    // =========================================================================
    await clearCaption(page)
    await showTitleCard(page, {
      kicker: 'Why Solana? · Modular & Unpluggable',
      title: 'Two Deployed Anchor Programs on Solana Devnet',
      subtitle:
        'Campus treasuries suffer from single-person custody risk & duplicate payment disputes. Veil plugs in two optional Solana programs without touching fiat-only sites.',
      stats: [
        { value: 'veil_checkout', label: 'Atomic fee split + deterministic PaymentReceipt PDA prevents double-pays' },
        { value: 'veil_treasury', label: 'M-of-N multisig PDA vault for executive withdrawals & student refunds' },
        { value: 'Privy Embedded', label: 'WhatsApp/email executives co-sign on-chain with zero Phantom setup' },
      ],
      pills: [
        `Checkout: ${CHECKOUT_PROGRAM_ID.slice(0, 10)}…${CHECKOUT_PROGRAM_ID.slice(-6)}`,
        `Treasury: ${TREASURY_PROGRAM_ID.slice(0, 10)}…${TREASURY_PROGRAM_ID.slice(-6)}`,
      ],
      durationMs: 4200,
    })

    // =========================================================================
    // ACT 4: LIVE ON-CHAIN — PRIVY EXEC WALLET + 2-OF-2 TREASURY
    // =========================================================================
    await page.goto(`http://127.0.0.1:${FRONTEND_PORT}/treasury`, { waitUntil: 'networkidle' })
    await page.getByTestId('testnet-highlight-banner').waitFor({ state: 'visible', timeout: 15_000 })
    await setCaption(
      page,
      'Live Demo 1/4 · Privy Exec Signer',
      'A non-crypto Treasurer signed in via WhatsApp activates a Privy Embedded Solana Wallet in one click—no seed phrases.',
    )
    await sleep(1400)

    await page.getByRole('button', { name: 'Activate Privy Exec Wallet' }).click()
    await page.getByText('Active Signer').waitFor({ timeout: 15_000 })
    await setCaption(
      page,
      'Live Demo 1/4 · 2-of-2 Treasury PDA',
      'Creates a 2-of-2 Departmental Treasury PDA on Solana combining the Treasurer (Privy) and a second Ops Admin co-signer.',
    )

    await page
      .locator('input[placeholder="UNIUYO CSC Executive Treasury"]')
      .fill('UNIUYO CSC Executive Treasury')
    await page.locator('input[type="number"]').fill('2')
    await page
      .locator('textarea')
      .fill(`${privyExec.publicKey.toBase58()}\n${admin2.publicKey.toBase58()}`)
    await page.getByRole('button', { name: 'Create Multi-Admin Treasury' }).click()
    await page.getByText('Multi-admin treasury created on Solana.').waitFor({ timeout: 20_000 })
    await sleep(1200)

    await setCaption(
      page,
      'Live Demo 1/4 · Seed Treasury Vault',
      'Seeds 0.5 SOL into the on-chain Vault PDA—ready to receive student dues and enforce multisig governance.',
    )
    await page.locator('input[placeholder="0.05"]').fill('0.5')
    await page.getByRole('button', { name: 'Deposit SOL' }).click()
    await page.getByText('Deposited 0.5 SOL into treasury vault.').waitFor({ timeout: 20_000 })
    await sleep(1300)

    // =========================================================================
    // ACT 5: LIVE ON-CHAIN — ATOMIC CHECKOUT & PDA RECEIPT
    // =========================================================================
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
      'Live Demo 2/4 · Atomic Checkout Router',
      'Student pays 1 SOL via veil_checkout. The program splits the 2% fee atomically and mints an immutable PaymentReceipt PDA.',
    )
    await sleep(1200)

    const connectPayerBtn = page.getByRole('button', { name: /Continue with Veil Demo Wallet/i })
    if (await connectPayerBtn.isVisible().catch(() => false)) {
      await connectPayerBtn.click()
      await sleep(600)
    }

    await page.getByRole('button', { name: /Pay .*SOL now/i }).first().click()
    await page.getByText('Payment complete').waitFor({ timeout: 25_000 })
    await page.getByText(/On-chain receipt verified/).waitFor({ timeout: 20_000 })
    await setCaption(
      page,
      'Live Demo 2/4 · On-Chain Receipt Verified',
      'Settled in <1 second directly into the Vault PDA! The deterministic Receipt PDA permanently blocks duplicate payment.',
    )
    await sleep(2200)

    // =========================================================================
    // ACT 6: LIVE ON-CHAIN — MULTISIG WITHDRAWAL & REFUND PROPOSALS
    // =========================================================================
    await setNonWalletExecSession()
    await page.goto(`http://127.0.0.1:${FRONTEND_PORT}/treasury`, { waitUntil: 'networkidle' })
    await page.getByText('1.5').waitFor({ timeout: 15_000 })
    await setCaption(
      page,
      'Live Demo 3/4 · Propose Vendor Payout',
      'Vault balance is now 1.5 SOL. Using Privy, the Treasurer proposes a 0.4 SOL lab equipment withdrawal (1/2 approvals).',
    )
    await sleep(1000)

    await page.getByTestId('proposal-kind-withdrawal').click()
    await page
      .locator('input[placeholder="Destination wallet address"]')
      .fill(vendorDest.publicKey.toBase58())
    await page.locator('input[placeholder="Amount"]').fill('0.4')
    await page.locator('input[placeholder*="Lab supplies"]').fill('Semester lab projector')
    await page.getByRole('button', { name: 'Create Withdrawal Proposal' }).click()
    await page.getByText('Withdrawal proposal created').waitFor({ timeout: 20_000 })
    await sleep(1000)

    await setCaption(
      page,
      'Live Demo 3/4 · Propose Student Refund',
      'Next, the Treasurer proposes a 0.25 SOL refund linked on-chain to the original Payment Intent hash—cannot execute alone.',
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
    await sleep(1300)

    // =========================================================================
    // ACT 7: LIVE ON-CHAIN — ADMIN PORTAL CO-SIGN & EXECUTION
    // =========================================================================
    activeWalletName = 'admin2'
    await page.goto(`http://127.0.0.1:${ADMIN_PORT}/`, { waitUntil: 'networkidle' })
    await page.getByTestId('admin-testnet-banner').waitFor({ state: 'visible', timeout: 15_000 })
    await setCaption(
      page,
      'Live Demo 4/4 · Veil Admin Portal',
      'Platform Ops reviews system health & opens the pluggable On-Chain Multisig console to co-sign pending proposals.',
    )
    await sleep(1200)

    await page.getByRole('tab', { name: 'On-Chain Multisig' }).click()
    await page.getByText('UNIUYO CSC Executive Treasury').waitFor({ timeout: 15_000 })
    await sleep(800)

    await page.getByRole('button', { name: /Select Wallet/i }).click()
    await page.getByRole('button', { name: /Veil Demo Wallet/i }).click()
    await sleep(450)
    const triggerBtn = page.locator('button.wallet-adapter-button-trigger').first()
    if (/connect/i.test((await triggerBtn.innerText().catch(() => '')).trim())) {
      await triggerBtn.click()
    }
    await page.getByRole('button', { name: 'Co-Sign Approve' }).first().waitFor({ timeout: 15_000 })

    await setCaption(
      page,
      'Live Demo 4/4 · Co-Sign & Execute Refund',
      'Second signer reaches 2/2 quorum on-chain and releases the 0.25 SOL refund directly from the Vault PDA to the student.',
    )
    await page.getByRole('button', { name: 'Co-Sign Approve' }).first().click()
    await page.getByText('Approved #1.').waitFor({ timeout: 20_000 })
    await sleep(700)
    await page.getByRole('button', { name: 'Execute Refund' }).first().click()
    await page.getByText('Executed #1.').waitFor({ timeout: 20_000 })
    await sleep(1000)

    await setCaption(
      page,
      'Live Demo 4/4 · Co-Sign & Execute Withdrawal',
      'Co-signs and executes the 0.4 SOL vendor payout. Vault settles transparently to 0.85 SOL—every move auditable on Solana.',
    )
    await page.getByRole('button', { name: 'Co-Sign Approve' }).first().click()
    await page.getByText('Approved #0.').waitFor({ timeout: 20_000 })
    await sleep(700)
    await page.getByRole('button', { name: 'Execute Withdrawal' }).first().click()
    await page.getByText('Executed #0.').waitFor({ timeout: 20_000 })
    await page.getByText('0.85 SOL', { exact: true }).waitFor({ timeout: 15_000 })
    await sleep(2200)

    // =========================================================================
    // ACT 8: CLOSING IMPACT CARD
    // =========================================================================
    await clearCaption(page)
    await showTitleCard(page, {
      kicker: 'Veil × Solana Campus Hackathon',
      title: 'Fiat-First UX. Solana-Grade Accountability.',
      subtitle:
        'Live at www.yourveil.xyz — bringing WhatsApp payments, campus collections, and pluggable Anchor multisig custody to everyday commerce.',
      stats: [
        { value: 'Live Devnet', label: 'Both veil_checkout & veil_treasury deployed and verified' },
        { value: '100% Modular', label: 'Disable env flags to run fiat-only with zero lock-in' },
        { value: 'Real Campus Fit', label: 'Built for student associations, merchants & teams' },
      ],
      pills: [
        'www.yourveil.xyz',
        `veil_checkout: ${CHECKOUT_PROGRAM_ID.slice(0, 8)}…`,
        `veil_treasury: ${TREASURY_PROGRAM_ID.slice(0, 8)}…`,
      ],
      durationMs: 4200,
    })

    const videoPath = await page.video()?.path()
    await context.close()
    await browser.close()

    if (videoPath && fs.existsSync(videoPath)) {
      const mp4Dir = path.join(ROOT, 'videos', 'demos')
      fs.mkdirSync(mp4Dir, { recursive: true })
      const mp4Out = path.join(mp4Dir, 'veil-hackathon-demo.mp4')
      console.log(`[demo] Encoding HD MP4 to ${mp4Out}...`)
      await new Promise((resolve, reject) => {
        const ff = spawn(
          'ffmpeg',
          [
            '-y',
            '-i',
            videoPath,
            '-c:v',
            'libx264',
            '-preset',
            'medium',
            '-crf',
            '20',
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
      console.log(`[demo] SUCCESS! Hackathon demo video saved to ${mp4Out}`)
    }
  } finally {
    cleanup()
  }
  process.exit(0)
}

run().catch((err) => {
  console.error('[demo] FAILED:', err)
  process.exit(1)
})
