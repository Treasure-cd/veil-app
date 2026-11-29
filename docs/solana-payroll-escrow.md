# Optional Solana Escrow Feature Design

> **Implementation:** see [escrow-implementation.md](./escrow-implementation.md) for the program, API, UI, configuration, and test coverage added in this branch.

## Purpose

Veil currently supports direct payment links, fiat settlement, private payments, and payroll workflows. Those existing flows should continue to work exactly as they do today.

This document proposes a separate, optional Escrow feature. A user may choose Escrow when creating a payment or agreement that needs funds held until a condition is met. Choosing Escrow should be an explicit product decision; it should not silently change ordinary payment links or payroll.

The program would hold funds, preserve the agreed terms on-chain, and enforce release, cancellation, and refund rules. The backend and frontend would remain responsible for user experience, indexing, notifications, and transaction coordination.

## Product boundary

Escrow is a new payment rail alongside the existing rails:

| Feature | Custody model | Default behavior |
| --- | --- | --- |
| Direct crypto payment | Customer pays the merchant wallet or configured settlement address | Existing behavior; unchanged |
| Fiat settlement | Crypto or bank payment is routed through the configured provider | Existing behavior; unchanged |
| Private payment | Uses the existing privacy protocol where supported | Existing behavior; unchanged |
| Payroll | Existing payroll and Umbra workflow | Existing behavior; unchanged |
| Escrow | Funds are held by a Solana program until release, cancellation, or refund | New, explicit opt-in |

An escrow-enabled request should be identifiable in the UI and in the payment link. Users who do not select Escrow should never pay additional program fees or interact with escrow accounts.

## Standalone product experience

Escrow should be presented as its own first-class Veil feature, not as a setting hidden inside Payments, Transactions, or Payroll.

### Home page entry point

The home page should include a dedicated Escrow feature card or icon alongside the existing product entry points. It should explain the core value in one sentence, such as:

> Hold funds securely until work, delivery, approval, or another agreed condition is complete.

The entry point should lead directly to the Escrow workspace and should not redirect users into the ordinary payment-link creation flow.

### Sidebar navigation

The authenticated application should include a dedicated **Escrow** item in the sidebar, alongside items such as Dashboard, Payments, Transactions, Payroll, and Settings. On mobile, it should also appear in the bottom navigation or an equivalent product menu.

### Self-contained workspace

The Escrow area should contain its own complete workflow:

- Create an escrow agreement
- Select the asset and amount
- Define the beneficiary or beneficiaries
- Set release, approval, cancellation, and refund terms
- Review and sign the on-chain initialization and funding transactions
- Track funded, locked, releasable, released, cancelled, and refunded states
- Release or refund funds when the agreement allows it
- View escrow-specific activity and on-chain evidence

Users should not need to visit Payments or Payroll to manage an escrow. Payroll may offer an optional “Use Escrow” path in the future, but the Escrow feature must remain independently usable for delivery payments, freelance work, marketplace transactions, deposits, milestones, and other agreements.

### Visibility in existing activity

Escrow payments must still appear in the existing Transactions and dashboard activity views. They should have a distinct `Escrow` type, icon, and status badge so users can identify them without confusing them with ordinary payment links.

The transaction record should link back to the self-contained Escrow detail page, where users can see:

- Escrow agreement title and participants
- Amount, token, and network
- Current escrow state
- Release condition and deadlines
- Deposit, release, cancellation, and refund signatures
- Beneficiary payout status

This provides one unified financial history while preserving Escrow as a separate product surface.

## Why an escrow contract is useful

The current flow has several trust assumptions:

- The employer wallet must execute the intended payout transactions.
- The backend must correctly associate signatures with the intended payroll group.
- The client must construct transfers for the correct recipients and amounts.
- A release can be recorded after transactions are confirmed, but confirmation alone does not prove that every payout matched the approved payroll.

An escrow program would make the important agreement rules executable by Solana rather than relying on application code. Once an escrow is funded, the program—not the browser or backend—would control when funds can leave the vault and where they can go.

This provides:

- Exact recipient and amount enforcement
- Prevention of double release
- On-chain custody until release or refund
- A durable audit trail independent of the Veil database
- Safer retries and recovery after browser, backend, or wallet failures
- A foundation for scheduled and multi-approval payroll

