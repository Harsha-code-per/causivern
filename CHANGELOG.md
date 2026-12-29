# Changelog

## Unreleased

### Submission audit, 29 December 2026

- A zip whose headers understate its size can no longer inflate gigabytes into memory: entries are counted by what really decompresses. A 1.5 MB upload previously used 3 GB. Zips compressed with bzip2 or LZMA are refused, because they can do the same inside one read.
- Web pages refuse to be framed by other sites and send `nosniff` and a referrer policy.
- The README adds the system design, an end-to-end sequence diagram, security boundaries and current screenshots.

### Guards, 26 December 2026

- Each solved incident leaves a guard: a small check, run by code, that stops the same kind of failure next time. It is proven on the incident's own records or not shown (#134).
- A reviewer accepts the guard apart from the fix, and both exports record it (#134).
- The demo platform checks installed guards before each run, so breaking it the same way twice stops the second time (#134).
- A correct quote that spans two lines is no longer rejected (#134).
- A service account keeps its short name after masking, so a report can say which one lost access (#134).
- A second set of 19 incidents was written after the code was frozen, and run once. The right component was named in 17. The results page shows every guard and what it missed (#134).
- A guard is no longer lost because the model used a record's own id instead of its label (#134).
- When the free models stop before a guard is proven, the report says that, and does not say that none could be proven (#134).
- The ten example investigations are recorded again. One names a cause where it should not, and its page says so (#134).

### Level 2 fixes and review, 26 December 2026

- A separate step writes the fix after the cause is proven, with its reason, risks, validation and rollback (#114).
- Code compares every removed or unchanged line of a patch with the retrieved records. A patch that does not match goes back once, then is dropped (#115). A bare `@@` marker no longer counts as a missing line (#23).
- Every exported package shows the human decision: who, when, which revision and why (#116).
- The fix, its check and the decision are on one screen, and past decisions stay visible (#117).
- The fixes for the unseen incidents are scored by code, and difficult evidence has its own test set (#118, #119).
- Confidence goes down when a record contradicts the cause (#119).
- Ten investigations are recorded again on the final code (#23).

### Level 2 demo platform, 25 December 2026

- A small synthetic parcel pipeline in plain Python and SQLite can be reset, run, broken in four real ways or planned maintenance, and investigated from its packed export with one command each (#121).

### Level 1 submission, 24 December 2026

- Reasoning loop over free models: competing explanations, searches that could prove or refute them, and code that checks every quote. The playbooks remain as the offline fallback (#99).
- Any folder, zip or JSON export is accepted as an incident (#99).
- Nine recorded investigations with approval packages and reasoning traces in `docs/evidence` (#99).
- Public landing, demo and results pages, a dashboard, a folding sidebar and live investigation progress (#97, #101).
- Public pages wake the sleeping API host and show when it is ready (#101). The visitor's browser does the waking, because the host refuses it from the web server (#104).
- Anyone can create an account and investigate their own incident in a private workspace; zip files can be uploaded (#104).
- The landing page scrolls smoothly, and its opening text arrives as the hero fades; `/health` answers uptime monitors (#107).
- The hero scene finishes before its sentence appears, and the sentence plays in full over it instead of following the scroll (#107).
- The landing navbar no longer pops out while reading down, and leaves the hero without a dark bar (#107).
- Reports state the business impact and the links between systems when quoted records show them, and the models must say whether a cause is planned work (#109).
- Docker Compose runs the same API as the hosted site, with the live workspace (#95).

### Foundation

- Versioned contracts, read-only evidence tools, redaction, nine failure playbooks, human review, encrypted provider keys and the offline evaluation.
- Repository governance, architecture, delivery plan and contribution guidance.
