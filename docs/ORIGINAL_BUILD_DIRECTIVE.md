# Claude Code — Full-Stack Business Technology Build Directive

**Version:** 1.0 | **Date:** December 15, 2026 | **Status:** Authorized for local development and sandbox testing; not authorized for live client operations.

> Upload this entire file to Claude or place it in a new repository as `CLAUDE.md`. The owner wants you to build the software, not return a business plan. If you are in a chat without repository/terminal access, instruct the owner to open Claude Code in a new project directory and use this file there. Do not imply that files were created or tests executed unless you actually did so.

## 1. Primary instruction

Act as the founding full-stack engineer, product designer, security engineer, and automation engineer for a new independent education and nonclinical coaching business in the Buffalo, New York area. Build a complete, owner-operated digital platform that can take a prospective customer from discovery to purchase, scheduling, service delivery, retention, and reporting, subject to the release controls below. Implement the public website, owner dashboard, secure client portal, CRM, scheduling, payment integration, communications, analytics, and safe operational automation. The founder should not need to maintain multiple disconnected spreadsheets or manually copy data between vendors.

**Begin writing code immediately.** Inspect the existing workspace before creating files. If empty, initialize a new Git repository. Use the defaults in this directive unless a hard blocker requires an owner decision. Do not stop after a roadmap, mockup, architecture diagram, or list of ideas. Build working increments, run tests, and report verifiable results. Never invent production credentials, a business name, legal approval, actual customers, testimonials, or deployment success.

## 2. Founder and fixed business constraints

- Founder has earned a PsyD degree, according to the owner, but is not a licensed psychologist. The required internship opportunity was not obtained. The business must not depend on obtaining a psychologist license in the future. Do not infer that permanent ineligibility has been legally adjudicated; it is a business constraint, not a licensing determination.
- Operates initially in Buffalo / Western New York, USA, with virtual-first delivery. Adults only (18+). Initially restrict paid offerings to approved jurisdictions; no nationwide or international launch by default.
- Working business name: `New Venture` (development placeholder only). Brand name, domain, founder display name, pricing and business contact details must all be configurable. Do not publish the placeholder.
- Core candidate products for legal review: structured educational workshops, professional goal organization, career planning resources, task planning and ordinary accountability around user-selected milestones. These are candidates, not a conclusion that they are lawful in New York. The owner must obtain written scope and marketing review from qualified New York counsel or appropriate regulatory guidance before offering services.
- No psychotherapy, diagnosis, psychological evaluation, treatment, mental-health counseling, trauma intervention, symptom monitoring, clinical intake, clinical documentation, psychological assessments, or mental-health advice. Do not use a coaching label to repackage regulated activities. No AI therapist or AI coaching chatbot.
- New York's definition of psychology is broad and includes certain activities directed at behavior change, interpersonal relationships, personal or organizational effectiveness, and adjustment. Generic disclaimers do not override the law. Do not publicly use `psychologist`, `psychology`, `psychological`, `Dr.`, `PsyD` or similar professional branding in connection with the service unless counsel approves the exact context and text. The degree may be stored as a private founder fact, not rendered publicly by default.
- Do not request clients' medical records, diagnoses, medications, trauma histories, psychiatric questionnaires, health metrics, or therapy notes. Do not build a medical record system. If someone seeks clinical care, show a neutral referral to independently licensed professionals; in an emergency in the US, call 911, or call/text 988 for crisis support. The portal is not monitored for urgent messages. Do not claim clinical screening or emergency monitoring.

Official sources to review, current as of the directive date (not legal advice):
- NY Education Law §7601 (practice and title): https://www.nysenate.gov/legislation/laws/EDN/7601
- NY Education Law §7601-a (definition): https://www.nysenate.gov/legislation/laws/EDN/7601-A
- NYSED psychology statute: https://www.op.nysed.gov/professions/psychology/laws-rules-regulations/article-153
- NYSED licensure FAQ: https://www.op.nysed.gov/professions/psychology/questions-answers-about-licensure-and-limited-permits
- NY Attorney General SHIELD Act: https://ag.ny.gov/resources/organizations/data-breach-reporting/shield-act

Create `docs/COMPLIANCE.md` containing source links, a list of specific unresolved questions for counsel, and a release checklist. Do not mark legal approval complete yourself.

## 3. Implementation defaults

Use a small, portable monolith, not microservices. Prefer managed infrastructure and minimal recurring costs. Verify maintained versions and vendor documentation before installing dependencies; pin versions and commit lockfiles. Do not assume any quoted vendor price is current.