## Proposed responsibilities

### The Solana program would

- Create and own an escrow vault
- Accept one supported stablecoin mint per escrow
- Store the depositor, beneficiary, token mint, amount, release policy, and agreement commitments
- Reject deposits that do not match the approved escrow terms
- Reject releases before the release conditions are met
- Transfer only the committed amounts to the committed recipient accounts
- Mark each escrow as funded, released, cancelled, or refunded
- Prevent an escrow from being released more than once
- Allow a refund only under the configured cancellation or expiry rules

### The backend would

- Authenticate employers and employees
- Create escrow agreements and collect terms or recipient details
- Calculate and display NGN estimates
- Submit transactions for signing
- Index escrow accounts and program events
- Trigger or coordinate release transactions when eligible
- Send WhatsApp, email, or dashboard notifications
- Reconcile database state with on-chain state
- Integrate external fiat providers where applicable

### The frontend would

- Create and review escrow agreements
- Show the exact on-chain transaction summary before signing
- Request wallet signatures
- Display escrow funding, lock, release, and refund status
- Show recipient-level payout results
- Never be trusted as the source of payout authorization

## What the escrow lifecycle would look like

```text
Draft agreement
  ↓ approve terms, beneficiary, and amount
Initialized escrow
  ↓ fund exact total
Funded
  ↓ lock terms
Locked escrow
  ↓ release time / approval conditions met
Released to beneficiary
```

Alternative terminal paths:

```text
Initialized or Funded → Cancelled → Refunded to depositor
Locked → Failed release attempt → Locked
Released → terminal
```

The program should never infer a release from an off-chain database status. The release instruction must validate the escrow’s own state and policy.

## Suggested on-chain accounts

### Escrow account

One PDA per escrow agreement, derived from a stable seed such as:

```text
["escrow", depositor, escrow_id]
```

It would contain:

- Version
- Depositor authority
- Beneficiary or beneficiary policy
- Token mint
- Vault token account
- Escrow identifier or commitment
- Total committed amount
- Amount released so far
- Recipient count, if this escrow is used for multiple beneficiaries
- Recipient-list hash or Merkle-root hash, if required
- Release timestamp or release condition
- Cancellation/refund deadline
- Approval policy
- Current state
- Bump/ PDA metadata

### Vault token account

An associated token account or PDA-owned token account holding the payroll’s USDC or USDT. The escrow PDA, rather than the employer wallet, should be the authority capable of moving funds after deposit.

### Beneficiary commitment

There are two possible designs:

1. Store every recipient and amount on-chain. This is simpler and easier to audit, but exposes the payroll list and increases account size and rent.
2. Store a Merkle root on-chain. The release transaction supplies recipient proofs and amounts. This reduces storage and supports larger payrolls, but requires proof generation and careful validation.

For a single-beneficiary escrow, store the beneficiary directly. For multi-beneficiary escrow, a bounded list is preferable for the first version. A Merkle-root design can follow when payroll sizes require it.

## Suggested instructions

### `initialize_escrow`

Creates the escrow account and records the depositor’s approved agreement terms. A payroll can use this instruction as one optional escrow mode, but payroll is not required.

Validations:

- Employer signs the transaction
- Token mint is an allowed stablecoin
- Payroll identifier is unused for that employer
- Recipient count is within the configured limit
- Every recipient is a valid Solana address
- Every amount is positive
- Total amount equals the sum of recipient amounts
- Release and refund timestamps are valid

### `fund_escrow`

Moves the exact agreed token amount into the escrow vault.

Validations:

- Escrow is in `Initialized`
- Deposited mint matches the escrow mint
- Deposited amount equals the approved total
- Employer or an explicitly authorized funder signs

The escrow should not become releasable merely because some funds arrived. Partial funding should either be rejected or remain clearly incomplete and refundable.

### `lock_escrow`

Closes term changes and moves the escrow from `Funded` to `Locked`.

This is the point after which the recipient list and amounts become immutable. If all recipient details are already known at initialization, this instruction may be combined with initialization.

### `release_escrow`

Pays the committed beneficiary or beneficiaries from the escrow vault.

