# DATA-BACKUP-02-DIAG — production restore diagnostics

Owner authorization: `DATA-BACKUP-02 DIAG approve`. Related [issue #2](https://github.com/avrcan-stacks/data/issues/2).

Baseline: `f8049ecd0dd045872ba4edff8856201902a863ba`.
Diagnostic implementation: `a011df4a35a3d36b46c17322da549722c4724661`.
Worktree: `/tmp/data-backup-restore-evidence`, branch `fix/data-backup-restore-evidence`.

This report records one manual diagnostic recovery invocation. The original strict comparison remains authoritative. No production correction is implemented or installed.

## Authorization and prerequisites

The successful production receipt matched every authorized pin before recovery:

| Field | Verified value |
| --- | --- |
| Archive | `data-daily-20261205T180605Z` |
| Archive ID | `304c8834db892803588bfe276a33fb079f46594e170ba2b8aec4b7a0b435ff4c` |
| Repository | `ssh://storagebox/./backups/postgres/repository` |
| Repository ID | `0d89819fb0aa07c6adc1583c0f0696955391535a536b6645141b9bc10ce1b86b` |
| Manifest SHA256 | `a0b904ba568025e443ddfc9fd22a353dbf90b714888bad529d27a2d7e1c859a7` |
| Expected connectable database count | 39 |

Borg executable and Python module both reported `1.2.0`. Retention settings were both `disabled`. All four automatic timers were disabled and inactive. No backup/integrity/restore/monitor service was running; the original restore service retained its failed state with PID 0. No pre-existing running disposable recovery target was present. The runner acquired `/run/lock/data-backup.lock` non-blockingly and held it across recovery and preservation checks.

The runner used dedicated private state `/tmp/data-backup-02-diag-20261205/state` and scratch `/tmp/data-backup-02-diag-20261205/scratch`, without writing canonical receipts or service status records. The one-use `RUN_STARTED` marker prevents reuse of this run directory. The process has a six-hour alarm; its in-target diagnostic observation window is bounded to ten minutes and can finish early without another restore.

The enforced reserve was `85899345920` bytes (80 GiB), plus the baseline capacity margin. Combined planned extraction and largest-cluster recovery demand passed the baseline capacity checks. PostgreSQL targets retained network mode none, no published ports, scheduler restrictions, approved tablespace remapping, strict `pg_restore --exit-on-error`, managed scratch and teardown.

Approved local image IDs were verified without pulling:

| Instance | Image ID |
| --- | --- |
| postgres / 19 | `sha256:9762c76df6c6c2e60292d9e47efe1008a142def55691a8337bbfe0e3a1bd6a65` |
| postgis / 16 | `sha256:33e372cc42ccaa91156d5072e48836abb2e532063dfdc79aa30e17df333a3bf0` |
| immich-db / 18 | `sha256:f03c22cfc33cb739d7f8e05b3723b5011ee6b69bf7b3243905ddd0632938e6e3` |

## Implementation review and local validation

Exact Python inequality remains the acceptance gate. Diagnostics analyze a mismatch after that gate; neither reordered lists nor normalized session probes authorize a pass. The optional observer executes before target teardown, and observer exceptions cannot replace the original strict failure. The runner validates the extracted connectable database count before restoring any cluster.

Diagnostics emit fixed category/field labels, difference counts, identifier tokens and explicitly permitted instance/database/session context. They emit no row values, SQL definitions, ACL entries, sample/cron digests, credentials or password hashes. Subprocess output is captured or suppressed; the runner never prints raw exception values or tracebacks. Private preservation snapshots contain code/receipt file fingerprints and selected service metadata, and are not committed.

- Complete unit suite: **87 tests passed in 14.933 seconds**, including all prior 82 tests.
- Five added runner tests cover observer failure isolation, no observer on equality, separate UTC probes and value-free output, pin-mismatch abort before recovery, and single-use run directory protection.
- Synthetic PostgreSQL 16 observer fixture passed: a database timezone override produced a sample-digest-only mismatch; UTC-only and capture-normalized probes matched captured synthetic evidence; the original failure remained recorded; its disposable target was removed.
- Python compilation and `git diff --check` passed.
- Full encrypted synthetic 16/18/19 recovery matrix and remote GitHub CI were not rerun in this task.

## Diagnostic result

**PRODUCTION ROOT CAUSE CONFIRMED — CORRECTION PROPOSED**

This conclusion applies to the **first stopping comparison** reproduced from the pinned archive. It is not a successful 39-database recovery result. No second diagnostic restore was performed.

The single invocation ran on the existing production execution host (hostname `Ubuntu-2204-jammy-amd64-base`) from **2026-12-05 18:49:20 UTC to 18:55:41 UTC**. The first-mismatch record was complete at 18:52:17 UTC. The process exited **1**, retaining the original strict failure: `restored schema, object ACLs and data differs from captured evidence`.

| Diagnostic field | Observed value |
| --- | --- |
| Instance | `postgres` |
| PostgreSQL major | 19 |
| Captured and restored server version number | `190000` / `190000` |
| Database | `autotramita_dev` |
| Evidence category | `objects` |
| Captured/restored object entry counts | 1675 / 1675 |
| Changed identities / positions | 9 / 9 |
| Missing / unexpected identities | 0 / 0 |
| Duplicate identities | 0 / 0 |
| Changed definition fields | Seven CHECK constraints |
| Changed ACL fields | One relation, one schema |
| Other database evidence fields | Equal, including bounded representative samples |

Safe object identifiers and follow-up results:

| Kind | Identifier token | Confirmed finding |
| --- | --- | --- |
| constraint | `5ba1557d31a065d11747` | One parenthesis pair absent after restore; parsed canonical expressions equal |
| constraint | `d9df8baff02ecc022b26` | One parenthesis pair absent after restore; parsed canonical expressions equal |
| constraint | `5ac2f0a891842eb9c760` | One parenthesis pair absent after restore; parsed canonical expressions equal |
| constraint | `454be4ca2a64aaf65e41` | One parenthesis pair absent after restore; parsed canonical expressions equal |
| constraint | `b7faad4abd05e5260aa3` | One parenthesis pair absent after restore; parsed canonical expressions equal |
| constraint | `49ef232015d40ec4a0d8` | One parenthesis pair absent after restore; parsed canonical expressions equal |
| constraint | `0d41cac4805bd8f21a4d` | One parenthesis pair absent after restore; parsed canonical expressions equal |
| relation | `59a1f9503c0d08c9be87` | Captured explicit owner-default ACL; restored NULL default ACL; owner equal |
| schema | `271b5c70f6f65468f316` | Captured explicit owner-default ACL; restored NULL default ACL; owner equal |

### Confirmed failure mechanism

The verifier compares storage/deparse representations that can change during a logical restore even where the inspected definitions and privileges remain equivalent.

For each of the seven CHECK constraints, the complete captured and restored definition texts differed only by deletion of one opening and one closing parenthesis. This was not assumed harmless merely because the changed characters were parentheses. In the **same disposable target**, the captured and restored CHECK expressions were independently parsed into transaction-local temporary views over the same restored relation. The complete `pg_get_viewdef` results compared equal in memory for all seven pairs. The non-inheritance suffix also matched for every pair. Creating those view definitions did not execute the CHECK expressions or scan table rows. Each transaction was rolled back, and the complete restored object evidence compared equal before and after the probes.

For the relation and schema, the captured ACL contained one entry, while the restored ACL was NULL. For each object, the captured ACL exactly equalled PostgreSQL's corresponding `acldefault` result for the captured owner resolved on the isolated target; the restored owner equalled the captured owner. Thus these two differences represent an explicit owner-default ACL versus the corresponding implicit default, rather than a demonstrated loss of privileges. No ACL entries, role names or grant strings were printed. PostgreSQL documents default ACL construction in [system information functions](https://www.postgresql.org/docs/19/functions-info.html) and NULL catalog ACLs in [privileges](https://www.postgresql.org/docs/19/ddl-priv.html).

Exact dictionary/list inequality therefore explains the original stopping failure: seven different deparsed strings and two different ACL storage representations. These nine differences remain failures under the unchanged verifier. The diagnostic probes did not rewrite evidence, repair the restored objects, skip comparisons or turn the run into a pass.

The reason the source catalogs originally acquired those particular representations was not investigated against live databases. No assertion is made about their historical creation or upgrade path. No backup corruption is demonstrated. Matching bounded samples and equivalent inspected definitions do not prove complete stored-row equivalence or complete recoverability.

### Timezone hypothesis

| Relevant setting | Baseline restored session | Capture-normalized session |
| --- | --- | --- |
| TimeZone | UTC | UTC |
| DateStyle | ISO, YMD | ISO, YMD |
| IntervalStyle | postgres | postgres |
| extra_float_digits | 1 | 1 |
| bytea_output | hex | hex |
| search_path | pg_catalog | pg_catalog |

Both the UTC-only probe and UTC-plus-ISO/YMD probe remained unequal to captured evidence with the **same nine object differences**. The original strict comparison failure is recorded separately from these probes. Timezone does **not** explain this first production mismatch, although the earlier synthetic timezone failure mechanism remains valid for regression coverage. The capture-normalized settings above were measured on the isolated restored target using the capture code's explicit normalization; they are not observations from a live source connection.

## Cleanup and production preservation

The runner resumed the original failure after the observation window was explicitly finished. It removed its disposable target and managed database scratch, then removed the extracted archive tree. Post-run checks established:

- `strict_result = failed`, `error_class = RecoveryError`, process exit 1.
- `scratch_empty = true`; the specific run-owned container ID was absent, including stopped containers.
- The shared lock could be reacquired and released after the runner exited.
- All **26 fingerprinted production code, Compose, canonical JSON receipt/status and installed unit files** were unchanged.
- Production containers had unchanged IDs, image IDs, start times, restart counts and running status.
- Installed `capture.py`, `evidence.py` and `recovery.py` also matched the supplied baseline exactly.
- All four timers remained disabled and inactive; service states/PIDs matched their pre-run values, including the original failed restore state. Both retention settings remained disabled.
- A post-run read-only Borg info check found the same pinned archive ID.

Production Compose SHA256 values were equal before and after:

| File | SHA256 |
| --- | --- |
| `/opt/stacks/data/docker-compose.yml` | `763e1a75563a5f66a1117c5273327652f5f06557b0a6bf671d8908d53e4b1995` |
| `/opt/stacks/data/docker-compose.local.yml` | `7d804b01b1e1fd751139e5fc751e231c1ec72152c2c54889794a7df77ebf4617` |

Only Borg info and the guarded **extract** READ path were used against the repository. There was no create, prune, delete, compact, repair, retention or manifest-writing operation. The original archive and all 13 historical archives were outside any mutation path. This task did not perform a fresh 13-archive reconciliation and does not claim that separate release gate passed.

Private, value-free audit records and generic probe sources remain under `/tmp/data-backup-02-diag-20261205`; extracted inventories, role dumps and database dumps were removed with scratch. No production inventory, dump, credentials or sensitive diagnostic artifact is committed. The initial local RCA remains a record of the preceding, more restricted investigation; this report supersedes its uncertainty about the first production mismatch.

## Recommended minimal correction — proposal only

Authorize a narrowly scoped, versioned correction to the evidence representation for these two proven mismatch classes, with exact comparison retained over the resulting semantic evidence:

1. Encode ACL meaning consistently for both capture and restore, including implicit owner defaults. Preserve object ownership, grantees, grantors, privilege sets and grant options. Distinguish an empty ACL from default privileges. Do not equate every NULL ACL with an empty list or ignore ACL differences.
2. Compare CHECK expressions using a reviewed canonical parsed representation that preserves operator precedence, casts, constants, identifiers and function/type resolution, together with all relevant constraint properties. Do not strip parentheses or whitespace indiscriminately, exclude CHECK constraints, or ignore definition changes. The temporary-view probes establish this incident's equivalence; they are not an approved runtime implementation strategy.

A schema/version marker and an explicit compatibility strategy for existing immutable archive evidence are required. The current archive must remain unchanged. Unsupported representations, parser failures, semantic changes, privilege changes and unexplained legacy evidence must continue to fail closed. No unconditional exclusions or automatic fallback pass are justified.

The diagnostic code and original strict verifier remain unchanged after the diagnostic implementation commit. **No final correction was implemented**, and nothing was installed into the production service path. Query-local UTC/ISO normalization may remain a separately reviewed hardening proposal, but it does not fix this incident.

## Required regression tests and release gates

Before accepting a correction:

- Reproduce explicit owner-default ACL versus NULL-default round trips synthetically for both schemas and relations. Also test empty/revoked ACLs, PUBLIC grants, changed owners, grantors, privileges and grant options; every actual privilege difference must fail.
- Reproduce CHECK round-trip parenthesis/deparse differences synthetically on PostgreSQL 19. Confirm canonical equivalence while retaining negative cases where grouping, operators, casts, constants, function/type identity or flags differ. Do not copy production definitions into fixtures.
- Test supported 16/18/19 evidence formats, immutable legacy archives, evidence version migration/rejection and parser-error behavior.
- Retain the current 87 tests, timezone override regressions, safe-output tests and observer failure isolation. Run the full synthetic encrypted Borg/PostgreSQL recovery matrix and required CI after implementation.
- Obtain separate authorization for a **second** pinned production-data diagnostic/acceptance restore. This run stopped at the first mismatch; later databases, historical PostGIS limitations, final database ACL checks and full monthly verification may still fail.
- Production installation, deployment, timer activation and retention activation each remain outside this authorization. Historical archive reconciliation, custody/security, notification and external monitoring gates are not cleared by this diagnostic.

The smallest justified next step is owner authorization to implement and review the two narrowly scoped evidence corrections on the isolated branch with synthetic regressions. Production code remains untouched until separately approved; another production-data restore requires fresh authorization.

## Command and evidence audit

The production-data invocation was exactly:

```text
/usr/bin/python3 -B data-backup/diagnose_restore.py --run-dir /tmp/data-backup-02-diag-20261205
```

It was launched once from the committed worktree. There was no retry. Local setup used read-only Git provenance/diff inspection, the complete prior RCA, selected configuration/receipt fields, selected systemd properties and image-ID checks. Synthetic validation commands were:

```text
python3 -m unittest discover -s data-backup/tests -v
python3 data-backup/tests/synthetic_evidence_session.py
python3 -m compileall -q data-backup
git diff --check
```

The final unit log is `/tmp/data-backup-02-diag-tests-final.log`: `Ran 87 tests in 14.933s`, `OK`. The implementation was committed locally before archive payload access. Docker/systemd/Git operations used sandbox escalation where required; none was rejected by automatic approval review.

Within the **same** paused diagnostic target, the following supplemental probes were reviewed and run from the private run directory. The first was rerun once with additional safe punctuation/default-ACL classification; neither invocation restored another database. No output contained source SQL, ACL entries, credentials or row values.

| Probe | Final source SHA256 | Purpose |
| --- | --- | --- |
| `inspect_mismatch.py` | `be2892f6ef094b5c161111e7ba88a49c5cf7b3bbf75d875a28c46d3dbccc639e` | In-memory object differences, whitelisted punctuation classes, ACL default equality booleans |
| `verify_semantics.py` | `467b1a893109862a7e2fc5f384f1ae4caff485b173a422e66c1a9ace16c7d495` | Rolled-back temporary-view parse comparisons, unchanged-object check, safe version numbers |

Private safe evidence files: `status.json`, `first-mismatch.json`, `category-analysis.json`, `constraint-semantics.json`, `preservation-before.json` and `preservation-after.json` under the dedicated state directory. Their contents are not bulk-copied to Git. Report tables contain only the authorized diagnostic metadata needed to substantiate the conclusion.

No new production backup, connection to live source databases, installed code change, production container restart, archive modification, timer activation, retention, push, PR, merge or deployment occurred. Work stops after this report's local commit.
