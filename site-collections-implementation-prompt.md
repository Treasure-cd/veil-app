# Implementation Brief: Site Collections, Historical Teller Review, Reporting, and WhatsApp Checkout

## Mission

Read [`site-collection-teller-verification.md`](./site-collection-teller-verification.md) and implement the agreed Site-collection feature set in Veil. Treat that document as the product-direction source of truth; this brief adds the concrete reporting, WhatsApp checkout, verification, validation, deployment, and delivery requirements below.

Implement this as reusable Site/collection functionality. Doccosa is a future pilot, not a special-case or seeded production Site. It is not yet live, so owners must be able to configure the feature before or after creating/publishing their Site and use it when the Site comes online. Do not require a Doccosa-specific flag, account, migration, or deployment.

Work autonomously: make conservative assumptions where the documents leave decisions open, record them in the appropriate feature documentation, and do not pause for user clarification. Do not claim a capability works if it is only documented or mocked.

## First: protect the existing worktree

Before editing:

1. Inspect the current branch, worktree status, recent history, migrations, tests, and existing Site/collection, WhatsApp, payment, admin, and reporting implementations. Read the repo's contributor instructions.
2. The starting worktree is known to contain substantial unrelated escrow/WhatsApp edits, deletions, and untracked files. Record and preserve that state. Do not reset, clean, revert, overwrite, or stage unrelated work.
3. Classify changes as pre-existing, feature-related, or newly introduced. Make precise changes and stage only changes needed for this feature.
4. If the feature cannot be cleanly separated from unrelated work for a safe commit/PR, finish and validate what can be done, then explain the exact blocker. Do not smuggle unrelated changes into a commit or push the current `main` branch.
5. Reuse the current collections and payment infrastructure where sound. Do not duplicate existing routes, tables, WhatsApp flows, or provider adapters.

## Product and behavior requirements

### 1. Reusable, opt-in collection capabilities

- Any Site owner or authorized Site Admin can configure collection features; do not special-case Doccosa.
- Keep current online checkout as the normal payment route. Current fiat payments must be confirmed only by the existing verified FossaPay status/webhook flow. Current crypto payments, where already supported, must keep their existing chain-confirmation rules.
- Add an explicit per-collection setting for **historical teller submissions**. It is off by default, can be enabled when an organization is ready, and is available without the Site already being public/live. Keep current online checkout usable regardless of this setting.
- A historical teller is evidence for a payment made before the organization used its Veil Site; it must not become an alternative proof path for a current checkout.
- Keep custom payer forms optional. A collection with no custom fields must still publish, accept payment, appear in reports, and export successfully.
- Enforce Site membership and role authorization on the server for every management action. Include platform-admin fee management only where the existing platform-admin authorization supports it.

### 2. Historical teller submission and review

- Implement the historical-only upload/review workflow in the concept note, including explicit statuses, reviewer identity/reason, resubmission or rejection, audit events, and idempotent transitions.
- Accept only image/PDF formats; enforce the 2 MB limit using actual uploaded bytes and content validation, not just the client-provided MIME type or filename.
- Upload privately/restricted through the backend to Cloudinary. Keep credentials server-side, do not return public upload URLs, and store provider identifiers and only the data needed for the workflow.
- OCR is asynchronous and advisory. Evaluate the sibling `../fin-eng-basics` notebooks as a prototype, especially `receipt_field_extraction.ipynb`; adapt only what is justified by tests and representative data. Do not treat retail-receipt heuristics as teller verification.
- Never let OCR approve a payment, mark a current payment paid, or issue a receipt. A human reviewer makes the decision. Keep extracted candidate fields/confidence separate from original evidence and audit corrections.
- Retain reviewed files for one day, then remove eligible assets via the weekly cleanup job. Never delete an item still pending review or needed for appeal/resubmission. Document that weekly sweeps can delay actual deletion until the next run.
- Do not send sensitive documents to third-party OCR services. Use a self-hosted/local OCR path unless explicit product approval changes this requirement.

### 3. Receipt templates

