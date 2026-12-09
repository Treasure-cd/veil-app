# Implementation Plan: Veil Sites

**Date**: 2026-12-06 | **Spec**: User conversation, 2026-12-06

## Summary

Add a no-code Veil Sites feature: users create one or more branded public pages at `yourveil.xyz/{slug}`, design them with a drag-and-drop editor, and publish them without forced Veil styling. Each published page has only a small, unobtrusive “Powered by Veil” attribution. Use Puck with a Veil-owned component library, persist structured page JSON in the existing Postgres database, and render only published data through the existing React application.

The initial release provides broad visual customization (section ordering, layouts, colors, typography, spacing, backgrounds, and image URLs) while excluding arbitrary user-authored HTML, CSS, or JavaScript. File uploads, multiple pages per site, custom domains, collaboration, and SEO-grade server rendering are deferred.

## Technical Context

**Language/Version**: Frontend React 19 + TypeScript + Vite; backend Python 3.14+ + FastAPI

**Primary Dependencies**: Existing React Router, API client, SQLModel, SQLAlchemy, Alembic, and Postgres; add `@puckeditor/core` (MIT, React 19 supported)

**Storage**: Existing Postgres; persist site metadata and versioned Puck data in JSON columns, using a Postgres JSONB variant while retaining SQLite compatibility for tests

**Testing**: Existing backend pytest suite and frontend TypeScript/Vite build; focused feature validation should cover ownership, slug handling, publish state, and public rendering

**Target Platform**: Existing Vercel-hosted Vite SPA and FastAPI Cloud API

**Performance Goals**: No numeric SLA specified; public pages should load one published page payload and avoid editor code on the public-view route
**Constraints**:
- Continue using Veil’s existing wallet/JWT authentication for management actions.
- Public content is untrusted. Render only registered components, validate payload shape/size, and never execute arbitrary site-authored code.
- Use a root-path slug URL (`yourveil.xyz/{slug}`); reserve existing application paths and prevent conflicting slugs.
- Keep all existing Veil routes working. Public-site routes must not inherit the authenticated dashboard layout.
- The Vite SPA fallback already exists; public pages are client-rendered in this release. Do not promise search/social crawler rendering parity.
- The Veil attribution is required but visually minimal; do not impose Veil logos, colors, or templates on the site's design.

## Constitution Check

No repository constitution file was found. The plan preserves the existing frontend, API, database, authentication, and deployment architecture, and adds no unrelated platform migration. No known principle violations.

## Applied Guidelines

No matching framework implementation guidelines are available in the repository's guideline catalog; its current technology-specific content covers Spring Boot and Struts migrations only.

## Implementation Steps

### Phase 1: Setup

#### Step 1.1: Add Puck to the frontend
- **Requirements**: REQ-003
- **Design inputs**: This plan's technology decision; Puck save-and-render documentation
- **Description**: Add Puck to the existing React application, keeping editor dependencies and code out of the public-view bundle where practical. Define the shared component configuration as the source of truth for both editor and published rendering.

Tasks:
- [ ] T001 [Plan:1.1] Add `@puckeditor/core` to `frontend/package.json` and update `frontend/pnpm-lock.yaml`; confirm the installed release supports the repository's React 19 version.

### Phase 2: Foundational

#### Step 2.1: Persist sites and page versions
- **Requirements**: REQ-001, REQ-002, REQ-005
- **Design inputs**: Existing SQLModel/Postgres/Alembic conventions; wallet-authenticated `User` model
- **Description**: Add a site entity associated with its owner. Store `slug`, display name, status, draft page JSON, published page JSON, schema version, and timestamps. Enforce unique slugs and index owner lookups. Keep draft and published content separate so edits cannot alter a live page before publish.

Tasks:
- [ ] T002 [Plan:2.1] Add `Site` to `backend/app/models/site.py`, export it from `backend/app/models/__init__.py`, associate it with `User.id`, and model draft/published JSON with a SQLite-compatible JSON type and Postgres JSONB variant.
- [ ] T003 [Plan:2.1] Create and verify an Alembic migration in `backend/alembic/versions/` for the sites table, unique slug constraint, owner index, JSON fields, status, and timestamps.

#### Step 2.2: Enforce site rules in a service layer
- **Requirements**: REQ-001, REQ-002, REQ-005, REQ-007
- **Design inputs**: Current user dependency and API error conventions
- **Description**: Centralize slug normalization and reservation, ownership checks, allowed status transitions, payload size/schema validation, and draft-to-published snapshot behavior. Reserve all current top-level application paths (including `app`, `payments`, `pay`, `transactions`, `payroll`, `admin`, and `settings`).

Tasks:
- [ ] T004 [Plan:2.2] Implement site operations and validation in `backend/app/services/sites.py`; ensure every owner-scoped query is constrained by the authenticated user and only an explicit publish action changes public data.

#### Step 2.3: Expose owner and public API operations
- **Requirements**: REQ-001, REQ-002, REQ-005, REQ-006, REQ-007
- **Design inputs**: Existing FastAPI router and response patterns
- **Description**: Add authenticated create/list/read/update/draft/publish/unpublish operations and a read-only public lookup by slug. Public responses must omit drafts and owner-private fields. Register the router under `/v1`.

