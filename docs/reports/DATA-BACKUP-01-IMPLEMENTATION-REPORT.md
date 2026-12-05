# DATA-BACKUP-01 implementation report

**HOLD — separate second-review evidence pending.**

The second remediation is implemented and tested locally at `5857495a9d08ee5321a9b8def83f0516823aec46`. The corrected verifier recovered all nine databases across PostgreSQL 16, 18 and 19 as UID 65534. All 48 discovered tests and both disposable encrypted Borg fixtures passed. The Borg 1.2.0 production version requirement stays in effect. Notification deduplication and bounded inventory-drift retries default to disabled pending approval of the proposed intervals. Both retention defaults are disabled.

The second correction report records the two reviewed hosted failures, the findings supplied in the remediation request, the verification commands and outstanding release gates. The separate second-review artifact was unavailable. The corrected SHA still requires independent review and its own hosted CI runs. [Second correction report](DATA-BACKUP-01-CORRECTION-02-REPORT.md)

The original implementation evidence below records the staged work packages. The first correction addressed seven findings on `ac97b81e5539b6a641004717fab329c01492b9ef` at local commit `7bd9992679c9f701a1435ec6454ecf19c7112362`. [First correction report](DATA-BACKUP-01-CORRECTION-REPORT.md)

Authorization and decision record: [avrcan-stacks/data Issue #2](https://github.com/avrcan-stacks/data/issues/2).

- Branch: `feature/data-backup-01`
- Verified baseline: `219a1a9547823e230516dedcbe91dc1035b7e974`
- Resumed WIP: `09813822abcba6941b211101b5872013aaca1889`
- Implementation SHA: `3f07023eaac7449f26cf36c0e9dd98de4f1644f4`. This report is committed separately so it can record the exact implementation SHA.

| Work package | Local commit | Status |
| --- | --- | --- |
| WP-01 Automated recovery verification | `c7b96439b5a15fe868419861ce71c1d32a9c13e1` | Implemented and exercised end to end using three compatible versions. |
| WP-02 Retention | `3f8253efa9d12b84617907ec9229aa55025d1810` | Implemented, disabled in production by default, and tested through actual disposable deletion and rollback. |
| WP-03 Monitoring and systemd | `9184481662e29dc438850b6b9e56ee3756829fb3` | Implemented. Static and application-level tests passed. Runtime manager validation is defined in hosted CI. |
| WP-04 Documentation and acceptance | `3f07023eaac7449f26cf36c0e9dd98de4f1644f4` | Runbook complete and final local commands passed. |

## Original implementation evidence

| Exact command | Observed result |
| --- | --- |
| `python3 -m unittest discover -s data-backup/tests -v` | 36 passed, 0 failed in 11.390 seconds, including the original 21 tests. |
| `python3 data-backup/tests/synthetic_postgres.py` | Three version-specific smoke checks passed on PostgreSQL 16, 18 and 19. |
| `python3 data-backup/tests/synthetic_recovery.py` | Passed one encrypted Borg end-to-end scenario spanning all three versions and nine restored databases. Borg integrity check, globals, membership grantors, database and object owners/ACLs, schemas, extension versions, mapped tablespaces and representative data passed. Stored cron job definitions were restored with scheduling disabled, and data still matched after allowing time for a fixture job to run if enabled. A changed receipt fingerprint failed as expected. |
| `systemd-analyze verify data-backup/systemd/*.service data-backup/systemd/*.timer` | Exit 0. Static verification emitted 260 sandbox connection denials and one warning in the host's snapd unit. No runtime manager validation claim. |
| `systemd-analyze calendar '*-*-* 03:00:00 UTC'`, `systemd-analyze calendar 'Sun *-*-* 05:00:00 UTC'`, `systemd-analyze calendar '*-*-01 07:00:00 UTC'` | Each parsed successfully and reported the intended UTC occurrences. |
| `bash -n data-backup/tests/systemd-ci.sh`, `python3 -m compileall -q data-backup`, `git diff --check` | Exit 0. |
| `systemctl --user show-environment` | Exit 1: `Failed to connect to bus: Operation not permitted`. The sandbox PID 1 was `codex-linux-san`. No local systemd service or timer was started. |
| `command -v shellcheck` | Exit 1. Hosted CI installs ShellCheck and validates the disposable Bash runner. |

The guarded prune used real deletion within an exclusive transaction on a disposable mixed Borg repository. Verification preserved all 13 synthetic historic names and IDs, confirmed all four retention tiers, rejected a different repository ID and invalid candidates, and rolled back an interrupted deletion. Local retention exercised the daily job's success path and kept three complete sets while preserving failed staging. A failed daily run never entered cleanup. Test email used synthetic executables or mocks.

Those original runs covered 36 unit and integration test cases and four Docker scenarios. The workflow added ShellCheck, static unit verification, an isolated systemd fixture for catch-up, lock retry and failure propagation, and the synthetic Docker recovery suite. Production-data recoverability and the Storage Box path have separate acceptance gates.

## Decision traceability

| Decision | Implementation | Test evidence and status | Remaining release gate |
| --- | --- | --- | --- |
| Q-01 Daily 03:00 UTC | `data-backup.timer` | Calendar verification and unit assertions passed. Implemented. | Review, hosted runtime and activation. |
| Q-02 PostgreSQL 19 databases | `capture.py`, `recovery.py` | Discovery and real 19 recovery passed. Implemented. | Confirm live database coverage. |
| Q-03 PostGIS 16 databases | `capture.py`, `recovery.py` | Discovery and real 16 recovery passed. Implemented. | Confirm live coverage and investigate any strict PostGIS errors. |
| Q-04 Immich PostgreSQL 18 databases | `capture.py`, `recovery.py` | Discovery and real 18 recovery passed. Implemented. | Confirm live coverage. Immich media is outside this database backup. |
| Q-05 Globals and privileges | `capture.py`, `evidence.py`, `recovery.py` | Roles, memberships, owners and database/schema/column ACL checks passed. Implemented. | Live isolated recovery. |
| Q-06 Production uptime | `capture.py`, `RUNBOOK.md` | Online logical capture only. Production checkout and services were untouched in implementation. Implemented. | Review first-backup performance. |
| Q-07 Existing Borg repository | `offsite.py`, `guarded_prune.py` | Exact-ID and version/encryption rejection tested. Implemented. | Validate actual repository ID, access and custody under separate authorization. |
| Q-08 zstd,3 | `offsite.py` | Real compressed create and readback passed. Implemented. | First authorized archive. |
| Q-09 Seven daily | `guarded_prune.py` | UTC tier and real prune tests passed. Implemented, disabled in production. | Separate retention activation. |
| Q-10 Four weekly | `guarded_prune.py` | Four week buckets validated. Implemented, disabled in production. | Separate retention activation. |
| Q-11 Twelve monthly | `guarded_prune.py` | Twelve month buckets validated. Implemented, disabled in production. | Separate retention activation. |
| Q-12 Three yearly | `guarded_prune.py` | Three year buckets validated. Implemented, disabled in production. | Separate retention activation. |
| Q-13 Keep 13 historical archives indefinitely | `guarded_prune.py`, `RUNBOOK.md` | All 13 synthetic IDs preserved by actual deletion and rollback. Missing/changed IDs stop deletion. Implemented. | Independently reconcile and approve the actual 13-name/ID inventory. |
| Q-14 Keep three successful local sets | `backup.py`, `retention.py` | Actual local deletion, failed-run guard, failed staging and unrelated directory preservation passed. Implemented, disabled by default. | Separately authorize the local option. |
| Q-15 SHA-256 every backup | `capture.py`, `offsite.py`, `recovery.py` | Stage tampering and receipt mismatch rejected. Full readback passed. Implemented. | First authorized archive. |
| Q-16 Weekly Borg verification | `integrity.py`, integrity service/timer | Real encrypted disposable integrity check passed. Schedule parsed. Implemented. | Hosted runtime and eventual separately authorized live check. |
| Q-17 Monthly isolated recovery | `recovery.py`, restore service/timer | Nine synthetic restores passed with tablespaces and cron isolation. Cleanup and error tests passed. Implemented. | Hosted runtime and separately authorized production-data recovery verification. |
| Q-18 Systemd timers | `data-backup/systemd/` | Static validation and calendar expressions passed locally. Implemented. | Hosted runtime and separate activation. |
| Q-19 Shared flock | `backup.py`, integrity, restore and retention entry points | Contention returns 75 before capture. Runtime retry fixture added. Implemented. | Hosted runtime. |
| Q-20 Journald | `backup.py`, `monitor.py`, systemd services | Structured CLI state/failure results tested. Implemented. | Confirm journal and alert ingestion on activation. |
| Q-21 Email failure notifications | `backup.py`, `monitor.py`, env example | Synthetic external transport submission and failed delivery reporting tested. Implemented. | Configure and confirm real recipient delivery. |
| Q-22 Persistent catch-up | systemd timers, `tests/systemd-ci.sh` | Static `Persistent=true` verified. Implemented. | Hosted missed-trigger runtime test. |
| Q-23 `data-daily-` prefix | `offsite.py`, `retention_plan.py` | Real archive naming, scope and malformed name tests passed. Implemented. | First authorized archive. |
| Q-24 Prune only eligible daily archives | `guarded_prune.py` | Scoped real deletion, unexpected ID rejection and rollback passed. Implemented, disabled in production. | Approve reviewed production inventory and separately authorize pruning. |
| Q-25 Passphrase rotation separate | `offsite.py`, `RUNBOOK.md` | Existing passcommand path configured. Tests used mock credentials only. Honored. | Resolve or explicitly accept past exposure and verify independent custody. |
| Q-26 WAL/PITR future phase | `README.md`, `RUNBOOK.md` | Logical pipeline verified. Boundary honored. | No PITR or bounded-RPO guarantee. |

## Limits and production preservation

Representative comparisons use deterministic prefixes of up to twelve ordinary user heaps per database, up to 16 rows per heap, plus catalog comparisons and a separate pg_cron job fingerprint where applicable. Evidence is not a full row-by-row or application certification. Catalog queries and each database dump use one exported snapshot per database. Cluster globals and databases span separate transactions. A daily backup targets approximately 24 hours under successful operation. Non-connectable databases other than the built-in `template0` fail the capture explicitly. No unsupported extension or failed strict restore is treated as an accepted recovery.

Production before and after read-only verification showed HEAD `bc191c45f0fbe06de1e4485b8ed6ebe30c1a185b`, `main...origin/main [behind 1]`, and the same two locally modified Compose files. Both SHA-256 hashes matched.

- `docker-compose.yml`: `763e1a75563a5f66a1117c5273327652f5f06557b0a6bf671d8908d53e4b1995`
- `docker-compose.local.yml`: `7d804b01b1e1fd751139e5fc751e231c1ec72152c2c54889794a7df77ebf4617`

Production release gates are review, green hosted CI, confirmed email delivery, independent recovery-key and passphrase custody, explicit resolution or acceptance of exposure risk, first authorized live backup and isolated restore, and separate production activation and retention approvals. The Storage Box lacks append-only protection, remains a single offsite repository, and was not accessed in this implementation. No production backup, restore, Borg operation, pruning, credential change, timer activation, push, PR, merge or deployment occurred.

## Changed paths from the verified baseline

- `.github/workflows/data-backup.yml`
- `data-backup/.gitignore`
- `data-backup/README.md`
- `data-backup/RUNBOOK.md`
- `data-backup/backup.py`
- `data-backup/capture.py`
- `data-backup/data-backup.env.example`
- `data-backup/evidence.py`
- `data-backup/guarded_prune.py`
- `data-backup/integrity.py`
- `data-backup/monitor.py`
- `data-backup/offsite.py`
- `data-backup/recovery.py`
- `data-backup/retention.py`
- `data-backup/retention_plan.py`
- `data-backup/systemd/data-backup-integrity.service`
- `data-backup/systemd/data-backup-integrity.timer`
- `data-backup/systemd/data-backup-monitor.service`
- `data-backup/systemd/data-backup-monitor.timer`
- `data-backup/systemd/data-backup-restore.service`
- `data-backup/systemd/data-backup-restore.timer`
- `data-backup/systemd/data-backup.service`
- `data-backup/systemd/data-backup.timer`
- `data-backup/tests/synthetic_postgres.py`
- `data-backup/tests/synthetic_recovery.py`
- `data-backup/tests/systemd-ci.sh`
- `data-backup/tests/test_capture.py`
- `data-backup/tests/test_execution.py`
- `data-backup/tests/test_guarded_prune.py`
- `data-backup/tests/test_integrity.py`
- `data-backup/tests/test_local_retention.py`
- `data-backup/tests/test_monitor.py`
- `data-backup/tests/test_notifications.py`
- `data-backup/tests/test_offsite.py`
- `data-backup/tests/test_recovery.py`
- `data-backup/tests/test_retention.py`
- `docs/reports/DATA-BACKUP-01-IMPLEMENTATION-REPORT.md`
