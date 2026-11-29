# User stories: Restaurant Vision

Personas: `docs/product/personas.md`. Each story follows the format "As a <persona>, I want <goal>, so that <benefit>", with acceptance criteria (AC), a priority (**Must / Should / Could**) and a status checked against the code:

- **Exists**: the page or feature named in "Where" does what the story asks.
- **Partial**: some of it exists; the gap is noted.
- **Gap**: not built.

"Before" is the status at the start of this round. "Now" is the status after it. Paths are relative to `web/apps/`.

Rules that apply to every story: every UI string exists in Hebrew (RTL, the default) and English; no metric is ever attributed to an employee; money figures are labelled as estimates.

## Summary

| | Exists | Partial | Gap | Total |
|---|---|---|---|---|
| Before this round | 30 | 8 | 11 | 49 |
| Now | 37 | 5 | 7 | 49 |

---

## 1. Avi, group / chain owner (OWN)

| ID | Story | Acceptance criteria | Pri | Before | Now | Where |
|---|---|---|---|---|---|---|
| OWN-01 | As a group owner, I want a first-run checklist, so that a new branch goes live without a call to support. | 1. Shows the steps: add branch, set average check, pair the edge device, run the setup wizard, invite staff, signage and staff notice.<br>2. Each step's status comes from real data (sites, settings, devices, config, users); the paper step is remembered when the templates are downloaded or marked as done.<br>3. Site-level steps show "n of N branches" and link to the first branch that still needs them.<br>4. It can be hidden and disappears when every step is done. | Must | Gap | **Exists** | `dashboard/src/components/OnboardingChecklist.tsx`, `lib/onboarding.ts`, on the Overview |
| OWN-02 | As a group owner, I want a "yesterday at a glance" card per branch, so that I know in 30 seconds which branch lost money. | 1. One row per branch, for yesterday in that branch's own time zone.<br>2. Guests, turnover per table, walk-aways, median time to first visit, revenue lost to walk-aways and won by faster turns (both marked as estimates).<br>3. Links to that day's shift report.<br>4. Branch figures only, no per-employee wording. | Must | Gap | **Exists** | `dashboard/src/components/MorningSummary.tsx` on the Overview; `ReportPage` reads `?date=` |
| OWN-03 | As a group owner, I want to compare branches over today, 7 days or 30 days, so that I can spot the weak one. | 1. Table of guests, seatings, dwell, turnover, response, queue wait, walk-aways and lost revenue per branch.<br>2. Period picker.<br>3. Each branch links to its analytics. | Must | Exists | Exists | `dashboard/src/pages/OverviewPage.tsx` (`CompareTable`) |
| OWN-04 | As a group owner, I want the ROI of each shift as estimates with their method, so that I can trust and defend the numbers. | 1. Lost revenue = walk-aways × party size × average check.<br>2. Response-time change against the first 7 days.<br>3. Extra covers counted only in hours with a queue.<br>4. Every figure carries an "estimate" badge and its method. | Must | Exists | Exists | `dashboard/src/pages/ReportPage.tsx` (`RoiSection`) |
| OWN-05 | As a group owner, I want to add a branch with its time zone, currency and average check, so that each branch reports in its own terms. | 1. ILS, USD, AUD.<br>2. Validation of name and average check.<br>3. Lands on the new branch's settings. | Must | Exists | Exists | `OverviewPage` (`NewSiteForm`) |
| OWN-06 | As a group owner, I want to invite managers and waiters with a role per branch, so that everyone sees only what they need. | 1. Owner (all branches), manager (one branch), waiter (alerts only).<br>2. Change role, remove user.<br>3. Managers cannot open user management. | Must | Exists | Exists | `dashboard/src/pages/UsersPage.tsx`, `lib/access.ts` |
| OWN-07 | As a group owner, I want the signage, staff notice, DPIA and DPA templates in Hebrew and English, so that I comply with Amendment 13 before go-live. | 1. Six templates, each in he and en, as PDF.<br>2. The privacy principles are listed on the page.<br>3. Downloads count toward the onboarding step. | Must | Exists | Exists | `dashboard/src/pages/CompliancePage.tsx` |
| OWN-08 | As a group owner, I want to be told when a branch's edge device goes offline, so that the data does not silently stop. | 1. Overview badge per branch (exists).<br>2. Push or email to the owner after N minutes offline (missing). | Should | Partial | Partial | `OverviewPage` (`SiteCard` badge). Missing: notification channel (backend) |
| OWN-09 | As a group owner, I want a weekly email digest per branch, so that I do not need to open the dashboard. | 1. Scheduled email with last week's KPIs and ROI.<br>2. Opt-in per owner. | Could | Gap | Gap | Needs a cloud scheduler and email sender |