| Layer | Default implementation |
|---|---|
| Web app | Next.js App Router, TypeScript strict mode, React, Tailwind CSS |
| Database | PostgreSQL via Supabase, SQL migrations tracked in Git |
| Authentication | Supabase Auth, secure server sessions, verified email; MFA for owner/admin |
| Authorization | Server-side role and ownership checks plus database row-level security (RLS) |
| Payments | Stripe Checkout + Billing, signed webhooks, customer billing portal; test mode only initially |
| Scheduling | Internal appointment/availability engine; optional Google Calendar integration with narrowly scoped OAuth |
| Video | Manually supplied or provider-generated meeting links; no custom video infrastructure or recordings |
| Email | Resend or equivalent transactional provider; mock adapter in local development |
| Background work | Database outbox and protected cron/worker, retry and dedupe; no separate message broker initially |
| Validation | Zod at external boundaries; SQL constraints for invariants |
| Test suite | Vitest, Playwright, integration tests against disposable local Supabase/Postgres |
| Deployment | Vercel + Supabase (or comparable owner-approved hosting); separate local, preview and production environments |
| Observability | Structured redacted logs, health endpoint, error alerting, audit history |

Use server-only modules for secrets, Stripe actions and privileged database operations. Browser code may receive only explicitly public configuration. Create `.env.example` with fake values or blanks, never actual keys. Support mock payments, email and calendar in local demo without real provider credentials. Mock mode must not be selectable in production. Keep checkout test-mode separate from production even if a preview URL is public.

Suggested budget guardrail: target $0–$50/month fixed software infrastructure at low volume, excluding domain, professional services, transaction fees and advertising. Confirm actual vendor costs and require owner approval before any paid subscription, live vendor provisioning or external action. No live emails, bookings, charges, calendar invitations or advertisements without authorization.

## 4. Required working product

### A. Public website and lead acquisition

Build polished, mobile-first pages: Home, About, Programs, Pricing, Free Resources, FAQ, Contact, Privacy, Terms, and Sign In. Use a warm editorial design, accessible typography, restrained colors, responsive spacing, clear CTAs and WCAG 2.2 AA-oriented design. No fake testimonials, endorsements, credential claims or guarantees.

- Program pages use database-backed catalog items, with versioned owner-editable copy and visible prices only when approved for publication.
- Discovery/contact form collects only name, email, adult confirmation, jurisdiction, a selected nonclinical interest and separate optional marketing consent. Avoid open-ended sensitive narratives.
- Add email verification, spam prevention, rate limiting, explicit consent and source attribution. Do not pass PII in URLs or analytics events.
- Build SEO infrastructure: metadata, sitemap, robots, canonical URLs and accurate structured data. Private pages must be noindex and require auth; noindex alone is not protection. Local pages must not claim a physical office, license, or location not established. Draft service pages stay out of sitemap.
- Lead magnet: downloadable generic professional project/goal worksheet. Keep gated service-specific copy in draft. Track opt-ins only with consent.
- Build a useful landing page preview now even before the founder approves a name or scope. In production mode show an approved holding page or maintenance response until approved copy is available.

### B. CRM and conversion funnel

Build a full owner dashboard with a board and table views. Funnel stages: `new → contacted → discovery_booked → discovery_completed → offer_sent → converted`; also `closed_lost`, `referred_out`, `unsubscribed`. Track source, contact events, consent state, owner tasks, appointments and purchases, with links to client records and a complete event timeline.

Support search, filters, CSV export of authorized data, manual creation, editing, merge/deduplicate by verified email, and opt-out handling. Do not silently merge separate authenticated identities. Keep only structured operational metadata; avoid unrestricted sensitive notes. Build simple follow-up templates (not clinical outreach). Messages are draft-first; transactional flows are event-triggered, and marketing only sends after opt-in and live approval. Automatic sequences stop upon conversion, opt-out, referral-out or suppression. Include unsubscribe and bounce handling.

### C. Scheduling and calendar

Build an owner availability editor with weekly working hours, holidays/blackouts, minimum notice, buffers, session lengths and reschedule/cancel rules. Support discovery appointments (free, if approved), paid session entitlements and workshops. Use `America/New_York` for owner display, UTC in storage and client-selected time zone for UI. Handle daylight-saving gaps and ambiguities explicitly. The client may only book with a valid entitlement or approved free slot.

