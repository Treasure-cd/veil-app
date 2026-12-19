# Veil Modular Solana Contracts Plugin

This directory isolates Veil's two optional on-chain Anchor programs behind explicit feature flags so either (or both) can be plugged in or unplugged without affecting Veil's core flows.

## Modules

1. **Atomic Checkout & Fee-Split Router (`veil_checkout`)**
   - Enabled when `VITE_VEIL_CHECKOUT_PROGRAM_ID` is set.
   - Replaces raw SOL/SPL transfers in `Checkout.tsx` with `pay_intent_sol` / `pay_intent_spl`.
   - Creates a unique `PaymentReceipt` PDA per `intent_id` (prevents double-paying an intent on-chain), atomically splits an optional platform fee (`VITE_VEIL_FEE_WALLET` + `VITE_VEIL_FEE_BPS`), and stays 100% compatible with Veil's existing backend `verify_transfer` check.
   - Renders `OnChainReceiptBadge` with a direct Solana Explorer link to the receipt PDA.

2. **Multi-Admin Departmental Treasury & Refund Multisig (`veil_treasury`)**
   - Enabled when `VITE_VEIL_TREASURY_PROGRAM_ID` is set (also powers the optional `On-Chain Multisig` tab in `admin/`).
   - Adds the `/treasury` route and sidebar item.
   - Lets campus associations / Veil Sites and Veil Ops Admins create an M-of-N multi-admin vault PDA, receive SOL or USDC directly (including via Veil Checkout), and propose, co-sign, execute, or cancel both **Withdrawals** and payment-referenced **Refunds** on-chain.

## Testnet / Devnet Highlighting

Whenever `VITE_SOLANA_NETWORK=devnet` is active, pages running these contracts display prominent **Testnet · Solana Devnet** banners (`TestnetBanner.tsx`, `DevnetNotice.tsx`, and `AdminTestnetBanner.tsx`) linking to the active Devnet program ID on Solana Explorer.

## Headed E2E Test + Video Recording

```bash
node e2e/solana-contracts-e2e.mjs
```

Runs both compiled `.so` programs on a local `solana-test-validator`, drives both the Veil frontend and Admin Portal in **headed Chromium**, records video, and writes `videos/e2e/solana-contracts-e2e.mp4`.

## Unplugging

- **Disable via config (zero code edits):** unset `VITE_VEIL_CHECKOUT_PROGRAM_ID` and/or `VITE_VEIL_TREASURY_PROGRAM_ID` in `frontend/.env`. Veil immediately reverts to raw SPL/SOL transfers and hides `/treasury`.
- **Remove completely:** delete `frontend/src/modules/solana-contracts/`, `contract/programs/veil_checkout/`, and `contract/programs/veil_treasury/`, and remove the tiny guarded hook calls in `Checkout.tsx`, `App.tsx`, and `nav.ts`.