## 2. Maya, independent chef-owner (CHEF)

| ID | Story | Acceptance criteria | Pri | Before | Now | Where |
|---|---|---|---|---|---|---|
| CHEF-01 | As a chef-owner, I want to see in shekels what walk-aways cost me yesterday and what faster turns won, so that I can tell if the subscription pays. | 1. Currency of the branch.<br>2. Shown on the first screen, not only inside the shift report.<br>3. Marked as an estimate. | Must | Partial | **Exists** | `MorningSummary` on the Overview (before: only `ReportPage`) |
| CHEF-02 | As a chef-owner, I want plain wording instead of "p50" and "response time", so that I understand the numbers without training. | 1. New screens use plain labels ("time to first visit (median)").<br>2. The comparison table and shift report still use the technical labels (missing). | Should | Partial | Partial | Plain wording in `MorningSummary` and the onboarding checklist; `CompareTable` and `ReportPage` not reworded |
| CHEF-03 | As a chef-owner, I want to know before paying whether my existing cameras see the tables, so that I do not buy something that cannot work. | 1. Coverage check lists uncovered tables with the reason.<br>2. Recommends a ceiling (fisheye) camera.<br>3. One-click fix when a table is drawn on another camera. | Must | Exists | Exists | `edge-ui/src/pages/setup/CoverageStep.tsx` |
| CHEF-04 | As a chef-owner, I want every empty screen to tell me the next step, so that I am never stuck on "no data". | 1. Overview with no branch offers "Add your first branch".<br>2. Live floor with no tables says whether to pair the device or run the setup wizard, and links the owner to pairing.<br>3. The onboarding checklist links each open step. | Must | Partial | **Exists** | `OverviewPage` empty state, `SiteLivePage` (`NoTablesState`), `OnboardingChecklist` |
| CHEF-05 | As a chef-owner, I want the dashboard to work on my phone, so that I can check it between services. | 1. Responsive shell with a drawer menu.<br>2. Live floor switches to a list on narrow screens. | Should | Exists | Exists | `shared/src/ui/AppShell.tsx`, `SiteLivePage` (list view) |

## 3. Roni, shift / floor manager (MGR)

| ID | Story | Acceptance criteria | Pri | Before | Now | Where |
|---|---|---|---|---|---|---|
| MGR-01 | As a shift manager, I want to land on my branch's live floor, so that I start where the action is. | 1. `/` redirects a manager to `/sites/<id>/live`.<br>2. Other branches and owner pages redirect back. | Must | Exists | Exists | `dashboard/src/lib/access.ts` (`landingFor`), `components/Guards.tsx` |
| MGR-02 | As a shift manager, I want a live floor plan coloured by table state with timers, so that I see which table waits. | 1. Free, seated, needs visit, needs clearing.<br>2. Guests and time in state per table.<br>3. Plan or list view. | Must | Exists | Exists | `dashboard/src/pages/SiteLivePage.tsx`, `components/FloorPlan.tsx` |
| MGR-03 | As a shift manager, I want to see open alerts and press "On it", so that I can hand a table to someone. | 1. Alerts by age.<br>2. Acknowledge is anonymous. | Must | Exists | Exists | `components/LivePanels.tsx` (`AlertsPanel`) |
| MGR-04 | As a shift manager, I want to tune the alert thresholds, so that false alerts do not wear out the team. | 1. First visit, check-in, bussing and long-queue thresholds.<br>2. Validation. | Must | Exists | Exists | `SettingsPage` → Thresholds (`SettingsForms.tsx`) |
| MGR-05 | As a shift manager, I want a printable shift report for any date, so that I can report to the owner with numbers. | 1. Date picker, print button.<br>2. KPIs, ROI, occupancy by hour, per-table stats.<br>3. Deep link `?date=YYYY-MM-DD`. | Must | Exists | Exists | `dashboard/src/pages/ReportPage.tsx` (deep link added this round) |
| MGR-06 | As a shift manager, I want a staffing estimate per hour, so that I plan the peak with enough people. | 1. Weekday vs weekend.<br>2. Labelled as an estimate; no per-employee wording. | Should | Exists | Exists | `components/StaffingCard.tsx` on Analytics |
| MGR-07 | As a shift manager, I want the list of today's alerts, including resolved ones, so that I can review the shift. | 1. API supports `status=all` (exists).<br>2. No UI lists resolved alerts (missing). | Could | Partial | Partial | `shared/src/api/hooks.ts` (`useAlerts`); no page |
| MGR-08 | As a shift manager, I want an empty live floor to tell me what is missing, so that I know whom to call. | 1. Manager copy: ask the owner or installer to pair and run the wizard.<br>2. Paired but no tables: open the setup wizard.<br>3. Owner gets a link to pairing. | Should | Gap | **Exists** | `SiteLivePage` (`NoTablesState`) |
| MGR-09 | As a shift manager, I want to flag an alert as wrong, so that the pilot team can fix the zones. | 1. "Wrong alert" action on an alert.<br>2. Stored for the accuracy review, not linked to a person. | Should | Gap | Gap | Needs a cloud endpoint and model |