- Let authorized Site Admins configure and preview a Site/collection receipt template using an allowlist of documented placeholders. Default safely when no custom template is configured.
- Escape payer-provided values, reject scripts/event handlers/unsafe resources, constrain HTML/CSS to the supported template syntax, and render in isolation. Never execute arbitrary uploaded JavaScript.
- Generate a receipt only after verified online payment or an explicit human approval of a historical teller. Generation, retries, and revocation must be auditable and idempotent.
- For unresolved choices, use the minimum confirmed payer/payment data and a unique server-generated receipt number; do not add a QR lookup in this delivery. Document these conservative defaults.
- Preserve the existing receipt/payment behavior where the new feature is not enabled.

### 4. Useful reporting for Site owners and ordinary users

Design reporting so the common tasks are obvious, while keeping detailed information available on demand.

**Site owner/Site Admin reports**

- Provide a simple collection list/detail report with paid, pending, failed/cancelled, historical-review, and refunded states where supported; totals/counts must use authoritative payment states and must not count OCR extraction as payment.
- Include collection name/ID, date range, amount/currency, payment route, fee bearer/fees where available, submission/review state, and custom-form answers where applicable.
- Support practical filtering, pagination, clear empty/loading/error states, and a concise top-level summary. Restrict results to the authorized Site/collection on the server.
- Allow export as a real Excel workbook (`.xlsx`) for collections both with and without a custom form. Include stable payment/submission columns in both cases; add custom-answer columns only when applicable. Use readable headers, timestamps/timezone clarity, currency/amount formatting, and safe spreadsheet cell encoding (including formula-injection protection). Export only records the current user is authorized to see and honor the selected filters.
- Keep any existing CSV export working unless there is a concrete compatibility reason to replace it.

**Ordinary payer/user view**

- Provide a straightforward way, consistent with current authentication and payment patterns, for a payer to see only their own collection submissions, payment states, and available receipts. Do not expose another payer's answers, evidence, transaction details, or contact information.
- Make online payment and historical-submission statuses distinguishable in plain language. Provide a clear next action for unpaid, pending-review, rejected, or completed states.
- Do not require account creation solely to access an existing supported checkout flow. If the current product requires a verified identity for the self-service history view, preserve that security boundary and explain it in the UI.

### 5. WhatsApp collection checkout

- Extend the existing WhatsApp integration rather than adding a second bot/webhook/provider. A Site owner can share a collection ID or existing public collection link; the payer can start the flow in WhatsApp and identify the intended collection.
- Guide the payer through the collection's custom form, if present, with validation, confirmation/edit steps, clear cancellation, and recovery from expired or interrupted conversations. Collections without custom forms must take the short path.
- In the fiat flow, keep the user in WhatsApp as far as provider capabilities allow: create the same collection-bound payment intent and present the correct FossaPay account/details and next steps in chat. Continue to rely on the current signed/verified provider confirmation. Do not state that payment succeeded based on a user message or uploaded teller.
- Offer crypto only where the existing WhatsApp and payment infrastructure can safely support it. If wallet signing or another step requires leaving WhatsApp, label that clearly and provide the simplest supported handoff; do not imply an in-chat crypto payment is complete when it is not.
- Make the recommended/easiest supported route visually and verbally obvious; keep alternative routes secondary. Do not create a new provider integration or new public payment shortcut that bypasses collection validation.
- Bind conversation state to the WhatsApp sender, collection, and expiry; validate every transition server-side. Prevent replay, cross-user access, duplicate intent creation, and duplicate payment/receipt effects. Avoid exposing unnecessary payer/form data in notifications or logs.
- Use concise, accessible language and localized currency/amount conventions consistent with the existing app.

### 6. Fees, memberships, and administration

- Implement the role behavior and collection fee-bearer options described in the concept note, reusing current authorization and provider fee semantics.
- Site owners and authorized Site Admins can manage their Site/collections within their scope. A Site Admin must never gain access to another Site by sharing an owner account or identifier.
- Fee changes apply to newly created checkouts; do not silently change the terms of an already-created intent. Record actor and time for material configuration changes.
- Keep platform-admin overrides behind the existing platform-admin authorization; never treat a Site Admin as a platform admin.

### 7. Local deployment and configuration

