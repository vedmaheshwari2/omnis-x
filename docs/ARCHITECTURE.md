# OMNIS X — Architecture

```
frontend/ (React 19 + TypeScript + Vite + Tailwind + Framer Motion + Cytoscape + Recharts)
   └─ /api/*  ──►  backend/app (FastAPI)
                      ├─ api/routes.py        REST contract (OpenAPI at /api/docs)
                      ├─ api/security.py      auth · CSRF header · rate limits · security headers
                      ├─ services/            ORACLE orchestration & features
                      │   pipeline.py   intake→analysis→re-evaluation, hypotheses, reviews, events
                      │   intake.py     stage → privacy review → commit
                      │   chronos.py    timeline, snapshots, replay
                      │   reports.py    ATLAS: content, HTML, PDF
                      │   graph.py      evidence-first graph
                      │   community.py  privacy-preserving reporting
                      │   assistant.py  grounded Q&A · analytics.py · sample.py
                      ├─ engine/              deterministic specialists (pure functions)
                      │   spectra.py  SPECTRA  uploads, images, OCR, QR, PDF, email
                      │   lingua.py   LINGUA   language, urgency, identity, actions, structure
                      │   sentinel.py SENTINEL offline URL analysis (never fetches)
                      │   indicators.py, privacy.py, dna.py, similarity.py
                      │   nexus.py    NEXUS    pair features, decision, confidence formula, clusters (NetworkX)
                      │   coincidence.py, veritas.py (VERITAS), contradictions.py, gaps.py
                      │   impact.py, mutation.py, doppelganger.py, llm.py (optional)
                      ├─ models.py  SQLAlchemy 2 models · db.py schema init + version marker
                      └─ SQLite (data/omnis.db) — any SQLAlchemy URL via OMNIS_DATABASE_URL
```

## Pipeline (one controlled pass, not a swarm of AI calls)
1. **Ingestion (SPECTRA).** Content-signature validation; image decode, perceptual hash, palette, OCR (both polarities), QR; PDF text, metadata and active-content markers; email headers.
2. **Privacy.** Detections are shown to the submitter, who chooses what to mask. Originals are never stored, and correlatable identifiers are kept as salted hashes.
3. **Indicators (SENTINEL).** URLs (defanged), registered domains, emails, hashed phones and free-mail addresses, reference codes and wallets.
4. **LINGUA and DNA.** A normalised, versioned fingerprint (schema 1.0). Each attribute has a confidence and a basis; unknowns are listed explicitly.
5. **VERITAS classification hypothesis.** An initial score from supporting evidence only, then a challenged score after contradictions and alternatives. Both are kept in history.
6. **NEXUS re-evaluation.** Each pair is decomposed into features: kind (observed, inferred or derived), family, strength, distinctiveness, explanation and references. A relationship needs distinctive observed evidence, or at least two independent inferred families. Generic wording never creates an edge; such pairs are recorded as *suppressed candidates* with the reason.
7. **Coincidence assessment, relationship hypotheses, campaign clusters** (connected components of three or more incidents).
8. **Contradictions** (incident-level, cross-incident and hypothesis-weakening) and **evidence gaps**, ranked by usefulness = discriminating power × uncertainty of the affected hypotheses.
9. **Measures.** Severity (potential seriousness), confidence (from the classification hypothesis) and completeness (applicable checks performed), each with its own history.
10. Every step writes a `TimelineEvent`. These events drive the Timeline, the Time Machine and Replay.

## Confidence formula (not a probability)
Per family *f*, `c_f = quality(kind) × strength × distinctiveness`, where quality is 1.0 for observed, 0.6 for inferred and 0.3 for derived. Then `support = 1 − Π(1 − 0.7·c_f)`, `score = min(cap, support − contradiction_penalty − alternative_penalty)`.

The cap is 0.78 when unverified, so machine assessments never reach "very high". It rises to 0.92 after human verification, and falls to 0.55 or 0.70 when no directly observed evidence exists. Levels: <0.2 very low, <0.4 low, <0.6 moderate, <0.8 high, otherwise very high.

## Human review
Decisions (accept, reject, unresolved, verify; resolve a contradiction; provide or confirm a gap) are stored as `Review` rows. They are added to hypothesis and relationship history and trigger re-evaluation. The machine never overwrites a human status.

## Extending to PostgreSQL
Set `OMNIS_DATABASE_URL=postgresql+psycopg://…` and install `psycopg`. Models use portable types (JSON columns). For schema evolution, initialise Alembic against `app.db.Base.metadata`; `schema_meta.schema_version` records the current version.

## Adding an engine
Engines are pure functions over dicts with documented inputs and outputs. Add a module under `engine/`, call it from `services/pipeline.py`, and record a `TimelineEvent` describing input, result and why it matters.

## Accounts and access control
- `app/auth.py` — scrypt password hashes, RFC 6238 TOTP (standard library only), opaque server-side sessions (only a SHA-256 of the token is stored).
- `app/api/security.py` — resolves the `omnis_session` cookie (or Bearer token) to a user for every request and records the actor and IP for the audit log.
- `app/access.py` — computes what the caller may read and write: cases assigned to them or their team, cases they own, organisation-wide read for auditors, explicit cross-organisation shares, and approved 72-hour read-only grants. `redact()` replaces any hidden incident/evidence id in a response with a "restricted" stub that names only the case and team.
- Two-person rule: the first "verify" on a finding records `verification_requested`; a different investigator must confirm it.
- Chain of custody (`custody_events`) logs ingest, view, download and export; downloads re-hash the stored file. Prosecution packages carry a SHA-256 manifest signed with HMAC-SHA256 (`OMNIS_SIGNING_KEY`).
- Schema changes are applied by a small idempotent migration in `db.init_db()` (adds missing columns), so existing databases keep their data.