## 4. Noa, waiter (WTR)

| ID | Story | Acceptance criteria | Pri | Before | Now | Where |
|---|---|---|---|---|---|---|
| WTR-01 | As a waiter, I want a short "what this app measures and what it never does" on first use, so that I trust it is not watching me. | 1. Shown once per phone, before the first alerts screen, focused for screen readers.<br>2. Lists what is measured (tables, first-visit wait, queue, anonymous "On it") and what never happens (faces, recording, per-person figures, evaluation).<br>3. "Got it" is remembered; it can be read again from Settings.<br>4. Hebrew and English. | Must | Partial | **Exists** | `waiter/src/components/PrivacyExplainer.tsx`, `pages/PrivacyPage.tsx`, gate in `App.tsx`, link in Settings (before: one line under the alerts) |
| WTR-02 | As a waiter, I want open alerts sorted by age with a big "On it" button, so that I can act with one hand. | 1. Oldest first, urgent highlighted.<br>2. Tap target ≥ 44 px. | Must | Exists | Exists | `waiter/src/pages/AlertsPage.tsx`, `components/AlertCard.tsx` |
| WTR-03 | As a waiter, I want a chime and a vibration for new alerts, so that I notice them with my hands full. | 1. Sound and vibration toggles.<br>2. Test button. | Must | Exists | Exists | `waiter/src/lib/sound.ts`, `SettingsPage` |
| WTR-04 | As a waiter, I want notifications when the app is closed, so that I do not need to keep it open. | 1. Web Push with the table number.<br>2. Clear message when blocked or unsupported (iPhone). | Must | Exists | Exists | `waiter/src/lib/push.ts`, `sw.ts`, `SettingsPage` |
| WTR-05 | As a waiter, I want alerts to keep working when the internet drops, so that service does not stop. | 1. Banner after 10 s offline with the edge's LAN link.<br>2. Local alerts page on the edge. | Must | Exists | Exists | `waiter/src/components/OfflineBanner.tsx`, `edge-ui/src/pages/LocalAlertsPage.tsx` |
| WTR-06 | As a waiter, I want to see that a colleague is already on a table, so that two of us do not go. | 1. "Someone is on it" section.<br>2. No name shown. | Should | Exists | Exists | `AlertsPage` (taken list) |
| WTR-07 | As a waiter, I want the app in Hebrew or English, so that I can use my language. | 1. Switcher in the header.<br>2. RTL in Hebrew. | Must | Exists | Exists | `shared/src/ui/LanguageSwitcher.tsx` |

## 5. Tamar, host / hostess (HOST)

