# OMNIS X API reference

Interactive docs: run the app and open **http://localhost:8000/api/docs**. Full schema: [`openapi.json`](openapi.json).

All `POST`/`PUT`/`PATCH`/`DELETE` requests must send the header `X-OMNIS-Client: web` (CSRF protection).
Authentication: sign in with `POST /api/auth/login` (`{email, password, portal: "official"|"citizen"}`); officials then complete `POST /api/auth/mfa`. The server sets an HttpOnly `omnis_session` cookie. Scripts may instead send `Authorization: Bearer <session token>`. Every response is filtered by the caller's role and case access; cross-case items return `403` with `{"restricted": true, "investigation_id", "team"}`.

121 endpoints.

| Method | Path | Summary |
|---|---|---|
| GET | `/api/access-requests` | List Access Requests |
| POST | `/api/access-requests` | Create Access Request |
| POST | `/api/access-requests/{rid}/decide` | Decide Access Request |
| GET | `/api/admin/audit` | Audit Log |
| POST | `/api/admin/orgs` | Create Org |
| POST | `/api/admin/teams` | Create Team |
| GET | `/api/admin/users` | List Users |
| POST | `/api/admin/users` | Create User |
| PATCH | `/api/admin/users/{uid}` | Patch User |
| POST | `/api/admin/users/{uid}/reset-mfa` | Reset Mfa |
| POST | `/api/admin/users/{uid}/reset-password` | Reset Password |
| GET | `/api/analytics` | Get Analytics |
| POST | `/api/assistant` | Ask |
| GET | `/api/audit` | Audit |
| GET | `/api/auth/demo-accounts` | Demo Accounts |
| POST | `/api/auth/login` | Login |
| POST | `/api/auth/logout` | Logout |
| GET | `/api/auth/me` | Me |
| POST | `/api/auth/mfa` | Mfa Verify |
| GET | `/api/auth/mfa/qr` | Mfa Qr |
| POST | `/api/auth/otp/request` | Otp Request |
| POST | `/api/auth/otp/verify` | Otp Verify |
| POST | `/api/auth/password` | Change Password |
| POST | `/api/auth/register` | Register Citizen |
| POST | `/api/auth/register-official` | Register Official |
| GET | `/api/auth/sessions` | My Sessions |
| POST | `/api/auth/sessions/{sid}/revoke` | Revoke Session |
| GET | `/api/coincidence` | Coincidence Pair |
| GET | `/api/coincidence/candidates` | Coincidence Candidates |
| POST | `/api/community` | Community Submit |
| GET | `/api/community` | Community List |
| GET | `/api/community/aggregate` | Community Aggregate |
| POST | `/api/community/preview` | Community Preview |
| POST | `/api/community/{rid}/delete` | Community Delete |
| POST | `/api/community/{rid}/moderate` | Community Moderate |
| POST | `/api/community/{rid}/promote` | Community Promote |
| GET | `/api/contradictions` | List Contradictions |
| GET | `/api/contradictions/network` | Contradiction Network |
| POST | `/api/data/delete-all` | Data Delete All |
| GET | `/api/data/export` | Data Export |
| POST | `/api/demo/load` | Demo Load |
| POST | `/api/demo/reset` | Demo Reset |
| GET | `/api/dna-compare` | Dna Compare |
| GET | `/api/dna-matrix` | Dna Matrix |
| GET | `/api/dna/{inc_id}` | Get Dna |
| POST | `/api/doppelganger` | Doppel |
| GET | `/api/evidence` | List Evidence |
| POST | `/api/evidence-requests` | Create Request |
| GET | `/api/evidence-requests` | List Requests |
| POST | `/api/evidence-requests/{rid}/close` | Close Request |
| POST | `/api/evidence-requests/{rid}/messages` | Official Message |
| GET | `/api/evidence/{ev_id}` | Get Evidence |
| GET | `/api/evidence/{ev_id}/file` | Evidence File |
| GET | `/api/gaps` | List Gaps |
| GET | `/api/gaps/dashboard` | Gaps Dashboard |
| GET | `/api/graph` | Get Graph |
| GET | `/api/hypotheses` | List Hypotheses |
| GET | `/api/hypotheses/{hid}` | Get Hypothesis |
| POST | `/api/impact` | Impact Sim |
| GET | `/api/incidents` | List Incidents |
| GET | `/api/incidents/{inc_id}` | Get Incident |
| PATCH | `/api/incidents/{inc_id}` | Patch Incident |
| DELETE | `/api/incidents/{inc_id}` | Delete Incident |
| GET | `/api/incidents/{inc_id}/abuse-draft` | Abuse Draft |
| GET | `/api/incidents/{inc_id}/custody` | Incident Custody |
| POST | `/api/incidents/{inc_id}/evidence` | Add Evidence |
| POST | `/api/intake/commit` | Intake Commit |
| POST | `/api/intake/preview-mask` | Intake Preview Mask |
| POST | `/api/intake/stage` | Intake Stage |
| GET | `/api/investigations` | List Investigations |
| POST | `/api/investigations` | Create Investigation |
| GET | `/api/investigations/{inv_id}` | Get Investigation |
| PATCH | `/api/investigations/{inv_id}` | Patch Investigation |
| POST | `/api/investigations/{inv_id}/assignments` | Add Assignment |
| DELETE | `/api/investigations/{inv_id}/assignments/{aid}` | Remove Assignment |
| GET | `/api/investigations/{inv_id}/case` | Case Meta |
| PATCH | `/api/investigations/{inv_id}/case` | Patch Case |
| GET | `/api/investigations/{inv_id}/package` | Prosecution Package |
| POST | `/api/investigations/{inv_id}/share` | Share Case |
| DELETE | `/api/investigations/{inv_id}/share/{sid}` | Unshare Case |
| GET | `/api/investigations/{inv_id}/stix` | Stix Export |
| GET | `/api/investigations/{inv_id}/uncertainty` | Investigation Uncertainty |
| GET | `/api/mutation` | Mutation Track |
| GET | `/api/my/reports` | My Reports |
| GET | `/api/my/requests` | My Requests |
| POST | `/api/my/requests/{rid}/reply` | Citizen Reply |
| GET | `/api/notifications` | Notifications |
| POST | `/api/notifications/read` | Notifications Read |
| GET | `/api/officials` | List Officials |
| GET | `/api/orgs` | List Orgs |
| GET | `/api/overview` | Overview |
| POST | `/api/packages/verify` | Verify Package |
| POST | `/api/playground/analyze` | Playground Analyze |
| POST | `/api/playground/compare` | Playground Compare |
| POST | `/api/rdap` | Rdap Lookup |
| GET | `/api/references` | List References |
| POST | `/api/references` | Create Reference |
| PUT | `/api/references/{rid}` | Update Reference |
| DELETE | `/api/references/{rid}` | Delete Reference |
| GET | `/api/relationships` | List Relationships |
| GET | `/api/relationships/{rel_id}` | Get Relationship |
| GET | `/api/replay/{inv_id}` | Replay |
| GET | `/api/reports` | List Reports |
| POST | `/api/reports` | Create Report |
| GET | `/api/reports/{rid}` | Get Report |
| GET | `/api/reports/{rid}/html` | Report Html |
| GET | `/api/reports/{rid}/json` | Report Json |
| GET | `/api/reports/{rid}/pdf` | Report Pdf |
| POST | `/api/reviews` | Post Review |
| GET | `/api/reviews` | List Reviews |
| GET | `/api/safety-guidance` | Safety Guidance |
| GET | `/api/search` | Search |
| GET | `/api/settings` | Get Settings |
| PATCH | `/api/settings` | Patch Settings |
| GET | `/api/system/status` | System Status |
| GET | `/api/timeline` | Timeline |
| GET | `/api/timeline/snapshot` | Timeline Snapshot |
| GET | `/api/triage` | Triage Queue |
| GET | `/api/watches` | My Watches |
| POST | `/api/watches` | Add Watch |
| DELETE | `/api/watches/{wid}` | Del Watch |