Validations:

- Escrow is `Locked`
- Release timestamp has passed, or the configured approval threshold is satisfied
- Supplied recipient accounts match the stored list or pass Merkle proofs
- Supplied amounts match the committed amounts
- The total payout equals the escrow total
- The escrow has not already been released

The instruction should atomically complete the payout or fail without partially advancing the escrow state. If transaction size limits prevent all recipients from fitting in one transaction, use a controlled multi-step release with a `released_amount` counter and per-recipient claim markers.

### `claim_beneficiary_payment` (optional)

Instead of paying every recipient in one employer-signed transaction, each recipient can claim their committed amount using a proof.

This is useful for multi-beneficiary escrows and reduces the depositor’s transaction size. It requires:

- A recipient proof or stored recipient account
- A per-recipient claimed flag or bitmap
- Protection against duplicate claims

### `cancel_escrow`

Cancels an unfunded or refundable escrow according to its agreement terms.

Possible rules:

- Depositor can cancel before funding
- Depositor can cancel a funded escrow before locking
- After locking, cancellation requires a configured approval or can be disabled

### `refund_escrow`

Returns remaining escrow funds to the employer after cancellation or an expired refund window.

Validations:

- Escrow is cancellable or expired
- No unrecoverable payout has occurred
- Refund has not already been completed

### `update_authority` (optional)

Changes the employer authority through a two-step transfer. This should not allow changing the token, total, recipients, or release policy after funding.

## Release models

### Time-based release

The simplest model is a release timestamp. Anyone may submit the release transaction after the timestamp, but the funds can only go to the committed recipients.

This avoids requiring Veil’s backend to be online at payday. A lightweight keeper can submit the transaction, and the program enforces the timestamp.

### Depositor approval

The depositor signs the release transaction after reviewing the final agreement. This provides stronger operational control while keeping the depositor involved at release time.

### Multi-approval release

The escrow can require two or more authorities to approve release. This is useful for marketplace disputes, business approvals, and optional payroll controls.

### Hybrid model

The recommended initial model is:

- Depositor initializes and funds the escrow
- Depositor locks the escrow
- Release is allowed after `release_at`
- Employer or a keeper submits the release transaction
- Optional emergency cancellation is allowed before the release window

## How it integrates with the existing Veil flow

### Existing flows remain unchanged

Direct payment links, fiat settlement, private payments, and the current payroll/Umbra flow continue to use their existing paths. No existing payment link is converted into an escrow merely because the contract exists.

### Optional escrow flow

1. User selects **Escrow** when creating a supported payment or agreement.
2. Backend creates an escrow draft and records the agreement terms off-chain for the UI.
3. Frontend asks the program to initialize the escrow.
4. Depositor signs the exact funding transaction.
5. Depositor funds the escrow vault.
6. Backend indexes the confirmed escrow state.
7. Depositor locks the escrow terms.
8. At release time or after the agreed condition, the beneficiary, depositor, or keeper submits `release_escrow`.
9. Backend observes the resulting program event and marks the escrow released.
10. Frontend displays the escrow status and on-chain evidence.

Payroll can be one escrow use case, but it should be represented as a separate optional mode rather than replacing the existing payroll implementation.

Umbra can remain an optional privacy layer. The escrow program should not assume that it can inspect or control Umbra’s private state unless the integration is explicitly designed around Umbra’s supported interfaces.

## What the contract should not do

The program should not:

- Store phone numbers, bank account numbers, or WhatsApp messages
- Calculate volatile NGN exchange rates
- Call Paj Cash, FossaPay, WhatsApp, or external APIs
- Decide whether a Nigerian bank payout succeeded
- Store large human-readable payroll metadata
- Depend on a backend callback to enforce basic fund safety

Those concerns belong off-chain. The program should receive fixed token amounts and fixed policy values, not prices fetched from an oracle during release.

## Stablecoin and token handling

The first version should support exactly one mint per escrow and validate the mint against an allowlist managed by the program authority.

Recommended initial assets:

- USDC
- USDT

The program should explicitly validate:

- Mint address
- Token program owner
- Decimal assumptions
- Vault token account ownership
- Destination token account mint

