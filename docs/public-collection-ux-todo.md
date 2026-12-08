# Public collection site UX audit & tiered TODO

Last reviewed: 2026-12-08

The public site is a collection directory first: a visitor should understand the organization, choose an open collection, complete the smallest required form, pay, and know what happens next. The owner journey is to create, preview, publish, share, and reconcile those collections.

## Tier 0 — trust, correctness, and task completion

- [x] Make published collections visible on the public site as cards with amount, description, and a direct link.
- [x] Make the four starter designs collection-first rather than blog/editorial-first.
- [x] Keep empty public sites useful with an explicit “new collections will appear here” state.
- [x] Add public-site branding context to the collection checkout page (logo, site link, and collection breadcrumb).
- [x] Prevent unpublished non-historical collections from being exposed through the public collection endpoints while preserving tested opt-in historical backfill and direct published collection access.
- [x] Allow safe in-page fragment links (`#collections-heading`) in site validation and `ButtonBlock` so starter template CTAs save, publish, and jump to the collections directory instead of failing validation or rendering dead buttons.
- [x] Make unavailable, error, and wallet-not-ready states explain the next action without exposing draft collections or linking to unpublished sites.
- [x] Verify the complete path: public site → collection → custom form/no form → checkout → receipt.

## Tier 1 — reduce friction for visitors and site owners

- [x] Add a compact collection status/share row for owners, including copy-link feedback.
- [x] Add a “back to site” link, breadcrumb context, and consistent Veil footer to every public site and collection state, including errors and not-found views.
- [x] Improve mobile form scanning: clear required-field semantics, input autocomplete/inputMode, distinct no-form quick checkout callout, and a sticky/visible payment summary for custom forms.
- [x] Make the post-payment return/receipt path explicit on checkout (collection branding, receipt number/download or `/my-collections` handoff, retry link on expiry) and recoverable on the collection page if a payment is interrupted.
- [x] Give owners a live preview of the public collection directory (and a quick Collections link) inside the site editor while editing/publishing.
- [x] Surface current logo status and Cloudinary configuration guidance where direct logo upload is unavailable in local/debug mode.

## Tier 2 — operational clarity

- [x] Show collection visibility and readiness as separate states (draft vs. published, online checkout ready vs. wallet setup needed, form vs. no-form, historical teller enabled) with clear hints when publishing is blocked.
- [x] Add collection-level share actions for WhatsApp (`wa.me` share + WhatsApp `pay` command copy) and inline copy-link feedback.
- [x] Make no-form collections visibly distinct from custom-form collections before checkout on the public directory and collection page.
- [x] Add a public collection count and last-published context without turning the site into a dashboard, and harmonize the collections directory layout with the site's spacing/theme.

## Tier 3 — polish, resilience, and verification

- [x] Add focused loading skeletons and retry actions for public site and collection API failures.
- [x] Validate all public links, keyboard focus states, contrast, and screen-reader names.
- [x] Add backend, frontend, and automated browser coverage (desktop & mobile) for directory, form validation, no-form checkout, checkout handoff/receipt, historical teller, and owner flows.

## Current implementation notes

- Public site directory: `GET /v1/public/sites/{slug}` (`backend/app/routers/sites.py`) returns published collections enriched with `has_form`, `form_field_count`, `fee_bearer`, `historical_teller_enabled`, `online_checkout_ready`, and `published_at`; rendered in `frontend/src/pages/PublicSite.tsx`.
- Collection detail, form, recovery, and historical teller upload: `GET/POST /v1/public/sites/{site_slug}/collections/{collection_slug}...` (`backend/app/routers/site_collections.py`) and `frontend/src/pages/PublicCollection.tsx`.
- Checkout return & privacy-safe receipt context: `GET /v1/payments/intents/{intent_id}` (`backend/app/routers/payments.py`) and `frontend/src/pages/Checkout.tsx`.
- Owner site & collection management: `frontend/src/pages/Sites.tsx`, `frontend/src/pages/SiteEditor.tsx` (with public directory preview drawer), and `frontend/src/pages/SiteCollections.tsx`.
- Starter template content & safe link handling: `backend/app/services/site_templates.py`, `backend/app/services/sites.py`, `frontend/src/components/sites/builder/config.tsx`, and `frontend/src/lib/publicCollectionUx.ts`.
