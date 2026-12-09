# Production Provisioning: Department of Computer Science, University of Uyo (`uniuyo-csc`)

This runbook documents how to provision and assign the **Department of Computer Science, University of Uyo** Veil Site in production safely, without creating a special-case public template or injecting mock payment credentials.

## Why CLI Provisioning (Not a Hardcoded Public Template)

- Veil's public template picker stays reusable for every organization via the **University & Department (`faculty`)** starter template.
- Provisioning the UNIUYO Computer Science site through `python -m app.cli provision-uniuyo-csc` assigns ownership directly to a real production Veil `User`, attaches the UNIUYO emerald/gold design system and heraldic crest (`/brands/uniuyo-csc-crest.svg`), and leaves payment-wallet onboarding and collection publication under the owner's explicit control.

## Prerequisites

1. **Owner account exists in production:** Have the target site owner sign into Veil in production once (via Solana wallet or linked WhatsApp/email) so their `users` row exists.
2. **Backend environment & migrations up to date:** Run `alembic upgrade head` in the production backend environment before provisioning.
3. **Optional Cloudinary env vars for direct logo uploads:** Set `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, and `CLOUDINARY_API_SECRET` on the backend if the owner/admins will upload a replacement logo directly from the UI (pasting any HTTPS `Logo / Crest URL` in Veil Site Studio also works without Cloudinary).

## Provisioning Command (Production)

Run inside the production `backend/` container or environment:

```bash
cd backend
python -m app.cli provision-uniuyo-csc \
  --owner-email "OWNER_EMAIL@example.com" \
  --slug uniuyo-csc \
  --publish
```

### Supported CLI Options

| Flag | Default | Description |
| --- | --- | --- |
| `--owner-email` | `None` | Existing Veil user email to own the site (case-insensitive). |
| `--owner-wallet` | `None` | Existing Veil Solana wallet address to own the site. |
| `--owner-id` | `None` | Existing Veil user UUID to own the site. |
| `--create-owner-if-missing` | `False` | Only with `--owner-wallet`: creates the `User` row if they have not signed in yet. |
| `--slug` | `uniuyo-csc` | Public URL path (`yourveil.xyz/<slug>`). |
| `--name` | `Department of Computer Science, University of Uyo` | Display name of the site. |
| `--logo-url` | `/brands/uniuyo-csc-crest.svg` | Initial crest/logo URL (root-relative `/brands/...` or `https://...`). |
| `--publish` | `False` | Publishes the site page immediately; omit to leave the site as a draft. |
| `--no-collections` | `False` | Skip creating the 3 starter draft collections. |
| `--admins` | `None` | Comma-separated existing user emails or Solana wallets to invite as `site_admin` (e.g., Financial Secretary, Chapter President). |
| `--overwrite-content` | `False` | Overwrite existing draft/published page JSON if the site already exists. Leave off in production to preserve owner edits. |

### Example with Wallet Owner, Custom Logo URL, and Delegated Executives

```bash
cd backend
python -m app.cli provision-uniuyo-csc \
  --owner-wallet "<OWNER_SOLANA_PUBKEY>" \
  --slug uniuyo-csc \
  --logo-url "https://res.cloudinary.com/<cloud>/image/upload/uniuyo-csc-logo.png" \
  --admins "finsec@example.com,president@example.com" \
  --publish
```

## Safety Guarantees

- **No fake FossaPay wallet:** Production CLI provisioning never creates mock `fossapay_wallet_id` or `fossapay_split_code` values (`fossapay_setup_status` remains `not_configured`).
- **Draft starter collections:** The 3 starter collections (`2025/2026 Departmental Dues`, `CSC Dinner & Awards Night Pass`, `Tech Week & Hackathon Merch Pass`) are created as `draft` so amounts, fields, and fee-bearer settings can be reviewed before going live.
- **Idempotent & ownership-safe:** Re-running the command refuses to hijack a slug owned by a different user and preserves existing page edits unless `--overwrite-content` is explicitly passed.

## Post-Provisioning Owner Checklist

1. Sign in as the assigned owner and open **Sites → Department of Computer Science, University of Uyo**.
2. **Customize content or logo (optional):**
   - Open **Edit page** (Veil Site Studio) → **Design** tab to upload a new crest via Cloudinary (**Replace logo**) or paste an HTTPS **Logo / Crest URL**, then click **Republish**.
   - Updating the logo syncs automatically across the public site, collection pages, checkout header, and Sites list.
3. **Provision the real FossaPay wallet:**
   - Open **Collections → Site FossaPay wallet** (`#site-wallet-setup`) and complete the FossaPay customer profile + consent form.
4. **Review and publish collections:**
   - Verify NGN amounts, form fields, fee bearer (`Payer pays` vs `Organisation pays`), and historical teller settings, then click **Publish** on each collection.
5. **Invite additional executives (optional):**
   - Open **Collections → Site Admins** tab to add or remove scoped site administrators.