Tasks:
- [ ] T005 [Plan:2.3] Add request/response schemas and routes in `backend/app/routers/sites.py`, use `get_current_user` for management operations, expose only published content through the public lookup, and register the router in `backend/main.py`.

### Phase 3: User story 1 — Create a site and claim its address (P1)

#### Step 3.1: Connect the frontend to site APIs
- **Requirements**: REQ-001, REQ-002, REQ-005
- **Design inputs**: Existing `api()` client and API error handling
- **Description**: Add typed calls for owner-managed site operations. Preserve API errors so duplicate/reserved slugs and authorization failures are clearly shown.

Tasks:
- [ ] T006 [US1] [Plan:3.1] Add site types and API functions in `frontend/src/services/sites.ts` using the existing `api` helper from `frontend/src/services/api.ts`.

#### Step 3.2: Add site management and creation flow
- **Requirements**: REQ-001, REQ-002
- **Design inputs**: Existing authenticated layout, navigation, and Veil visual patterns
- **Description**: Add a Sites area where a signed-in user can create a site, choose a display name and URL slug, see availability errors, and open their editor. Support multiple sites per user at the data/API level; do not introduce team membership or roles.

Tasks:
- [ ] T007 [US1] [Plan:3.2] Create the site list and create form in `frontend/src/pages/Sites.tsx`, including slug preview, validation feedback, and links to edit or view each site.
- [ ] T008 [US1] [Plan:3.2] Register authenticated site routes in `frontend/src/App.tsx` and add a Sites navigation entry in `frontend/src/components/layout/Sidebar.tsx`.

### Phase 4: User story 2 — Design a page in the user's own style (P1)

#### Step 4.1: Define Veil's editable block library and visual controls
- **Requirements**: REQ-003, REQ-004, REQ-007
- **Design inputs**: Puck configuration API; no-forced-branding requirement
- **Description**: Create a cohesive but brand-neutral block set (for example, hero, text, image, columns, cards, buttons, and spacer/divider). Expose visual controls for colors, font choices, type scale, spacing, alignment, backgrounds, and section layout. Keep templates optional and fully editable. Use URL-based images in the initial release; defer file upload pending selection of an asset-storage service.

Tasks:
- [ ] T009 [US2] [Plan:4.1] Define shared Puck configuration and block renderers in `frontend/src/components/sites/builder/config.tsx` and adjacent files under `frontend/src/components/sites/builder/`; allow only the registered components and validated props.
- [ ] T010 [US2] [Plan:4.1] Add reusable site theme/style fields and responsive preview controls in `frontend/src/components/sites/builder/`, with no mandatory Veil logo, colors, or branding in the page canvas.

#### Step 4.2: Build the editor and draft-preview loop
- **Requirements**: REQ-002, REQ-003, REQ-005, REQ-007
- **Design inputs**: Puck editor API, authenticated site API, existing React Router structure
- **Description**: Implement editing with drag-and-drop section ordering, editing controls, desktop/mobile preview, draft save, and draft preview. Show save and error states clearly. The editor chrome may use Veil's product UI; the page canvas must represent the user's brand.

Tasks:
- [ ] T011 [US2] [Plan:4.2] Implement the editor screen in `frontend/src/pages/SiteEditor.tsx`, loading the owner's draft data, saving changes through the site API, and rendering explicit loading, save, and failure states.

### Phase 5: User story 3 — Publish and share a branded Veil URL (P1)

#### Step 5.1: Publish a stable public snapshot
- **Requirements**: REQ-005, REQ-006, REQ-007
- **Design inputs**: Site service publish rules and public response schema
- **Description**: Publish atomically from the latest validated draft, expose unpublish/deactivate behavior, and ensure draft edits never leak to public readers. Keep the existing slug stable after first publication in v1 to avoid broken-link behavior.

Tasks:
- [ ] T012 [US3] [Plan:5.1] Implement publish and unpublish state transitions in `backend/app/services/sites.py` and expose them through the authenticated routes in `backend/app/routers/sites.py`.
- [ ] T013 [US3] [Plan:5.1] Add editor actions and published URL/status feedback in `frontend/src/pages/SiteEditor.tsx` using the site API client.

#### Step 5.2: Render public sites at root-level slugs
- **Requirements**: REQ-004, REQ-006, REQ-007
- **Design inputs**: Shared Puck renderer configuration; current route tree and Vercel SPA rewrite
- **Description**: Add a public page route outside `AppLayout` so unauthenticated visitors see no dashboard navigation or auth modal. Load published data by slug, render only Veil-approved blocks, provide a not-found/unpublished state, and add exactly one subtle “Powered by Veil” attribution at the page bottom. Reserve system slugs and preserve the landing, checkout, and dashboard routes.

Tasks:
- [ ] T014 [US3] [Plan:5.2] Add the public page component in `frontend/src/pages/PublicSite.tsx` and register its root-level slug route as a public sibling of the authenticated layout in `frontend/src/App.tsx`.
- [ ] T015 [US3] [Plan:5.2] Render published JSON with the shared Puck config, apply user-selected page styling, set page title/description where available, and add the unobtrusive attribution without imposing Veil styling.