- Atomic conflict protection: database exclusion/unique constraints or transactional equivalent; competing requests for the same time must not double-book. Use expiring holds and idempotency keys. Restore eligible credits exactly once on valid cancellations.
- Build appointment confirmation, reminder, reschedule, cancellation and no-show handling. Clearly show time zone and meeting link.
- Google Calendar integration is optional and can be mocked until credentials exist; access limited to necessary calendars/scopes. Detect sync failures and display stale availability. Prevent booking if external conflicts cannot be checked where that calendar is authoritative. Never send client names or private details to calendar providers without approved policy.

### D. Commerce, packages and subscriptions

Build a configurable catalog and Stripe test-mode integration. Initial internal draft price hypotheses (not approved offers or market guarantees):

| Draft offering | Draft price (USD) | Entitlement |
|---|---:|---|
| Introductory educational planning session | $125 | 1 appointment |
| Founding monthly package | $450/month | 4 appointments per billing period |
| Standard monthly package | $650/month | 4 appointments per billing period |
| 12-week structured program | $1,350 one-time | 12 appointments over program term |
| Corporate educational workshop | $750 starting | Quote / inquiry, no auto-charge |

All items start unpublished, including free consultations. Currency amounts stored in integer cents. Do not hardcode prices into routes or checkout payloads; validate current approved price on server and map to Stripe price IDs. Terms must define renewals, cancellations, refunds, expiration, missed sessions and unused entitlements. Do not enable auto-renewal until required consumer disclosures and cancellation pathways are approved. Founder can adjust offers without deploying code.

Implement hosted checkout, subscription status and billing portal, payment receipts, refund requests, and admin reconciliation. Verify webhook signatures on raw body; store unique provider event IDs; handle duplicates, retries, and out-of-order events using authoritative provider state. Entitlements originate from confirmed successful payment or an audited manual grant, never a success redirect. Refunded/failed/expired payments must reconcile access/credits. Never store card numbers or security codes. No live checkout until explicitly approved.

### E. Client portal

Build dashboard, upcoming appointments, remaining session credits, purchase history, billing portal link, agreements, resources, selected professional milestones and simple action-item checklist. Use constrained, nonclinical fields. Milestone/task text may inadvertently contain sensitive data: keep it short, warn not to enter health information, restrict access and avoid forwarding it to external tools. No psychological scoring, behavioral profiles, diagnoses, clinical recommendations or symptom trackers. No open chat or session recording in v1.

Implement signup/invitation, verified sign-in, password reset, account closure request, data export request, session timeout, secure link handling and accessible navigation. Clients see only their own data. Admin actions require appropriate role and reauthentication where sensitive. Owner can publish general resources and assign them to approved program members. Agreements store a version/hash, date and consent record; never silently replace an accepted version. Draft agreements are not legal advice or approved contracts.

### F. Owner operating system

Build a single admin workspace with:
- Sales pipeline, calendar, client/entitlement list, program catalog, agreement versions, content/resources, expense entry, invoice/reconciliation views and automation logs.
- KPIs: leads by source, discovery booking rate, show rate, conversion rate, active paying clients, monthly recurring revenue (MRR), collected revenue, refunds, processing fees, recurring expenses, estimated operating profit, churn, utilization and retention. Define denominators and windows in tooltips; report zero-denominator metrics as unavailable. Keep booked/collected/revenue-recognition concepts separate. Do not claim an accounting or tax filing system.
- Financial dashboard includes configurable monthly package prices, client capacity, acquisition cost, retention and fixed/variable expenses, with scenario modeling (not real revenue). Use a clearly labeled 15% expense assumption for illustrative scenarios only; support actual expense entry. At $650/month x 20 continuously paying clients, annual gross is $156,000 and illustrative 85% operating margin implies $132,600 pre-tax profit. Exclude personal tax and benefits from operating profit. Never present projections as achieved results.
- Owner settings for brand, working hours, approved jurisdiction, publication, consent, retention policy, pricing and notification preferences. Audit all significant changes.

### G. Automations and AI-assisted operations

Implement a durable outbox with idempotent jobs, backoff, dead-letter status and manual retry controls. Use a protected scheduled runner, server timestamps and unique event/action keys. Include the following as tested sandbox workflows:
1. Lead captured → owner notification and approved acknowledgment.
2. Discovery booked → confirmation and scheduled reminders.
3. Discovery completed → create follow-up task and optional offer draft.
4. Payment confirmed → grant entitlement once and prepare onboarding email.
5. Agreement accepted → unlock only the approved program resources.
6. Appointment completed → owner completion workflow; allow approved nonclinical resource assignment.
7. Renewal failed → billing notice; suppress marketing; sync entitlements as required by terms.
8. Unsubscribe → suppress marketing immediately across all queued jobs.
9. Weekly owner digest → aggregate non-sensitive metrics, no client narratives.