- Add/adjust Docker Compose only as required for this feature: API, worker(s) for OCR/cleanup, and Postgres with a persistent named database volume. Do not persist teller files in a public/local volume; use private Cloudinary storage and short-lived local processing files that are cleaned up.
- Document the feature's local and production deployment flow, including migrations, worker startup, Cloudinary configuration, webhook/WhatsApp configuration if newly needed, cleanup scheduling, rollback/operational checks, and safe test mode.
- Document **only environment variables introduced for this feature** in the new-feature deployment section. Do not duplicate or rewrite the repository's full existing environment-variable inventory. Do not rename or change unrelated existing variables.
- Never write secret values into docs, examples, logs, commits, or test fixtures. Add placeholders only to the appropriate example file and ensure they are clearly non-secret.

## UX and accessibility bar

- Make the shortest valid path the default: publish a simple collection, pay, and see confirmation without being forced through optional teller, template, or report configuration.
- Keep advanced settings (fee behavior, historical teller, templates, filters, exports) discoverable but out of the payer's way.
- Use existing design system, navigation, localization, and responsive patterns. Provide accessible labels, keyboard-operable controls, confirmation for destructive actions, and explicit error/retry feedback.
- Avoid success-shaped fallbacks, hidden failures, silent provider errors, or confusing status labels.

## Required verification

1. Add focused backend and frontend tests for new behavior, including authorization boundaries, optional/no-form collections, filtered `.xlsx` exports, upload limits/type validation, OCR-not-approval, historical review transitions, receipt idempotency, WhatsApp form/fiat flow, duplicates/retries, and no leakage between Sites/users.
2. Run the smallest relevant test suites first, then all applicable backend/frontend tests, type-check/build, and linters. Report pre-existing failures separately; do not hide them or make unrelated fixes.
3. Start the app in a safe local/test environment and use Playwright MCP or Playwright CLI to inventory and verify **every reachable admin page and every meaningful control** in the feature, plus public collection, payer history, and WhatsApp-related browser handoff pages. Exercise primary success, validation, empty/error, permissions, filters/export, and destructive confirmation flows.
4. Create an explicit page/control verification checklist and mark each item with the observed result. Iterate on failures until fixed and rerun the affected checks. Use test credentials and mocked/test provider integrations only; never initiate a real payment or use production customer data.
5. If an external WhatsApp/Cloudinary/FossaPay capability cannot be exercised safely in the available environment, verify the adapter/contracts with tests, record the exact limitation, and do not claim an end-to-end live integration was proven.
6. Confirm generated exports open as valid `.xlsx` files and contain the expected data for both a form collection and a no-form collection.
7. Check `git diff --check`, review the final diff for unrelated files/secrets, and verify all new deployment/config documentation matches the implementation.

## Delivery and GitHub

- Work on a feature branch, not directly on `main`. Preserve existing user changes and never use destructive cleanup/reset commands.
- Commit only the feature's changes and necessary prerequisites. Include the repository-required Copilot co-author trailer in the commit message.
- Push the feature branch and create a pull request against the repository's discovered default branch. The PR should be suitable for partner review: concise summary, architecture/behavior, migration/deployment steps, new environment-variable names only, test/e2e evidence, screenshots where useful, and known limitations.
- Do not guess a partner's GitHub username. Add them as reviewer only if the identity is already known/configured; otherwise create the PR without an invented reviewer and state that it is ready for partner review.
- Never force-push, amend unrelated commits, expose credentials, or include unrelated escrow changes. If a safe branch/commit/PR cannot be produced because the dirty starting state makes separation unsafe, stop before that operation and document why in the handoff and `lifetime.md`.

## Coordination

Use [`lifetime.md`](./lifetime.md) as the shared progress/ownership record. Claim the primary role before implementation, update its heartbeat at least every 10 minutes and at phase transitions, and identify any long-running command. If a Codex standby agent is available, give it [`codex-standby-prompt.md`](./codex-standby-prompt.md); do not run two agents as simultaneous implementers.

## Completion report

Update `lifetime.md` to `COMPLETED` or `HANDOFF`, then report:

- implementation summary and files/features delivered;
- migration and deployment steps, including only new environment-variable names;
- exact tests/build/lint/e2e commands and outcomes;
- page/control coverage and any unverified external integration;
- commit hash, pushed branch, and PR link if safely created;
- remaining limitations or blockers, including preserved unrelated worktree changes.

