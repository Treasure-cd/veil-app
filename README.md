# Veil

### Payments made easy.

**Fiat payments, cross-border settlement, and payroll in one place.**

Veil is a payments and payroll app for the people who get paid in chat: WhatsApp vendors, global freelancers, and small teams. Customers pay by bank transfer or stablecoin, cross-border clients settle in stablecoins, and vendors receive naira in their linked bank account. Privacy is optional.

**Live app:** [www.yourveil.xyz](https://www.yourveil.xyz)

**Demo video (57s, MP4):** [Open the demo release](https://github.com/Devonlegend/veil-app/releases/tag/demo-video)

> **Status:** Working prototype. Bank-transfer and stablecoin checkout, WhatsApp payment links, payroll, and opt-in escrow are implemented. Fiat payouts require FossaPay credentials. The escrow program is deployed on devnet; the mainnet deployment is pending. Optional private receiving and payroll vaults use Umbra. See [Project Status](#project-status) for the full breakdown.

---

## Demo

- **Live app:** https://www.yourveil.xyz
- **Demo video (MP4, 57s):** https://github.com/Devonlegend/veil-app/releases/tag/demo-video
- **What the video shows:** WhatsApp checkout, creating a payment request and QR code, the transaction list, the escrow workspace, and payroll.

---

## The Problem

**Money moves through chat. Payments don't.**

Commerce in Nigeria runs on DMs, but payments are scattered across disconnected apps, bank transfers, and screenshots.

- **~55% of Nigeria's GDP is informal** (Moody's). Most of that commerce happens in chat.
- **~9%** is the average cost to send $200 to sub-Saharan Africa, versus **~6%** globally (World Bank). Getting paid from abroad is still slow and expensive.

**Payment history is exposed.** A vendor who accepts digital payments can reveal their full transaction history and balance; a team paid digitally can make everyone's salary visible. For people whose income is their livelihood, that is a real cost.

## One Product, Three People

Same product. Same simple flow.

- **WhatsApp Vendor** — collects customer payments right inside chat.
- **Global Freelancer** — bills international clients with one link.
- **Small Team** — pays staff together in one scheduled batch.

## How It Works

No account for payers. No extra app for the vendor.

1. Send a message on WhatsApp.
2. Get an instant payment link or QR.
3. The customer pays by bank transfer or stablecoin, without signing up.
4. Naira lands in the linked bank account.

### Borderless

No correspondent banks. No waiting days.

- The client pays from abroad, in fiat or stablecoin.
- Veil settles the cross-border leg in stablecoins.
- Naira reaches the linked Nigerian bank account.

### Private When You Want It

Privacy is optional.

- **Private receiving** — keep incoming earnings out of public view.
- **Private payroll vaults** — pay a team in one batch without making salaries public.

Public payments remain available; the private option is there when it matters.

## Features

### Accept payments in chat
Customers can pay by Nigerian bank transfer or stablecoin from the same checkout link. Payers do not need an account, and vendors do not need another app.

### Payment links and QR
Create a request in naira, share a link or QR, and get paid. The checkout works in any chat and on any phone.

### Cross-border settlement
International clients pay from abroad. Veil settles the cross-border leg in stablecoins and pays out naira to the linked bank account.

### Payroll
Add recipients manually or import a CSV, set a release date, fund once, and release. Optional private payroll vaults keep salaries out of public view.

### Escrow
Hold funds until delivery, then release them in a batch. Cancel and refund paths are included. This is an opt-in rail for conditional payments.

> **You don't need to know how it settles. That's the point.**

**Settlement infrastructure:** USDT on Solana · optional privacy with Umbra · [yourveil.xyz](https://www.yourveil.xyz)

Sources: Moody's (Nigeria informal economy); [World Bank Remittance Prices Worldwide](https://remittanceprices.worldbank.org/).

---

> **Product experience:** fiat-first. Customers pay by bank transfer or stablecoin; vendors receive naira. The Solana components below are the settlement and escrow infrastructure behind that experience.

## Technology Stack

### Frontend
- React, TypeScript, Vite, Tailwind CSS, React Router
- `@solana/web3.js`, `@solana/kit`, Wallet Standard, Solana Wallet Adapter
- `@umbra-privacy/sdk` for private USDC notes and encrypted payroll vaults

### Backend
- Python, FastAPI, SQLModel, SQLAlchemy (async), PostgreSQL, Alembic
- `solana-py` / `solders` for on-chain account parsing and transaction verification
- FossaPay for naira settlement; WhatsApp Cloud API for chat checkout

### Blockchain
- Solana (devnet deployment; mainnet-capable)
- Anchor / Rust escrow program
- SPL Token and Associated Token Accounts
- Umbra privacy protocol

### Authentication

Veil uses wallet-based authentication. Users connect their Solana wallet and sign a challenge message. The backend verifies the signature and issues a JSON Web Token (JWT) for subsequent requests. This avoids requiring a conventional password-based account.

---

## Solana Integrations

Veil uses Solana libraries and SDKs across the stack:

| Area | Implementation |
|---|---|
| Escrow program | `programs/veil_escrow` — Anchor/Rust; PDA accounts, SPL Token CPI, time-gated batched releases, release bitmap, allowlist/pause, cancel/refund |
| Client transactions | `frontend/src/lib/escrow.ts` — manual Anchor instruction encoding with `@solana/web3.js`; `frontend/src/lib/umbra.ts` — Umbra notes, ZK proofs and encrypted payroll vault |
| Wallet authentication | `backend/app/routers/auth.py` — ed25519 challenge signature verification and JWT issuance |
| Backend chain reader | `backend/app/services/solana_escrow.py` — `solders`/`solana-py` account parsing and transaction verification |
| Payments | USDC/SOL SPL transfers, associated token accounts, on-chain confirmation checks |
| Privacy | Umbra shielded USDC checkout and encrypted payroll deposits/withdrawals |

---

## Deployed Program

Veil's escrow program is a Rust program built with **Anchor** and deployed to **Solana devnet**. It is not a generic SPL transfer: it enforces the committed recipients and amounts, gates release by time, supports batched releases, and exposes cancel and refund paths.

| Network | Program ID | Framework |
|---|---|---|
| Devnet | `8FD1Wg64zrjWZ75bRU1SMotq3jms1BJU1wtNpLacGfnn` | Anchor / Rust |

- **Explorer:** https://explorer.solana.com/address/8FD1Wg64zrjWZ75bRU1SMotq3jms1BJU1wtNpLacGfnn?cluster=devnet
- **ProgramData:** `5sHQek81zhnwUmr2kxoQ2dDa5qt7WKsa3PSjjcVts3si`
- **Config PDA:** `3CwD96BYJy1k4LR9grcCkTg76tKyZZSaekVVQJ7gZNqp` (initialized with devnet USDC `4zMMC9srt5Ri5X14GAgXhaHii3GnPAEERYPJgZJDncDU`)
- **Mainnet:** not deployed yet.

---

## Architecture

Veil separates its frontend, backend and blockchain responsibilities.

```text
                 VEIL
                  |
       +----------+----------+
       |                     |
    FRONTEND               BACKEND
       |                     |
       |                 FastAPI
       |                     |
       |              Authentication
       |              Payment APIs
       |              Payroll APIs
       |              Webhooks
       |                     |
       |                 PostgreSQL
       |
       +-------- Solana --------+
                    |
              Wallets & SPL tokens
                    |
              Anchor escrow program
                    |
              Umbra privacy protocol
```

### Repository Structure

```text
veil/
├── frontend/
│   ├── src/
│   │   ├── lib/escrow.ts
│   │   ├── lib/umbra.ts
│   │   ├── pages/Escrow.tsx
│   │   └── ...
│   ├── public/
│   ├── package.json
│   └── ...
│
├── backend/
│   ├── alembic/
│   ├── app/
│   │   ├── models/
│   │   ├── routers/
│   │   │   └── escrow.py
│   │   └── services/
│   │       └── solana_escrow.py
│   ├── core/
│   ├── main.py
│   ├── pyproject.toml
│   └── ...
│
├── programs/
│   └── veil_escrow/
│       ├── src/
│       └── tests/
│
├── docs/
│   ├── solana-payroll-escrow.md
│   └── escrow-implementation.md
│
├── Anchor.toml
└── README.md
```

The frontend handles the user interface, wallet interactions, transaction signing and communication with the backend. The backend handles authentication, data persistence, API operations and server-side business logic. The Anchor program enforces escrow rules on-chain. Blockchain transactions are signed by users through their connected wallets.

---

## Getting Started

### Prerequisites

- Node.js 20+
- pnpm
- Python 3.14+
- uv
- PostgreSQL
- Rust, Solana CLI and Anchor (for the escrow program)
- A Solana-compatible wallet, such as Phantom or Solflare

### 1. Clone the Repository

```bash
git clone https://github.com/Devonlegend/veil-app.git
cd veil-app
```

### 2. Set Up the Backend

```bash
cd backend
```

Install dependencies using uv:

```bash
uv sync
```

Create the environment file and set at least the following:

```bash
cp .env.example .env
```

- `DATABASE_URL_DEV` — PostgreSQL connection string
- `JWT_SECRET` — at least 32 characters
- `SOLANA_NETWORK=devnet` and `SOLANA_RPC_URL=https://api.devnet.solana.com`
- `ESCROW_PROGRAM_ID=8FD1Wg64zrjWZ75bRU1SMotq3jms1BJU1wtNpLacGfnn`
- `FOSSAPAY_API_KEY`, `FOSSAPAY_SECRET`, `FOSSAPAY_WEBHOOK_SECRET` — required by the settings model; use placeholders for a crypto-only local demo (fiat calls will not work)

See `core/config.py` for all fields and `backend/.env.example` for a template.

Ensure PostgreSQL is running and the database is configured, then run migrations:

```bash
uv run alembic upgrade head
```

Start the development server:

```bash
uv run uvicorn main:app --reload
```

The API is available at `http://localhost:8000`, with interactive documentation at `http://localhost:8000/docs`.

### 3. Build the Escrow Program

The program is already deployed on devnet at `8FD1Wg64zrjWZ75bRU1SMotq3jms1BJU1wtNpLacGfnn`. To build it locally:

```bash
anchor build
```

To deploy your own instance to devnet:

```bash
anchor deploy --provider.cluster devnet
```

Set the resulting program ID in `ESCROW_PROGRAM_ID` (backend) and `ESCROW_PROGRAM_ID`/`VITE_ESCROW_PROGRAM_ID` (frontend). The devnet config PDA is already initialized with devnet USDC; a fresh deployment must call `initialize_config` with the upgrade authority and the allowed mint list before creating escrows.

### 4. Set Up the Frontend

Open another terminal:

```bash
cd frontend
pnpm install
```

Create the frontend environment file:

```bash
cp .env.example .env.local
```

Set `API_URL=http://localhost:8000`, `SOLANA_NETWORK=devnet`, and `ESCROW_PROGRAM_ID=8FD1Wg64zrjWZ75bRU1SMotq3jms1BJU1wtNpLacGfnn`, then start the development server:

```bash
pnpm dev
```

Vite prints the local development URL in the terminal. The escrow feature is opt-in: leave the program ID empty to disable it.

---

## API

The backend exposes versioned routes under `/v1`.

| Route | Purpose |
|---|---|
| `/v1/auth/challenge` | Generate a wallet authentication challenge |
| `/v1/auth/login` | Verify a wallet signature and issue a JWT |
| `/v1/payments/intents` | Payment intents, checkout links and confirmation |
| `/v1/payroll/groups` | Payroll groups, vault funding and release |
| `/v1/escrow/agreements` | Escrow drafts, on-chain confirmations and reconciliation |
| `/v1/whatsapp` | WhatsApp inbound messages and checkout links |
| `/v1/webhook` | FossaPay/Paj webhook handling |

For complete request and response specifications, see the generated FastAPI documentation at `/docs`.

---

## Project Status

Veil is under active development.

| Component | Status |
|---|---|
| FastAPI backend | Implemented |
| Database models and migrations | Implemented |
| Wallet-based authentication | Implemented |
| Frontend | Implemented |
| Payment requests, links and QR | Implemented |
| USDC and SOL payments | Implemented |
| USDT support | Implemented where the mint is configured |
| WhatsApp checkout bot | Implemented; requires WhatsApp credentials |
| Payroll entry and CSV import | Implemented |
| Payroll vault funding (Umbra) | Implemented; cluster-dependent |
| Escrow program (Anchor/Rust) | Deployed on devnet |
| Escrow API and `/escrow` UI | Implemented |
| FossaPay naira settlement | Implemented; requires production credentials |
| Private settlement (Umbra) | Implemented; cluster-dependent |
| Escrow mainnet deployment | Planned |
| Recurring payroll schedules | Planned |
| Telegram bot | Planned |
| NFC tap-to-pay | Planned |

Feature availability may change as development progresses.

---

## Roadmap

- [x] Support Tether USDT on networks where the mint is configured.
- [x] Complete private checkout and payroll vault integration with Umbra.
- [x] Complete frontend and backend integration.
- [x] Finalise wallet authentication and session persistence.
- [x] Complete payment request and transaction workflows.
- [x] Complete payroll vault funding and scheduled releases.
- [x] Build the WhatsApp payment-request bot.
- [x] Add naira settlement via FossaPay.
- [x] Implement the Anchor escrow program, API and `/escrow` workspace (devnet).
- [ ] Deploy the escrow program to mainnet.
- [ ] Add recurring payroll schedules.
- [ ] Build the Telegram bot.
- [ ] Explore NFC tap-to-pay.
- [ ] Improve transaction tracking and error handling.
- [ ] Prepare for production deployment.

---

## Built With

Veil is an independent project exploring how payments infrastructure can simplify everyday financial workflows for vendors and small businesses, without making them give up their financial privacy.

---

## License

License information will be added.