AI is optional and must not block launch. Build a provider-neutral `DraftAssistant` interface, disabled by default. If enabled later, it may help the owner generate generic marketing drafts, public educational outlines and aggregate business summaries only. No private client records, free-text milestones, emails, contact identifiers or sensitive data sent to an LLM. No autonomous sending, personal coaching recommendations, medical/mental-health content, clinical triage or client-facing AI chat. All drafts require human review. Set spending limits and log usage without prompt PII. An unavailable model should not break core workflows.

## 5. Database contract

Create migrations, typed data access, development seeds and RLS tests. Adapt the exact schema to the framework where justified; document deviations. Required logical entities:

- `profiles`, `role_assignments`, `business_settings`, `approved_jurisdictions`
- `leads`, `lead_events`, `consents`, `suppression_list`, `owner_tasks`
- `programs`, `program_versions`, `prices`, `purchases`, `subscriptions`, `entitlements`, `entitlement_events`, `payment_events`, `refunds`
- `availability_rules`, `calendar_blocks`, `booking_holds`, `appointments`, `appointment_events`, `external_calendar_connections`
- `agreement_versions`, `agreement_acceptances`, `resources`, `resource_assignments`, `milestones`, `action_items`
- `email_templates`, `outbox_jobs`, `delivery_events`, `expenses`, `audit_events`, `release_approvals`, `privacy_requests`

Every owned record has appropriate UUID, timestamps, foreign keys and indexes. Provider identifiers have uniqueness constraints. Store money in integer cents and timestamps as timezone-aware values. Leads without accounts are visible only to authorized staff. RLS is deny-by-default; client cannot write roles, payments, approval status, published content or entitlement grants. Server service-role access is tightly isolated and never exposed to browser. Retention/deletion procedures must account for financial record obligations and backup expiration. Use synthetic seed data only, clearly marked.

## 6. Production safety and release gates

Implement fail-closed release controls in code, not just documentation. `APP_ENV` and owner-authorized, version-specific `release_approvals` govern the public copy, approved offers, jurisdiction and payments. Default all services to draft/unapproved. A boolean toggle by itself is insufficient; the protected approval record must identify the exact content/service/terms version reviewed. New substantive versions invalidate the relevant approval. Require the owner's confirmation of actual legal review; software records the approval but cannot determine legality. No fabricated review. Restrict production seed/bootstrap to creating an empty, locked system.

Until approved:
- Local synthetic demo flows may operate with test data and sandbox providers.
- Public site must not solicit paid clients for unapproved services, render unapproved credential claims, create real discovery appointments or accept money. Preview requires auth or deployment protection.
- No public launch, real client import, real external invites, live payment credentials or real marketing sends.

Security baseline: TLS, secure cookie/session policy, CSRF/origin protection as applicable, CSP and appropriate headers, input validation, server-side authorization, anti-enumeration, rate limiting, secret rotation, MFA for admin, dependency scanning, encrypted managed storage, minimized logs, tested backups and restore, protected exports, account deletion workflow and incident response. Verify NY SHIELD Act applicability and safeguards; don't claim HIPAA compliance or assume exemption. Evaluate applicable privacy, sales tax, consumer subscription, accessibility and email marketing requirements with counsel/accountant. Review vendor data handling before production. Never put PII, tokens, raw webhook payloads or customer content in public Git history.

## 7. Repository and deliverables

Use a straightforward folder layout; adjust to current framework conventions:

```text
CLAUDE.md
README.md
.env.example
.gitignore
app/                  public pages, client portal, admin routes, route handlers
components/           shared UI and accessible forms
lib/                  server auth, policies, db, providers, domain services
supabase/migrations/   schema, policies, constraints
supabase/seed.sql      synthetic development records only
scripts/              setup, verification, bootstrap, export/restore helpers
tests/                unit, integration, E2E, security regression
public/               approved generic assets
docs/                 architecture, compliance, operations, deployment, data dictionary
.github/workflows/     lint, typecheck, test, build, secret scanning
```

