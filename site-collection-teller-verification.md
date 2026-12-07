# Site Collection Teller Verification

**Status:** Concept / not implemented  
**Pilot:** Doccosa (Department of Computer Science Students) dues  
**Purpose:** Preserve the agreed product direction for Site collections, legacy teller intake, customizable receipts, site administrators, WhatsApp operations, uploads, and fee settings.

## Product direction

Veil Sites should support reusable collection, receipt, notification, and administration features that any site can enable or configure. Doccosa is the first intended example, not a special-case implementation.

## Normal payment flow

The normal path is the existing Veil checkout flow. The payer submits the collection form, receives the FossaPay checkout account/details, and pays. Veil's existing FossaPay integration confirms the payment; the collection is marked paid and a receipt is generated from the site's customizable receipt template. Do not ask a payer who is paying now to upload a teller as a substitute for checkout.

Each site's collections use its provisioned FossaPay wallet/split for settlement. A successful checkout webhook or equivalent verified FossaPay status is the source of truth for current online payments.

## Legacy teller intake (historical payments only)

Teller upload is a backfill path for people who paid before the organisation started using its Veil Site. It is not a second payment option for current dues.

1. An authorised payer or Site Admin links the historical payment to the correct collection and payer, then uploads the old teller/receipt as an image or PDF.
2. Store the original file privately. Validate its actual file type and size, scan it before processing, and never expose a public file URL.
3. Run OCR asynchronously to extract candidate text and fields such as amount, date, bank, and reference. Record confidence and extraction results for reviewers; do not treat OCR as proof of payment.
4. Detect reuse using a file hash, image-similarity check, and transaction reference. Route duplicates, mismatches, and low-confidence results to review.
5. These payments predate the Site wallet flow. The organisation's reviewers choose what historical evidence they accept; Veil does not set the organisation's offline verification policy or independently certify the teller.
6. A human reviewer decides whether the historical evidence is acceptable; OCR only assists with reading and duplicate detection. Record who approved or rejected it and why, then generate the receipt after approval. Rejections should have a reason and a clear correction path.

Suggested legacy-submission statuses:

`submitted` → `processing` → `pending_review` → `verified` → `receipt_issued`

Alternative outcomes include `rejected` and `resubmission_required`. Keep payment verification separate from OCR processing so a successful text extraction can never accidentally mark dues as paid. Current checkout payments should continue to use their existing FossaPay payment statuses rather than this legacy-upload workflow.

### OCR is a screening aid, not authentication

For historical teller uploads, OCR can extract details such as bank, amount, date, account, and reference for a human reviewer. It cannot establish that the slip is genuine, unaltered, or that funds reached the intended account. OCR must never approve a historical payment or trigger receipt issuance.

For current online checkout payments, rely on the verified FossaPay transaction status. For historical tellers, use OCR to reduce manual effort and route suspicious, unreadable, mismatched, or duplicate submissions to human review.

## Open-source OCR options

**Recommended MVP: Tesseract OCR, with optional OpenCV preprocessing.** Tesseract is an open-source OCR engine under Apache-2.0 and can run locally/self-hosted, which avoids sending student payment documents to an external OCR service. Preprocessing can help with rotation, contrast, and cropping, but must not be presented as fraud detection. PDFs may need to be rendered to images before OCR.

**Alternative to benchmark: PaddleOCR.** It offers text detection/recognition and document-oriented capabilities, with broad language support, but has a larger runtime/model footprint. Verify the license for the exact pretrained model weights and deployment package chosen, not only the repository license.

Before selecting the production path, benchmark both on representative, consented Doccosa teller samples: supported banks, phone photos, low light, folds/stamps, skew, and common Nigerian formats. Measure field extraction accuracy and manual-review rate—not just character recognition. Keep OCR behind a replaceable service boundary so the library can change without changing payment verification rules.

### Existing OCR prototype to evaluate

The sibling project `../fin-eng-basics` contains exploratory work that may be useful when integrating OCR and receipt-field extraction:

- [`receipt_field_extraction.ipynb`](../fin-eng-basics/receipt_field_extraction.ipynb) uses Tesseract to group recognized words into lines and heuristically extract receipt items, totals, and dates.
- [`ocr_fundamentals.ipynb`](../fin-eng-basics/ocr_fundamentals.ipynb) and [`easyocr.ipynb`](../fin-eng-basics/easyocr.ipynb) exercise OCR on sample receipts, including faded and clearer images.

Review these notebooks as a starting point for an integration spike, not as production-ready teller verification. Their sample retail receipts and heuristic extraction logic may not match bank tellers or Doccosa's required fields; validate and adapt them against representative, consented teller samples, and preserve the human-review-only decision flow described above.

References:

- [Tesseract OCR source and license](https://github.com/tesseract-ocr/tesseract)
- [PaddleOCR source, capabilities, and license](https://github.com/PaddlePaddle/PaddleOCR)

## Customizable HTML receipt template and generation

An authorised Site Admin can upload and customize an HTML receipt template. The Site owner controls who has admin access. The template uses documented placeholders that Veil replaces with each payer's verified information, for example:

```html
<h1>{{site_name}} receipt</h1>
<p>Student: {{student_name}}</p>
<p>Student ID: {{student_id}}</p>
<p>Collection: {{collection_name}}</p>
<p>Amount paid: {{amount}}</p>
<p>Paid on: {{paid_at}}</p>
<p>Receipt number: {{receipt_number}}</p>
```

Veil should validate placeholder names, show a preview with sample data, and require the Site Admin to approve the template before publishing it. A supplied image or PDF may be used as a visual reference for creating the HTML template, but OCR/layout analysis is only an aid and the admin must review the result. Generate a downloadable receipt (recommended output: PDF) after payment confirmation. Do not silently infer or alter official receipt wording.

Because templates contain HTML, accept only the supported template syntax and safe markup. Sanitize output, escape payer-provided values, disallow scripts/event handlers and unsafe external resources, and render in an isolated process. Do not execute arbitrary site-authored JavaScript.

After a current checkout is confirmed—or a historical teller is approved—generate a receipt for that payer using the approved template. Populate only confirmed payment details and the required student fields (for example: student name/reference, collection/session, amount, paid date, and unique receipt number). Receipts are generated from the template; an individual site admin does not sign each receipt, and cryptographic signing is not part of this concept. Whether to add a QR-based receipt lookup is still open.

Keep an audit record of template changes, historical teller decisions, and receipt generation or revocation. Never generate a paid receipt before payment confirmation or historical-review approval.

## Site-level administrators

Sites should support membership so a site owner can let other people manage that site without sharing account credentials or granting access to every site.

The Site owner controls membership and can invite, change, or remove site admins. Admin access is scoped to the specific Site; it does not grant access to the owner's other Sites.

| Role | Scope and permissions |
| --- | --- |
| Site owner | Full control of the site, membership, collections, and site payment-wallet setup. |
| Site admin | Manage site content and collections; customize the receipt template; review historical teller submissions and manage receipts for that site. |

Membership must be scoped to one site and checked on every management endpoint. Record important actions—invites, role changes, teller approvals/rejections, and receipt issuance/revocation—in an audit trail. The site owner remains the owner; an admin role does not transfer ownership. Whether to add a separate read-only reviewer role can be decided later.

## WhatsApp notifications and balance queries

Notify the Site owner and its authorised admins through their linked WhatsApp accounts when a current checkout payment is confirmed. Notifications should identify the Site/collection and amount without exposing unnecessary payer information. Historical teller approvals may also send a notification, clearly distinguished from a new online payment.

Authorised owners/admins should be able to query the balance of their Site's provisioned FossaPay wallet over WhatsApp. Recommended MVP command: `balance` when the linked person manages one Site, or `balance <site-name-or-slug>` when they manage multiple Sites; if ambiguous, ask them to choose. Respond with the wallet balance, currency, and an “as of” timestamp—do not expose a transaction history by default. Resolve requests only for a WhatsApp identity linked to a Site membership; never expose wallet balances to an unlinked number. Use the provider's current wallet balance API rather than deriving a balance from Veil's collection submissions.

## Collection fee settings

Each collection should expose who bears the FossaPay checkout fee:

- **Payer pays** (`feeBearer=customer`): fee is added to the payer's checkout amount.
- **Organisation pays** (`feeBearer=merchant`): fee is deducted from the organisation's settlement.

The Site owner and authorised Site Admins can update this setting for their collections. Veil platform admins can also manage or correct the setting through platform administration. Enforce Site ownership/membership and platform-admin permissions on the API, not only in the UI, and audit who changed the setting and when. Apply the selected setting to newly created checkouts; do not silently change the terms of an already-created checkout.

## Data and safety requirements

- Limit each historical teller image/PDF upload to 2 MB. Upload through the backend to Cloudinary using private/restricted delivery; keep Cloudinary credentials server-side and store the provider asset identifier rather than a public URL.
- Retain reviewed teller files in Cloudinary for one day, then delete eligible files through the weekly cleanup job. The cleanup sweep may mean actual deletion happens at the next weekly run; never delete a still-pending item needed by a reviewer.
- Add Docker Compose support for local development/testing with the API, background OCR/weekly-cleanup worker, and Postgres using a persistent named database volume. Cloudinary remains the file store; do not make a local Docker volume a public or permanent copy of teller documents. Use only short-lived local processing files and clean them up.
- Do not store OCR data or upload URLs in public collection responses.
- Prevent duplicate payment handling. Current online checkouts and historical teller backfills must not both create separate receipts for the same dues payment.
- Store extracted OCR fields and reviewer decisions separately from the original upload; make corrections and approval actions auditable.
- Treat student identifiers and teller contents as sensitive. Do not send documents to third-party OCR APIs unless Doccosa/Veil explicitly approves that data flow.
- Make verification and receipt issuance idempotent so retries cannot create multiple paid records or receipts.

## Decisions finalized for implementation

1. **Receipt placeholders and receipt number format**:
   - Supported placeholder allowlist: `site_name`, `collection_name`, `receipt_number`, `amount`, `amount_ngn`, `currency`, `paid_at`, `payment_route`, `payer_name`, `payer_reference`, `payer_email`, `student_name`, `student_id`, `issued_at`.
   - All payer-provided values are HTML-escaped prior to substitution, rendered HTML/CSS is constrained to safe structural tags + benign inline CSS declarations, and scripts, iframes, external resources, and event handlers are rejected.
   - Server-generated unique receipt number format: `RCP-<SITE6>-<YYYYMMDD>-<HEX6>` (e.g., `RCP-FACULT-20261206-A1B2C3`).
   - Conservative default: **QR lookup page is excluded in this delivery**; receipts record only confirmed payment/approval data, rendered HTML snapshot, and downloadable PDF output.
2. **Sibling `../fin-eng-basics` OCR prototype evaluation**:
   - Evaluated `receipt_field_extraction.ipynb`, `ocr_fundamentals.ipynb`, and `easyocr.ipynb`.
   - Retained Tesseract line-grouped word ordering and autocontrast normalization behind a replaceable `SelfHostedTesseractOcrEngine` boundary (plus `pypdf` embedded text extraction and `pdftoppm` page rendering).
   - Rejected retail-receipt line-item table heuristics (`qty`, `description`, `rebate`) because Nigerian bank tellers and transfer slips use reference/session IDs, NGN currency amounts, dates, and bank names rather than itemized POS tables. Extracted fields remain strictly advisory and never approve payments.
3. **Retention and weekly cleanup delay**:
   - Reviewed teller files (`verified`, `receipt_issued`, `rejected`) become eligible for deletion `TELLER_RETENTION_DAYS` (default `1` day) after terminal review. Because deletion runs on the background worker's weekly sweep (`--cleanup-interval-hours 168`), actual removal from Cloudinary may wait up to the next weekly run; `submitted`, `processing`, `pending_review`, and `resubmission_required` items (or parents of pending appeals) are never deleted.


