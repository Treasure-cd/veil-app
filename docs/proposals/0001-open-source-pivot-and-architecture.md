# RFC 0001: Professional Open-Source Pivot, Pluggable Rails & Core Accounting Safeguards

- **Status:** Proposed
- **Tracking Issue:** [#23](https://github.com/Treasure-cd/veil-app/issues/23)
- **Scope:** Strategy, governance, licensing, and architecture blueprint (**no application code changes in this PR**)

---

## 1. Motivation & Context

Veil is already public on GitHub, and its implemented capabilities have outgrown the original README framing ("WhatsApp vendor & crypto payroll prototype"). Today the repository implements a complete **organization & community payment-collection platform**:

- Visual Site Studio & branded public portals (`yourveil.xyz/<slug>`)
- Manual collection categories (e.g., `100L`, `200L`, `300L`) and category-first subscriber feeds
- Google Docs-style private collections (restricted invites via email/phone/wallet or secret shareable links)
- Custom payer forms & direct checkout, official sanitized HTML/PDF receipts, historical bank-teller OCR & human review, delegated `site_admin` RBAC, Excel financial reporting, and WhatsApp-first conversational checkout.

Professional open-source projects succeed when they own **one clear, high-pain category**, make self-hosting effortless, and give external contributors safe, bounded ways to contribute without risking core financial correctness.

---

## 2. Proposed Positioning

> **Veil — Open-source payment portals, forms, categories, official receipts, and WhatsApp checkout for schools, associations, and communities.**

### Why this angle wins
1. **Real-world institutional impact:** University departments, student associations, churches, co-ops, NGOs, and estates still collect dues via scattered bank transfers and WhatsApp screenshots. Veil replaces that with auditable, receipt-backed portals that work on any phone (web or WhatsApp) with zero payer account friction.
2. **Sustainable Open-Core business model:**
   - **Open Source (100% self-hostable):** Site Studio, categories, public & private collections, custom forms, official PDF receipts, historical teller review, delegated site admins, Excel exports, subscriptions, WhatsApp bot, and pluggable payment/notification/storage adapters.
   - **Veil Cloud (Managed Commercial Offering):** Turnkey hosting (`yourveil.xyz/<slug>`), managed WhatsApp Business API number, zero-KYC-hassle managed settlement onboarding for small organizations, multi-tenant Ops/Audit portal, custom domains, and optional white-labeling.
3. **Grant alignment (bonus upside):**
   - Qualifies for **Digital Public Goods / civic-tech / financial inclusion grants** (e.g., DPGA, Mozilla, UNICEF Venture Fund, Gitcoin) by shipping transparent, auditable public-interest payment & receipt tooling.
   - Keeps **Solana / USDC / Umbra** as an optional cross-border settlement rail so ecosystem grants (Solana Foundation / Superteam) remain accessible without creating onboarding friction for non-crypto institutions.

---

## 3. Protecting Core Accounting Integrity (Private Repo vs. Alternatives)

A legitimate concern with opening a payments codebase to community PRs is **bad or subtly broken PRs corrupting core accounting, fee calculation, settlement attribution, refunds, or idempotency**.

### Option A: Move Core Accounting into a Private Repository
| Pros | Cons |
|---|---|
| Hard physical boundary; external contributors cannot open PRs against ledger/settlement code. | Breaks true self-hosting (`docker compose up`) unless closed binaries or private registries are distributed. |
| Reduces review volume on sensitive financial logic. | **Disqualifies** Veil from strict OSI / Digital Public Goods (DPGA) grants and undercuts institutional trust—schools and NGOs choose open source specifically so accounting and receipts are auditable. |
| | Adds multi-repo release/versioning overhead for a small maintainer team. |

### Option B (Recommended): Defense-in-Depth Open Core + Strict Contributor Boundaries
Keep single-org core accounting **100% open and auditable**, and prevent bad PRs through four concrete layers:

1. **`CODEOWNERS` + GitHub Branch Protection (Implemented immediately in this PR):**
   - `.github/CODEOWNERS` locks all accounting, settlement, payment intent, webhook, refund, receipt, auth, RBAC, and Alembic migration paths to core maintainers (`@Treasure-cd`, `@Penivera`).
   - Enable GitHub Branch Protection on `main`: **Require pull request reviews from Code Owners**, **Dismiss stale reviews on new pushes**, and **Require status checks to pass before merging**. External PRs can *never* merge changes to accounting without explicit maintainer sign-off.
2. **Narrow Plugin / Adapter Boundary (Phase 2):**
   - Separate external integrations into thin, stateless adapters (`PaymentAdapter`, `NotificationAdapter`, `StorageAdapter`) under dedicated `adapters/` directories.
   - Community contributors add new rails (Paystack, Flutterwave, Stripe, M-Pesa, SMTP, S3) by implementing a typed adapter contract that only initiates checkouts and returns normalized, signature-verified payment events.
   - **Adapters never compute fees, mutate settlement balances, or issue receipts directly**—those invariants live exclusively inside the protected core accounting module.
3. **Automated Accounting Invariant & Migration Gate in CI (Phase 1):**
   - Every PR runs automated tests verifying fee-bearer math, idempotent webhook processing, double-receipting prevention, refund constraints, and single-head Alembic migrations.
4. **Private Repo *Strictly* for Multi-Tenant Commercial Cloud Ops (Optional, Only When Needed):**
   - If a private repository is ever warranted as Veil Cloud scales, isolate **only managed multi-tenant platform operations** there—such as master-wallet pooling, automated multi-org settlement sweeps, proprietary fraud/risk scoring, commercial billing, and multi-tenant WhatsApp Business routing.
   - Single-org accounting, fee calculation, reconciliation, and official receipts remain open, auditable, and self-hostable.

**Summary recommendation:** Do **not** hide core accounting in a private repo. Use **`CODEOWNERS` + Branch Protection + Adapter Isolation + CI Invariant Gates** now, and only introduce a private `veil-cloud` repo later if/when multi-tenant commercial treasury ops require it.

---

## 4. License Decision Matrix

Before announcing the pivot, maintainers should select one standard OSI license to add at repo root (`LICENSE`):

| License | Best For | Trade-Off |
|---|---|---|
| **AGPL-3.0** *(Recommended for Open-Core SaaS)* | Prevents third parties from taking Veil, rebranding it as a closed SaaS, and keeping improvements private. Used by Cal.com, Plausible, Formbricks. | Some large enterprises prefer a commercial license exception (which actually helps convert enterprise Veil Cloud / EE customers). |
| **Apache-2.0** | Maximum institutional, university, and grant adoption with explicit patent grant. | Allows third parties to run closed-source hosted clones without contributing changes back. |

---

## 5. High-Level Pluggable Architecture Blueprint (Design Only)

Target boundaries for Phase 2 (no code changes in this RFC):

```text
┌──────────────────────────────────────────────────────────┐
│                 Public Contributor Surface                │
│  adapters/payments/   (mock, fossapay, paystack, stripe) │
│  adapters/notify/     (console, whatsapp, resend, smtp)  │
│  adapters/storage/    (local_fs, cloudinary, s3)         │
│  frontend/templates/  (school, church, estate, event)    │
└──────────────────────────┬───────────────────────────────┘
                           │ Narrow typed contracts only
                           ▼
┌──────────────────────────────────────────────────────────┐
│         CODEOWNERS-Protected Core Accounting Layer        │
│  settlement_accounting · payment_intents · refunds       │
│  receipts · historical_tellers · webhooks · migrations   │
└──────────────────────────────────────────────────────────┘
```

- **Zero-key local sandbox (`mock` mode):** Default `PaymentAdapter=mock`, `NotificationAdapter=console`, `StorageAdapter=local_fs` so any developer can run `docker compose up` and test the full workflow in under 60 seconds without external API keys.
- **Opt-in crypto rails:** Feature flag `ENABLE_SOLANA_RAILS=false` by default for standard institutional self-hosting, enabling Solana/USDC/Umbra settlement when set to `true`.

---

## 6. Phased Execution Roadmap

### Phase 0 — Proposal & Immediate Safeguards *(This PR)*
- [x] Publish RFC 0001 (`docs/proposals/0001-open-source-pivot-and-architecture.md`)
- [x] Add `.github/CODEOWNERS` protecting core accounting, payments, webhooks, auth, and migrations
- [ ] Maintainer sign-off on Issue [#23](https://github.com/Treasure-cd/veil-app/issues/23) (license choice + branch protection setup on GitHub)

### Phase 1 — Professional OSS Foundation (No Breaking Refactors)
- [ ] Add `LICENSE`, `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, and GitHub Issue/PR templates
- [ ] Rewrite `README.md` around the Org & Community Collections positioning + architecture diagram
- [ ] Add `.github/workflows/ci.yml` (pytest, Alembic single-head check, frontend/admin builds)
- [ ] Clean root scratch/legacy artifacts (`kipping...`, `codex-standby-prompt.md`, unused root `.mp4`s)
- [ ] Add zero-key `mock` mode + `seed-demo` command for one-command Docker self-hosting

### Phase 2 — Pluggable Rails & Optional Crypto Flag
- [ ] Extract `PaymentAdapter` interface (`mock`, `fossapay`, `paystack`)
- [ ] Extract `StorageAdapter` (`local_fs`, `cloudinary`) and `NotificationAdapter` (`console`, `whatsapp`, `resend`)
- [ ] Gate Solana/USDC/Umbra behind `ENABLE_SOLANA_RAILS`

### Phase 3 — Community Growth & Real-World Impact
- [ ] Publish public roadmap & `"good first issue"` adapter tickets (Flutterwave, Stripe, M-Pesa, SMTP)
- [ ] Document live institutional deployment case study (e.g., UNIUYO CSC)
- [ ] Apply to Digital Public Goods / impact & ecosystem grants backed by live metrics

---

## 7. Open Decisions Needed Before Phase 1

1. **License:** Approve `AGPL-3.0` or `Apache-2.0`?
2. **Accounting Safeguard:** Confirm `CODEOWNERS` + GitHub Branch Protection + Adapter Isolation (keeping single-org accounting open), reserving any private repo strictly for future Veil Cloud multi-tenant ops?
3. **First Community Payment Adapter:** Confirm **Mock + Paystack** as the first adapters alongside FossaPay?