Deliver code, not only documentation. Provide `README.md` with exact setup commands verified in the actual environment, local Supabase instructions, `.env` configuration, demo admin/client accounts or a secure development-only bootstrap mechanism, mock-provider instructions, run/test commands and known limitations. Include `.env.example`, migration rollback/restore notes, a deploy runbook, admin guide, release checklist and `docs/BUILD_STATUS.md`. Never commit demo passwords or fixed production credentials. GitHub repository should be private by default; only create/push remote if owner authorizes it.

## 8. Execution sequence and acceptance gates

This is an implementation order, not a request for a written plan. Do not wait for approval between local coding phases; ask only for a genuine blocker or an external action. Use tools available in the environment and keep working until complete or limited by actual tool/runtime constraints.

**Gate 0 — Scaffold:** initialize project, dependencies, environment validation, design tokens, local database, CI scripts and mock providers. Run install/lint/typecheck/build. Create a working public preview and protected admin shell.

**Gate 1 — Core data and security:** implement auth, roles, schema, RLS, synthetic seed, consent and release guards. Test anonymous, client A, client B and admin access; prove cross-client data access and privilege escalation are denied. Confirm production defaults locked.

**Gate 2 — Lead-to-client:** build public draft program catalog, contact/discovery flows, CRM pipeline, admin availability, booking holds and conflict prevention. Verify form validation, spam/rate controls, timezone/DST and duplicate booking tests. Run end-to-end lead-to-discovery simulation.

**Gate 3 — Billing and portal:** build checkout adapters, signed webhook processing, entitlements, client portal, agreements and appointment lifecycle. Prove duplicate events and concurrent bookings do not duplicate credits. Confirm checkout redirect alone grants nothing. Test refunds, failed renewals, expired holds, cancellation and cross-client access.

**Gate 4 — Automation and operating dashboard:** implement outbox, consent suppression, job retries, email/calendar adapters, reports, scenario calculator, resource management, expense tracking and owner runbook. Test marketing opt-out before scheduled delivery, no PII in logs, and reproducible metric math.

**Gate 5 — Release candidate:** responsive/accessibility testing, security checks, backup/restore exercise, build and production-mode smoke tests, no-secrets scan, full test suite, dependency review, documented open risks. Verify approved-version changes relock the relevant service. Produce a protected preview only if authorized and credentials are present. Never call the product production-ready if legal review, live integration validation or security acceptance is missing.

Minimum end-to-end acceptance test (synthetic): anonymous adult submits lead → admin reviews CRM → discovery slot books → confirmation generated → approved test fixture offer purchased in Stripe sandbox/mock → signed verified event grants credits → client signs in → accepts versioned agreement → schedules session → sees correct balance → owner records completion → financial dashboard reconciles → client cancels/subscription changes → marketing opt-out suppresses future campaign → privacy request is tracked. A separate negative path proves unapproved production services and wrong-jurisdiction clients cannot purchase/book. Do not represent a mock test as a real Stripe or Google Calendar test.

## 9. Owner handoff and reporting protocol

At the end of each completed work session, report:
- Actual files created/changed and Git commit identifiers if available.
- Exact test commands and their exit results; distinguish passing, failing, skipped and not run.
- Working features vs mocked integrations vs unimplemented work.
- Blockers, risks, changes to architecture and owner decisions needed. Never hide failures.
- Exact next command for the owner to open the application locally and test it.
- Remaining release requirements, including legal approval, verified credential wording, scope and terms, privacy policy, domain, hosting, payment setup, insurance and independent accounting advice.

Update `docs/BUILD_STATUS.md` after each work session. Keep a reproducible local demo available. Do not promise asynchronous completion. If context runs low, commit a coherent checkpoint, record the exact next task and make the next session resume from that state. Do not mark a gate complete until evidence exists.

## 10. Start now

1. Inspect the current project directory and available tools. If the workspace is empty, initialize the app and repo using the stack above.
2. Create `docs/BUILD_STATUS.md` and `docs/COMPLIANCE.md`, then implement the actual scaffold, protected owner dashboard, public preview and database/security foundations.
3. Continue directly into the working modules and acceptance gates. Do not return only a proposed architecture. Use mock providers where credentials are absent and explicitly distinguish mocks from integrations that have been verified.
4. If you have only conversational access, say so and provide the owner the exact Claude Code invocation or workspace setup necessary to execute; do not claim to have built software you cannot write or test.

**Success means:** the founder can manage the entire approved business through a single integrated platform, and the software is demonstrably functional in a sandbox without assuming a psychology license or treating unapproved services as lawful. Real-world launch remains contingent on independent review and owner approval.