| ID | Story | Acceptance criteria | Pri | Before | Now | Where |
|---|---|---|---|---|---|---|
| HOST-01 | As a host, I want to see the entrance queue and how long people wait, so that I can manage the door. | 1. People waiting, longest wait.<br>2. Updates live. | Must | Exists | Exists | `waiter/src/pages/HostPage.tsx`, `dashboard/src/pages/HostPage.tsx` |
| HOST-02 | As a host, I want free tables and the next table expected to free, with a confidence, so that I quote an honest wait. | 1. Free tables by seats.<br>2. Predicted time and confidence; overdue tables flagged. | Must | Exists | Exists | `HostPage` (both apps), cloud `GET /sites/{id}/host` |
| HOST-03 | As a host, I want an alert when the queue gets long, so that the manager can react. | 1. `long_queue` alert by people or wait threshold. | Should | Exists | Exists | Alert kind `long_queue`; thresholds in Settings |
| HOST-04 | As a host, I want to see tonight's walk-aways at the door, so that I know when we are losing guests. | 1. Daily count exists in analytics and the report.<br>2. Not on the Host view (missing). | Could | Partial | Partial | `AnalyticsPage`; not in `HostPage` |
| HOST-05 | As a host, I want the quoted wait compared with the actual wait, so that my estimates improve. | 1. Needs the quoted wait from a waitlist (Ontopo) integration. | Could | Gap | Gap | Phase 2 integration |

## 6. Yossi, camera installer / integrator (INST)

| ID | Story | Acceptance criteria | Pri | Before | Now | Where |
|---|---|---|---|---|---|---|
| INST-01 | As an installer, I want the setup protected by a PIN on the LAN, so that guests on the Wi-Fi cannot change it. | 1. PIN set on first use, lockout after failures. | Must | Exists | Exists | `edge-ui/src/pages/setup/PinStep.tsx` |
| INST-02 | As an installer, I want to discover cameras and fill RTSP paths by brand, so that I connect Hikvision, Dahua and others quickly. | 1. Network discovery.<br>2. Brand templates, substream.<br>3. Credentials write-only. | Must | Exists | Exists | `edge-ui/src/pages/setup/CamerasStep.tsx`, `CameraForm.tsx`, `lib/rtsp.ts` |
| INST-03 | As an installer, I want table polygons suggested automatically, so that drawing takes minutes. | 1. Suggestions from the detector, accept, edit or reject. | Should | Exists | Exists | `edge-ui/src/pages/setup/TableSuggestions.tsx` |
| INST-04 | As an installer, I want a printable installation and coverage report, so that I can hand the owner a clear record of what was set up and what is missing. | 1. Branch, date, edge version, pairing state.<br>2. Every table with the camera that counts it, or the reason it is not counted; the coverage percentage and a go / go-with-gaps / needs-a-camera assessment (70% rule from the pilot checklist).<br>3. Cameras with state, entrance and staff zones, privacy masks, uniform calibration, a privacy statement and sign-off lines.<br>4. Print button; no camera images, addresses or credentials; setup PIN required. | Must | Gap | **Exists** | `edge-ui/src/pages/InstallReportPage.tsx` at `/install-report`, linked from the coverage step |
| INST-05 | As an installer, I want a coverage check that names uncovered tables and recommends a ceiling camera, so that I can quote the right fix. | 1. Reason per table, one-click fix, recommendation. | Must | Exists | Exists | `CoverageStep.tsx` |
| INST-06 | As an installer, I want a live view with blurred people and coloured tables, so that I can verify the setup during a walk-through. | 1. LAN-only MJPEG, PIN protected.<br>2. Nothing stored. | Should | Exists | Exists | `edge-ui/src/pages/LiveViewPage.tsx`, `setup/LiveStep.tsx` |
| INST-07 | As an installer, I want to pair the edge with the restaurant's cloud account or run it local-only, so that I do not need the owner's password. | 1. Pairing code from the owner.<br>2. Skip for local-only. | Must | Exists | Exists | `edge-ui/src/pages/setup/PairStep.tsx`, dashboard `DevicesTab` |
| INST-08 | As an installer, I want a partner account that lists my clients' installations and their health, so that I can offer a support contract. | 1. Partner role across orgs, read-only health. | Could | Gap | Gap | Needs a new role and cloud endpoints |

## 7. Sarah, US multi-unit operations director (US)