USDC and USDT should not be mixed within one escrow. A use case that needs multiple assets should use separate escrows.

## Security requirements

The program design should include:

- PDA authority over the vault
- Checked arithmetic and overflow protection
- Exact total and recipient-sum validation
- Replay protection for release and claim instructions
- Immutable recipient commitments after locking
- Explicit state-transition checks
- Token mint and token-account validation
- Authority checks on employer and approvers
- Refund rules that cannot drain already-paid funds
- Bounded account sizes and recipient counts
- Emergency pause only if its authority and user recovery path are clearly defined
- Events for initialization, funding, locking, release, recipient claim, cancellation, and refund

The release instruction deserves special attention. It must validate payout destinations and amounts itself; a backend endpoint that merely checks whether a transaction is confirmed is not sufficient.

## Operational model

Smart contracts do not wake up at `release_at`. Veil still needs a transaction submitter:

- Employer wallet
- Veil keeper service
- Permissionless caller
- Scheduled infrastructure such as an automation service

The recommended approach is a permissionless release instruction with a Veil keeper. Anyone can call release after the timestamp, but nobody can redirect the funds. This gives Veil reliable automation without making the keeper a custodian.

The keeper should:

- Discover locked escrows whose release time has arrived
- Simulate the release transaction
- Submit it with a bounded priority fee
- Retry safely using the escrow state
- Record the resulting signature and program events

## Failure and recovery scenarios

### Depositor closes the browser during funding

The escrow remains `Initialized`. The frontend can reload the PDA state and resume or cancel according to policy.

### Backend is temporarily unavailable after funding

The on-chain escrow remains authoritative. Once the backend recovers, it can re-index the escrow and restore the payroll status.

### Keeper fails at the release condition

Another keeper or the employer can submit the permissionless release transaction.

### A beneficiary wallet is invalid or unavailable

Initialization should reject invalid addresses. For later wallet changes, use a controlled update flow before locking; never silently redirect a committed payout.

### Release transaction exceeds size limits

Use recipient claims or bounded release batches with a progress counter. Each batch must be replay-safe and must not allow the total to exceed the commitment.

## Suggested rollout

### Phase 1: Product and contract-independent hardening

- Define which payment and agreement types may opt into Escrow
- Add clear escrow terms and cancellation/refund UX
- Add strict payout-intent validation in the backend
- Verify every payout signature’s mint, destination, and amount
- Add reconciliation against on-chain token balances

### Phase 2: Devnet optional escrow prototype

- Implement a minimal USDC-only escrow feature
- Support initialize, fund, lock, release, and refund
- Use a small recipient limit
- Add program tests for invalid state transitions and duplicate releases
- Use a supported local or Devnet deployment rather than assuming Umbra is available on Devnet

### Phase 3: Production hardening

- Security review and program audit
- Add USDT after USDC behavior is proven
- Add keeper monitoring and retry handling
- Add emergency recovery procedures
- Deploy with immutable program ID and documented upgrade authority

### Phase 4: Optional feature expansion

- Merkle-root recipient commitments
- Recipient self-claims
- Multi-approval policies
- Payroll templates and recurring escrows, without changing the default payroll flow
- Optional privacy integration where protocol support is available

## Success criteria

An escrow implementation is ready for production consideration when:

- The contract enforces the exact token mint, total, recipients, and amounts
- No release can occur twice
- Refund behavior is deterministic and tested
- Backend downtime does not compromise custody or release correctness
- Every state transition emits an indexable event
- The keeper can safely retry failed submissions
- The frontend can reconstruct state from the chain
- Devnet and Mainnet configuration are explicit and cannot be mixed
- Security review covers authority, token accounts, arithmetic, replay, and upgrade paths

## Recommendation

Veil should add Escrow as an opt-in product feature for payment requests and agreements that need custody, milestones, approval, or refund guarantees. Existing direct payment links, fiat settlement, private payments, and payroll should remain unchanged for users who do not choose Escrow.

The first contract should be deliberately small: one stablecoin per escrow, a single beneficiary or bounded recipient list, depositor-controlled initialization, explicit release conditions, permissionless execution where safe, and deterministic cancellation/refund rules. Payroll can be an optional escrow template later, not the foundation that all existing flows must adopt.
