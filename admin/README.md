# Veil Admin Portal

Standalone, internal-only admin portal for Veil. It is a separate Vite + React app
(not part of the public `frontend/` SPA) served at **https://admin.yourveil.xyz**.

The old in-app `/admin` route was removed; platform-level operations live here instead.

## What it covers

- Flows & traces, signature recovery/reconciliation
- Paj cash trace, refunds (with dual-approval threshold)
- Merchants, sites (incl. site reassignment), payroll & master-wallet audit
- Webhooks, provider health, and team/admin management
- WhatsApp decision provenance on flow detail (`decisionRecord`): signature status,
  parser/model, parsed amount/memo, rate, signing key, and stored message hash/text

## Local development

```bash
cd admin
pnpm install
cp .env.example .env   # adjust if needed
pnpm dev               # http://localhost:5174
```

### Environment

`vite.config.ts` accepts either the plain or `VITE_`-prefixed names, so hosts that
don't allow `VITE_` keys (e.g. Vercel) can use the plain names:

| Variable | Purpose | Example |
| --- | --- | --- |
| `API_URL` / `VITE_API_URL` | Backend base URL (scheme required) | `http://localhost:8000` |
| `SOLANA_NETWORK` / `VITE_SOLANA_NETWORK` | Wallet adapter cluster | `devnet` / `mainnet-beta` |
| `SOLANA_RPC_URL` / `VITE_SOLANA_RPC_URL` | Optional custom RPC | `https://api.mainnet-beta.solana.com` |

If `API_URL` has no scheme, the build prepends `https://` automatically.

## Build

```bash
cd admin
pnpm install --frozen-lockfile
pnpm build        # tsc -b && vite build -> dist/
```

## Deployment (Vercel)

Create a **separate Vercel project** for this app (the main site is a different project):

| Setting | Value |
| --- | --- |
| Root Directory | `admin` |
| Framework Preset | Vite |
| Install Command | `pnpm install --frozen-lockfile` |
| Build Command | `pnpm build` |
| Output Directory | `dist` |
| Domain | `admin.yourveil.xyz` |

Production environment variables:

```
API_URL=https://veil-3998494c.fastapicloud.dev
SOLANA_NETWORK=mainnet-beta
# SOLANA_RPC_URL=https://api.mainnet-beta.solana.com
```

`admin/vercel.json` provides the SPA rewrite (`/(.*)` → `/index.html`), so deep
links work. The domain must point at this project — the main frontend project no
longer redirects `admin.yourveil.xyz` to `/admin`.

> `API_URL` is baked in at build time. If it is missing or wrong, the app falls
> back to `http://localhost:8000` and admin requests will fail. Redeploy after
> changing it.

## Backend requirements

- The API must expose `/v1/admin/*` and `/v1/admin/auth/*`.
- `ADMIN_ALLOWED_ORIGINS` must include the admin origin (defaults already include
  `https://admin.yourveil.xyz` and `http://localhost:5174`).
- Set a distinct `ADMIN_JWT_SECRET` (≥ 32 chars) in production.
- Seed admins with `python -m app.cli seed-wallets` (`ADMIN_SEED_WALLETS` or
  `--wallets`) or bootstrap the first super admin with
  `ADMIN_BOOTSTRAP_EMAIL` / `ADMIN_BOOTSTRAP_PASSWORD`.
- CORS is required because the portal and API are on different origins.

## Auth notes

Sessions are stored in `localStorage` and refreshed via a refresh-token request
body (not cookies), so there is no cross-site cookie configuration to manage.
Wallet sign-in uses the Solana wallet adapter configured by `SOLANA_NETWORK`.