| ID | Story | Acceptance criteria | Pri | Before | Now | Where |
|---|---|---|---|---|---|---|
| US-01 | As a US ops director, I want USD, US time zones and English, so that the product fits my stores. | 1. Currency and time zone per branch.<br>2. English UI. | Must | Exists | Exists | `NewSiteForm`, `DetailsForm`, `lib/timezones.ts` |
| US-02 | As a US ops director, I want a before / after view of a pilot, so that I can show the COO the effect. | 1. Response baseline from the first 7 days (exists).<br>2. Side-by-side baseline and live weeks for walk-aways and turnover (missing). | Must | Partial | Partial | `RoiSection`; full comparison missing |
| US-03 | As a US ops director, I want to export reports to CSV, so that they go into my weekly deck. | 1. CSV of the comparison and shift report. | Should | Gap | Gap | Not built |
| US-04 | As a US ops director, I want Toast POS integration, so that covers and checks match the camera data. | 1. Check opened/closed per table. | Should | Gap | Gap | Phase 2 (`PosAdapter` interface only) |
| US-05 | As a US ops director, I want state-specific notices (NYC signage, CT/NY/DE monitoring notices), so that I do not need counsel for every store. | 1. English templates include the US variants. | Must | Exists | Exists | `docs/compliance/signage-en.md`, `staff-notice-en.md` Part 3, `CompliancePage` |
| US-06 | As a US ops director, I want a regional manager role over several stores, so that area managers see only their stores. | 1. Role with a subset of branches. | Should | Gap | Gap | Roles are owner (all) or manager (one); needs backend |

---

## Implemented in this round

| Story | What changed | Where | Tests |
|---|---|---|---|
| OWN-01 | First-run "Get started" checklist on the owner's overview, built from existing endpoints; compliance downloads tick the notices step; hide and "mark as done" are remembered per organization in this browser. | `dashboard/src/components/OnboardingChecklist.tsx`, `dashboard/src/lib/onboarding.ts`, `pages/OverviewPage.tsx`, `pages/CompliancePage.tsx` | `dashboard/src/__tests__/onboarding.test.tsx` |
| OWN-02, CHEF-01 | "Yesterday at a glance" card: per branch, in its own time zone, from the shift report endpoint; money as estimates; link to that day's report (`ReportPage` now honours `?date=`). | `dashboard/src/components/MorningSummary.tsx`, `lib/range.ts` (`yesterdayIn`), `pages/ReportPage.tsx` | `onboarding.test.tsx` |
| CHEF-04, MGR-08 | Empty states that name the next step: "Add your first branch" on the overview; on the live floor, role-aware copy and a "Pair the edge device" link for owners. | `pages/OverviewPage.tsx`, `pages/SiteLivePage.tsx` (`NoTablesState`) | `onboarding.test.tsx` |
| WTR-01 | Privacy explainer shown once per phone before the alerts, focused for screen readers, reachable again from Settings at `/privacy`. | `waiter/src/components/PrivacyExplainer.tsx`, `waiter/src/pages/PrivacyPage.tsx`, `waiter/src/App.tsx`, `waiter/src/lib/settings.ts` (`privacySeen`), `pages/SettingsPage.tsx` | `waiter/src/__tests__/privacy.test.tsx` |
| INST-04 | Printable installation and coverage report at `/install-report` (no app chrome), linked from the coverage step; the "why is this table not counted" logic moved to a shared helper. | `edge-ui/src/pages/InstallReportPage.tsx`, `edge-ui/src/lib/coverage.ts`, `edge-ui/src/App.tsx`, `pages/setup/CoverageStep.tsx` | `edge-ui/src/__tests__/installReport.test.tsx` |

No backend change was needed. Every new string is in `he.ts` and `en.ts` of its app (the key-parity tests cover them).

### Deferred

- **OWN-08, OWN-09, MGR-09, US-06, INST-08**: need new cloud endpoints, a scheduler, a notification channel or a new role. Out of scope for a web-only round.
- **US-02, US-03**: worth doing next. A before/after pilot view and CSV export can likely be composed from `metrics/summary` and `reports/compare`, but they need a product decision on the baseline window.
- **CHEF-02**: the plain-wording pass on `CompareTable` and `ReportPage` touches many existing strings and tests; the new screens already use plain wording.
- **HOST-04, HOST-05, MGR-07**: lower priority (Could).
