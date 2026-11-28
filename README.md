# OMNIS X
### Omnis Intelligence & Investigation System
**Beyond Detection. Beyond Investigation. Into Intelligence.**

OMNIS X is an evidence-first, multimodal threat-intelligence and investigation platform. It takes suspicious messages, URLs, emails, screenshots, QR codes and PDFs. It fingerprints them, looks for relationships between incidents, and then **challenges its own conclusions**: contradictions, coincidence, alternative explanations and missing evidence. It reports three separate measures: threat severity, evidence confidence and investigation completeness.

> Intelligence without evidence is speculation. Detection without context is incomplete. Conclusions without uncertainty are dangerous.

---

## Quick start

**Requirements:** Python 3.10+. Optional: [Tesseract OCR](https://tesseract-ocr.github.io/) for text in images (install the `hin` language pack for Hindi). Node.js is **not** required, because the UI is prebuilt in `frontend/dist`.

```bash
./run.sh          # macOS / Linux
run.bat           # Windows: extract the ZIP first, then double-click run.bat
```
Then open **http://localhost:8000** (run.bat opens it for you, and switches to port 8010 if 8000 is busy).

**Windows troubleshooting:** run.bat keeps its window open and explains any failure. The usual causes are: running it from inside the ZIP (use *Extract All* first); no Python 3.10+ on PATH (install from python.org and tick *Add python.exe to PATH*); or a blocked internet connection during the first-run package install. If it still fails, delete `backend\.venv` and run it again. On first launch you'll see the **OMNIS X Academy** tutorial; its last chapter loads the sample investigation.

Manual start:
```bash
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -r requirements-optional.txt   # optional: QR decoding + OCR
uvicorn app.main:app --port 8000
```

Frontend development (hot reload, proxies `/api` to port 8000):
```bash
cd frontend && npm install && npm run dev               # http://localhost:5173
```

Tests: `cd backend && pip install -r requirements-dev.txt && python -m pytest -q` (36 tests).

---

## What's inside

| Area | What it does |
|---|---|
| **Academy** | 12-chapter interactive tutorial. Chapters 3, 5, 6, 7 and 11 run the *real* engine on example text without storing anything. Progress is saved and it can be replayed from Help or Settings. |
| **Command Center** | Live counts, threat/confidence distributions, a priority queue (impact · evidence · urgency · related reports · open questions), relationship discovery, emerging patterns and the event stream. Demo data is labelled. |
| **Incident Intake** | Five steps: input → details → **privacy review** → a visible 10-stage pipeline → structured results. Supports paste, drag-and-drop and multiple files. |
| **Investigation Lab** | Uncertainty dashboard (three separate measures with confidence history), incident table and the **Digital Doppelgänger** detector against manually supplied reference identities. |
| **Incident detail** | The eight epistemic categories: observed, derived, interpretation, hypotheses, unknowns, contradicting, confidence and recommended verification. Also evidence, privacy record, DNA and links. |
| **Intelligence Graph** | Cytoscape graph. Solid edges are observed evidence, dashed are inferred, violet dashed are campaign hypotheses. Every edge opens a "Why are these connected?" panel. Includes filters, search, focus mode, clusters, isolated nodes and review actions. |
| **Incident DNA** | Per-attribute confidence and unknowns, a comparison view, a similarity matrix and the **DNA Mutation Tracker**. |
| **Timeline / Time Machine** | A slider that reconstructs "known at this time" versus "discovered later" from recorded history. |
| **Self-Challenging Engine** | Nine-stage hypothesis cards. An initial (support-only) score is challenged into a revised score, with an evolution timeline and human review. |
| **Coincidence Detector** | Rates each similarity as generic or distinctive, and checks independence, single weak features, timing, alternatives and contradictions. It reaches one of four verdicts and explains why. |
| **Missing Evidence** | Know / Suspect / Don't know / Missing, with gaps ranked by *usefulness* and a safe next step for each. |
| **Contradiction Network** | Claim-versus-claim graph with status workflow (unresolved, under review, resolved, invalid). |
| **Replay** | Play, pause, step, change speed and jump through the real event log, with input, result and why each step matters. |
| **Impact Simulator** | Assumption-driven scenarios, always labelled hypothetical. |
| **Community** | Anonymous or pseudonymous reports, a privacy preview, duplicate detection, moderation, retention limits, token-based self-deletion and k-anonymised aggregates. |
| **Reports** | 22-section intelligence reports exported as PDF, HTML or JSON. |
| **Analytics** | Twelve views computed from the database, with time ranges and demo labelling. |
| **Assistant** | Grounded Q&A over the record with clickable references. It says so when the answer isn't in the record. |

## Accounts and roles
OMNIS X has two sign-in portals. **Citizens** use `/login` (password or a one-time email code) to report and track their reports; anyone can also report **anonymously** at `/report` without an account. **Officials** use `/login/official`; they request an account at `/register/official`, an administrator approves it, and two-factor authentication (an authenticator app, TOTP) is mandatory. Five failed sign-ins lock an account for 15 minutes, sessions expire after 8 hours, and everyone can see and revoke their sessions under **My sessions**.

| Role | Can do |
|---|---|
| Citizen | Submit reports (choose: anonymous, identity to investigators only, or OK to contact), see status only (Received → Under review → Linked to a case → Closed), answer investigators' questions and upload more evidence. Never sees case details. |
| Analyst | Triage public reports, analyse and edit incidents in cases assigned to them or their team. |
| Investigator | Everything an analyst can, plus verify findings (two-person rule), message reporters, export the signed prosecution package. |
| Supervisor | Runs a team: assigns cases and people, shares a case with another organisation, approves or denies access requests (72-hour, read-only). |
| Auditor | Read-only across their organisation's cases, plus the audit log. |
| Admin | Approves accounts, sets roles and teams, resets 2FA and passwords, manages organisations. Sees case data only if assigned. |

**Need-to-know is enforced on the server.** Every API response is filtered by the caller's access. Matches in cases you are not assigned to appear as "restricted" with the case number and team, and you can request access with a written reason.

### Demo accounts
For local evaluation the app creates these accounts (all in the fictional "Demo Cyber Cell (DEMO)"). Password for all: **`Omnis@123`**. Two-factor authentication is switched off **for demo accounts only**; they are listed on both login pages under DEMO ACCOUNTS.

| Email | Role | Team |
|---|---|---|
| admin@omnis.demo | Admin | — |
| supervisor.a@omnis.demo | Supervisor | Team A (owns the sample case INV-0001) |
| detective.a@omnis.demo | Investigator | Team A |
| analyst.a@omnis.demo | Analyst | Team A |
| detective.b@omnis.demo | Investigator | Team B (owns INV-0002, which shares a domain with INV-0001) |
| supervisor.b@omnis.demo | Supervisor | Team B |
| auditor@omnis.demo | Auditor | — |
| citizen@omnis.demo | Citizen | — (the reporter of two sample incidents) |

To load the sample, sign in as `supervisor.a@omnis.demo` and use the Academy's last chapter or Settings → Load sample. Try `detective.b@omnis.demo` to see the restricted view and the access-request flow.

### Real deployments
1. **Turn demo accounts off:** set `OMNIS_DEMO_ACCOUNTS=0` and restart. Existing demo accounts are suspended and disappear from the login pages.
2. **Create your first administrator:**
   ```powershell
   cd backend
   .\.venv\Scripts\Activate.ps1      # macOS/Linux: source .venv/bin/activate
   python -m app.cli create-admin --email you@agency.gov.in --name "Your Name"
   ```
   You are prompted for the password (it never goes on the command line). At first sign-in you will scan a QR code with your authenticator app.
3. Behind HTTPS set `OMNIS_COOKIE_SECURE=1`. Set `OMNIS_SIGNING_KEY` to a long random value so prosecution packages stay verifiable if the data folder is rebuilt (otherwise a key is generated in `data/.signing_key`).
4. Email codes for citizens: no email service is configured, so the code is printed in the server window (and shown on screen while demo accounts are on). To send real emails, add your mail sender in `otp_request()` in `backend/app/api/auth_routes.py`.

**Not included:** single sign-on (OIDC) was left out to avoid new dependencies. It can be added as another route in `auth_routes.py` that exchanges an OIDC code for the user's verified email and then calls the existing `create_session()`.

## Sample investigation (synthetic)
"Load Sample Investigation" runs **ten fictional incidents through the real pipeline under a simulated clock**. The incidents are: English, Hindi and Hinglish SMS; three emails; an OCR'd fake-notification screenshot; a QR poster decoded with OpenCV; and a PDF whose metadata contradicts the reporter. Among them are a genuine registrar notice and two unrelated scams. All organisations and domains are fictional and use the reserved `.example` TLD. Analyst decisions in the sample are scripted and labelled. **Reset Demo Data** removes only synthetic records.

## AI configuration (optional)
OMNIS works fully offline with deterministic engines. To enable AI interpretations and free-form assistant answers, set `OMNIS_LLM_PROVIDER=anthropic|openai` and `OMNIS_LLM_API_KEY` (see `.env.example`). The AI never creates indicators, relationships or scores. Its outputs are schema-validated, and answers that cite identifiers not in the record are discarded.

## Safety
OMNIS is defensive. It never executes uploads, opens or resolves URLs, scans, probes or attacks anything. Its protections are:
- Uploads are checked by magic bytes and size limits. Images are re-encoded to strip metadata, and PDF active content is flagged but never run.
- File storage is guarded against path traversal, and React escaping plus a strict CSP protect against XSS.
- A custom-header check provides CSRF protection, and requests are rate-limited.
- Prompt-injection-aware LLM wrapping.
- Personal data is masked before storage; phone numbers and free-mail addresses are kept only as salted hashes.
- Accounts with scrypt-hashed passwords, mandatory TOTP two-factor for officials, lockout, 8-hour server-side sessions in HttpOnly SameSite cookies, and need-to-know filtering of every response.
- Chain of custody: every evidence ingest, view, download and export is logged; downloads re-hash the file. Prosecution packages are HMAC-signed and can be verified at `POST /api/packages/verify`.
- Security-relevant actions (sign-ins, failures, lockouts, approvals, access decisions, exports) go to the audit log with the real user and IP.

See **docs/ARCHITECTURE.md** for the design and **docs/API.md** for the API (OpenAPI at `/api/docs`).

## Known limitations
- Confidence levels are formula-based ordinal indicators, **not calibrated probabilities**.
- No URL reputation or passive-DNS lookups are made. The only outbound lookup is an explicit, button-triggered RDAP query to the public domain registry (rdap.org) — never to the suspicious site. It could not be tested live in the build environment (no internet); tests use a stub.
- Abuse reports are drafted, never sent.
- Semantic similarity uses TF-IDF with generic-phrase down-weighting. Cross-language links rely on language-independent DNA (intent), not translation.
- The LLM integration code is included but could not be exercised against a live provider in the build environment, which had no internet access. The tests cover the fallback and the answer-rejection logic.
