# Veil

### Payments made easy.

**Fiat payments, cross-border settlement, and payroll in one place.**

Veil is a payments and payroll app for the people who get paid in chat: WhatsApp vendors, global freelancers, and small teams. Customers pay by bank transfer or stablecoin, cross-border clients settle in stablecoins, and vendors receive naira in their linked bank account. Privacy is optional.

**Live app:** [www.yourveil.xyz](https://www.yourveil.xyz)

**Demo video (57s, MP4):** [Open the demo release](https://github.com/Devonlegend/veil-app/releases/tag/demo-video)

> **Status:** Working prototype. Bank-transfer and stablecoin checkout, WhatsApp payment links, and payroll are implemented. Escrow was a devnet-only experiment and is permanently deprecated; it is not part of the application or build. Fiat payouts require FossaPay credentials. Optional private receiving and payroll vaults use Umbra.

> **Escrow deprecation — do not re-enable:** all escrow routes, clients, models,
> configuration, and workspace registration have been removed. The retained
> program source and documentation are historical audit artifacts only. Do not
> restore them or point production/testnet code at the old program ID.

---

## Demo

- **Live app:** https://www.yourveil.xyz
- **Demo video (MP4, 57s):** https://github.com/Devonlegend/veil-app/releases/tag/demo-video
- **What the video shows:** WhatsApp checkout, creating a payment request and QR code, the transaction list, and payroll. Escrow shown in older material is retired.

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

### Escrow (retired)

Escrow was a devnet-only prototype and is permanently deprecated. It is not
available in the API, frontend, or build. See [ESCROW_DEPRECATED.md](ESCROW_DEPRECATED.md)
for the guardrails around the retained historical artifacts.

**Settlement infrastructure:** USDT on Solana · optional privacy with Umbra · [yourveil.xyz](https://www.yourveil.xyz)

Sources: Moody's (Nigeria informal economy); [World Bank Remittance Prices Worldwide](https://remittanceprices.worldbank.org/).

---

> **Product experience:** fiat-first. Customers pay by bank transfer or stablecoin; vendors receive naira. The Solana components below are settlement and privacy infrastructure.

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
- No active Anchor program; the historical escrow crate is permanently excluded
- SPL Token and Associated Token Accounts
- Umbra privacy protocol

### Authentication

Veil uses wallet-based authentication. Users connect their Solana wallet and sign a challenge message. The backend verifies the signature and issues a JSON Web Token (JWT) for subsequent requests. This avoids requiring a conventional password-based account.

---

## Solana Integrations

Veil uses Solana libraries and SDKs across the stack:

| Area | Implementation |
|---|---|
| Client transactions | `frontend/src/lib/umbra.ts` — Umbra notes, ZK proofs and encrypted payroll vault |
| Wallet authentication | `backend/app/routers/auth.py` — ed25519 challenge signature verification and JWT issuance |
| Payments | USDC/SOL SPL transfers, associated token accounts, on-chain confirmation checks |
| Privacy | Umbra shielded USDC checkout and encrypted payroll deposits/withdrawals |

---

## Deployed Program

## Retired testnet program

The former escrow program was testnet/devnet-only and is not maintained,
configured, or deployable from this repository. Its old address is intentionally
not repeated here; do not interact with or restore it.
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
              Solana settlement and privacy integrations
                    |
              Umbra privacy protocol
```

### Repository Structure

```text
veil/
├── frontend/
│   ├── src/
│   │   ├── lib/umbra.ts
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
│   │   └── services/
│   ├── core/
│   ├── main.py
│   ├── pyproject.toml
│   └── ...
│
├── contract/
│   ├── veil_escrow/    # archived; permanently deprecated
│   ├── Anchor.toml
│   ├── Cargo.toml
│   └── rust-toolchain.toml
│
├── docs/
│   ├── solana-payroll-escrow.md
│   └── escrow-implementation.md
│
└── README.md
```

The frontend handles the user interface, wallet interactions, transaction signing and communication with the backend. The backend handles authentication, data persistence, API operations and server-side business logic. Blockchain transactions are signed by users through their connected wallets.

---

## Getting Started

### Prerequisites

- Node.js 20+
- pnpm
- Python 3.14+
- uv
- PostgreSQL
- Rust/Solana tooling is not required for the active application paths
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

### 3. Set Up the Frontend

Open another terminal:

```bash
cd frontend
pnpm install
```

Create the frontend environment file:

```bash
cp .env.example .env.local
```

Set `API_URL=http://localhost:8000` and `SOLANA_NETWORK=devnet`, then start the development server:

```bash
pnpm dev
```

Vite prints the local development URL in the terminal.

---

## API

The backend exposes versioned routes under `/v1`.

| Route | Purpose |
|---|---|
| `/v1/auth/challenge` | Generate a wallet authentication challenge |
| `/v1/auth/login` | Verify a wallet signature and issue a JWT |
| `/v1/payments/intents` | Payment intents, checkout links and confirmation |
| `/v1/payroll/groups` | Payroll groups, vault funding and release |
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
| Escrow | Permanently deprecated; removed from runtime and build |
| FossaPay naira settlement | Implemented; requires production credentials |
| Private settlement (Umbra) | Implemented; cluster-dependent |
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