### Phase 6: Polish and release readiness

#### Step 6.1: Document and validate the feature
- **Requirements**: REQ-001, REQ-002, REQ-003, REQ-004, REQ-005, REQ-006, REQ-007
- **Design inputs**: Existing frontend/backend run and deployment documentation
- **Description**: Verify the full create-edit-preview-publish-visit journey, route collision behavior, user isolation, unpublish behavior, and mobile layout. Update relevant project documentation. Keep SEO-grade rendering, custom domains, uploads, and arbitrary code out of this release.

Tasks:
- [ ] T016 [Plan:6.1] Update `backend/README.md` and `frontend/README.md` with site feature behavior, migration/deployment notes, route behavior, and the initial media-upload limitation.
- [ ] T017 [Plan:6.1] Run the frontend build/lint and targeted backend checks; manually verify signed-in site creation, slug conflict handling, draft privacy, publish/unpublish, public rendering without login, and existing route behavior.

## Project Structure

```text
backend/
  app/
    models/
      site.py
      __init__.py
    routers/
      sites.py
    services/
      sites.py
  alembic/versions/
    <new_revision>_create_sites.py
  main.py

frontend/src/
  App.tsx
  components/
    layout/Sidebar.tsx
    sites/
      builder/
        config.tsx
        ...
  pages/
    Sites.tsx
    SiteEditor.tsx
    PublicSite.tsx
  services/
    sites.ts
```

## Validation Strategy

This is a feature addition to an existing SPA/API, not a framework migration. Validate the following observable journeys:

1. An authenticated user creates a site and receives a normalized, unique `yourveil.xyz/{slug}` URL; a reserved or claimed slug produces a clear error.
2. The owner can reorder sections, change visual styles, save a draft, and preview it; the canvas includes no forced Veil branding.
3. Before publish, public lookup returns no draft. After publish, the public route renders the published snapshot without login and shows only a small “Powered by Veil” footer.
4. An unrelated authenticated user cannot read or modify another owner's site. Unpublishing removes public content.
5. Root landing, dashboard, payment, and checkout routes continue to resolve correctly; public pages remain usable at mobile widths.

Run `pnpm --dir frontend build` and `pnpm --dir frontend lint`, plus the backend's targeted pytest suite. SEO-grade server rendering and social-crawler verification are explicitly deferred.

## Scope Notes

- **Included**: multiple owner-managed single-page sites; slug reservation; Puck editor; broad visual styling and layout controls; draft/preview/publish; public root-path rendering; discreet attribution; URL-based images.
- **Not included**: custom domains/subdomains; multi-page navigation; collaborative access; analytics; arbitrary HTML/CSS/JavaScript; built-in asset uploads; SSR/prerendering for SEO.
- **Assumption to validate before execution**: a single page with URL-based image sources is acceptable for the first release. If local image uploads are required at launch, choose an object-storage provider and add its authenticated upload flow before implementation.

## Requirement Mapping

| REQ ID | Description | Plan Items | Implementation Evidence |
|--------|-------------|------------|------------------------|
| REQ-001 | A signed-in user can create and manage a site with a unique URL-safe slug. | 2.1, 2.2, 2.3, 3.1, 3.2 | `backend/app/models/site.py`, `backend/app/services/sites.py`, `backend/app/routers/sites.py`, `frontend/src/pages/Sites.tsx` |
| REQ-002 | Site management data is private to its authenticated owner. | 2.1, 2.2, 2.3, 3.1, 3.2 | `backend/app/services/sites.py`, `backend/app/routers/sites.py`, `frontend/src/services/sites.ts` |
| REQ-003 | The owner can visually arrange and customize a page with drag-and-drop blocks and styling controls. | 1.1, 4.1, 4.2 | `frontend/src/components/sites/builder/config.tsx`, `frontend/src/pages/SiteEditor.tsx` |
| REQ-004 | Published pages have no forced Veil brand styling and show only a small “Powered by Veil” attribution. | 4.1, 5.2 | `frontend/src/components/sites/builder/`, `frontend/src/pages/PublicSite.tsx` |
| REQ-005 | Drafts can be saved and previewed; publishing exposes a stable published snapshot, and unpublishing hides it. | 2.1, 2.2, 2.3, 4.2, 5.1 | `backend/app/models/site.py`, `backend/app/services/sites.py`, `backend/app/routers/sites.py`, `frontend/src/pages/SiteEditor.tsx` |
| REQ-006 | Anyone can visit a published site at `yourveil.xyz/{slug}` without authenticating. | 2.3, 5.1, 5.2 | `backend/app/routers/sites.py`, `frontend/src/App.tsx`, `frontend/src/pages/PublicSite.tsx` |
| REQ-007 | Public rendering is responsive and limited to validated, registered components rather than arbitrary executable code. | 2.2, 2.3, 4.1, 4.2, 5.2 | `backend/app/services/sites.py`, `backend/app/routers/sites.py`, `frontend/src/components/sites/builder/`, `frontend/src/pages/PublicSite.tsx` |
