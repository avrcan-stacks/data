# DATA-BACKUP-02-CORR-01 — evidence representation correction

Owner authorization: **DATA-BACKUP-02 CORR approve**.
Repository: `avrcan-stacks/data`; related [issue #2](https://github.com/avrcan-stacks/data/issues/2).
Local implementation and verification date: 2026-12-05 UTC.

## Provenance and disposition

| Revision | Full SHA |
| --- | --- |
| Original baseline | `f8049ecd0dd045872ba4edff8856201902a863ba` |
| Diagnostic implementation | `a011df4a35a3d36b46c17322da549722c4724661` |
| Verified clean starting HEAD | `4c5181fdf863a8074dc26d4f41826e9a88a81cf2` |
| Correction implementation | `7a4f2111e05c98e2a024f4a93fda204c890609cc` |

Branch: `fix/data-backup-restore-evidence`.
Worktree: `/tmp/data-backup-restore-evidence`.
This report is committed separately after the implementation so its exact implementation SHA can be recorded without a self-referential commit identifier. The final report commit SHA is returned with completion.

**CORRECTION COMPLETE — PENDING INDEPENDENT REVIEW AND HOSTED CI**

This disposition concerns local implementation and synthetic verification only. It authorizes no release. Independent review, successful hosted CI, production installation approval and a separately authorized production-data recovery remain outstanding. No claim is made that the pinned 39-database archive is recoverable.

## Confirmed root cause and evidence limits

Read `data-backup/RESTORE-EVIDENCE-RCA.txt` and `docs/reports/DATA-BACKUP-02-DIAGNOSTIC-REPORT.md`. The latter supersedes the earlier RCA's uncertainty about the first production mismatch.

The already-recorded diagnostic run stopped on `postgres`, PostgreSQL 19, database `autotramita_dev`. Seven CHECK definitions had redundant-parenthesis representation differences. Two ACL differences, one schema and one relation, were explicit captured owner defaults versus restored NULL defaults, with equal owners. The diagnostic probes established these nine equivalences in that disposable target; the original strict comparison still failed. Timezone did not explain this failure. Later production databases were not successfully verified.

Those are findings from the existing diagnostic report, not new production observations. This implementation used sanitized synthetic fixtures only. Neither production SQL definitions nor ACL strings were copied into the fixtures or this report.

## Comparison design

Comparison policy identifier: `legacy-representation-v1` in `evidence_compare.py`. This versions the verifier's in-memory interpretation; it adds no field to captured evidence or manifests.

Exact equality remains the first path. For unequal database evidence, key sets, non-object categories, object counts, object order, identifiers and owners must still agree. Duplicate identities in unequal evidence, malformed shapes and unsupported versions cannot authorize normalization. Each changed object must pass its supported definition and ACL comparison independently. All unexplained differences go through the existing safe diagnostics and raise `RecoveryError`; mismatch observer failure still cannot replace the original failure.

### CHECK structure

The optional runtime parser is pinned to `pglast==8.9`, with its observed PostgreSQL parser version `(18, 6)` also checked. Tests require the dependency to be installed; a missing, mismatched or failed parser cannot accept a changed definition.

Both complete CHECK definitions are parsed as the constraint in one synthetic `ALTER TABLE ... ADD CONSTRAINT` statement. This statement is **only input to a local raw parser**, never executed against a database. Exactly one statement, one add-constraint command, a CHECK constraint and its expression are required. The implementation retains the complete statement tree, constraint attributes and an explicitly bounded expression-node vocabulary. Only parser source `location` offsets are removed. Statement byte length/offset metadata outside the statement tree is not compared.

Equal trees establish a narrow syntactic equivalence in the same relation/catalog context: redundant grouping can disappear while operator precedence, operators, constants, explicit casts and typemods, quoted identifiers, strings, function/type names, NULL tests, collations, validation/enforcement and inheritance attributes remain represented. Lists are not reordered. There is no algebraic rewriting, regular-expression parenthesis removal, row sampling proof, function execution, temporary view or catalog modification. Definitions over 64 KiB, subqueries, parameters, unknown nodes, malformed syntax, multiple commands/statements and unsupported majors remain exact-only.

The PG18 parser is deliberately limited to the implemented common expression subset, tested against real PostgreSQL 16/18/19 parsing and deparsing. This is not a complete PG19 grammar or a proof that different function bodies/types/operators are semantically interchangeable. Identical names still rely on the same restored catalog context, as the original exact-text comparison did.

Parser API reference: [pglast parser](https://pglast.readthedocs.io/en/latest/parser.html).

### ACL defaults and legacy ambiguity

Only the confirmed object classes are normalized: schemas and relation kinds `r`, `p`, `v`, `m`, `f`, `S`. Sequence defaults use PostgreSQL ACL type `s`; other supported relations use `r`; schemas use `n`. Other ACL object classes, column ACLs, default-ACL records, database ACLs and tablespace ACLs retain exact comparison. No ACL category is excluded from verification.

The accepted transition is a **nonempty explicit captured ACL to restored NULL evidence**, with equal kind, identity, owner and other fields. A read-only catalog query on the disposable restored target must find exactly one matching identity/subtype, verify the owner again, verify that its underlying catalog ACL **IS NULL**, and obtain its sorted `acldefault` entries. These entries must exactly equal the captured ACL strings. PostgreSQL supplies the version- and object-specific privilege set, avoiding a hardcoded table privilege list. The strings retain grantee, grantor, PUBLIC, individual privileges and grant-option markers. Any different owner, grantor, grantee, privilege, grant option, explicit revocation or column ACL remains a failure.

The query uses catalog-qualified resolution through `search_path=pg_catalog`, `BEGIN READ ONLY`, and fixed standard-conforming string-literal interpretation. Names are quoted as SQL literals, never interpolated as executable identifiers. Query errors and arbitrary subprocess/parser diagnostics are never forwarded as normalization output.

**Legacy limitation:** the existing `OBJECTS` aggregate emits JSON null for both a NULL ACL and an explicitly empty ACL. This information cannot be recovered from an immutable captured manifest. Therefore captured NULL versus restored explicit defaults is ambiguous and remains rejected. A restored empty ACL that also renders as JSON null is explicitly rejected by the catalog `IS NULL` guard when considering the new transition. Existing exact null-to-null acceptance retains the baseline evidence format's information limit; this correction does not invent source ACL information. Unsupported ACL representations remain exact-only.

PostgreSQL references: [acldefault and ACL functions](https://www.postgresql.org/docs/19/functions-info.html), [privileges and NULL ACL defaults](https://www.postgresql.org/docs/19/ddl-priv.html).

## Immutable archive compatibility

The verifier consumes the existing database evidence dictionary and five-field object rows. Capture SQL, inventory schema, manifests, archive identity verification, extraction, restore flags and scheduler guards are unchanged. Normalization is comparison-only and does not mutate either input. No migration or recapture is required for the proven explicit-default-to-NULL and CHECK representation classes. Unknown or ambiguous legacy differences cannot obtain an automatic pass.

The owner-provided pins remain documentary inputs, never accessed in this task:

| Field | Pin |
| --- | --- |
| Archive | `data-daily-20261205T180605Z` |
| Archive ID | `304c8834db892803588bfe276a33fb079f46594e170ba2b8aec4b7a0b435ff4c` |
| Manifest SHA256 | `a0b904ba568025e443ddfc9fd22a353dbf90b714888bad529d27a2d7e1c859a7` |
| Expected connectable database count | 39 |

No existing backup manifest or archive was read or rewritten. Disposable Borg fixtures created their own synthetic encrypted repositories; their intentional retention tests affect those repositories only.

## Changed files

| File | Change |
| --- | --- |
| `data-backup/evidence_compare.py` | Bounded CHECK tree and proven default-ACL comparison policy |
| `data-backup/recovery.py` | Apply that policy before unchanged strict mismatch diagnostics |
| `data-backup/requirements-compare.txt` | Pin structural parser dependency |
| `data-backup/tests/test_evidence_compare.py` | 37 new unit tests with positive and negative matrices |
| `data-backup/tests/synthetic_evidence_compare.py` | Real disposable PostgreSQL 16/18/19 comparison matrix |
| `.github/workflows/data-backup.yml` | Install parser in a system-site-packages venv; run new PostgreSQL matrix |
| `data-backup/README.md` | Dependency setup, policy and explicit compatibility limits |
| `docs/reports/DATA-BACKUP-02-CORRECTION-REPORT.md` | This sanitized report, subsequent documentation commit |

The CI venv preserves visibility of the distro Borg Python module and avoids installing packages into an externally managed system interpreter. Existing capture, diagnostic, encrypted recovery and Borg fixture sources remain unchanged.

## Authorization traceability

| Decision | Implementation / evidence |
| --- | --- |
| COR-01 | Supported CHECK parse trees accept redundant grouping; positive unit and real PostgreSQL matrices |
| COR-02 | PostgreSQL object-specific `acldefault` plus real restored catalog NULL proof |
| COR-03 | No regex/string removal of expression parentheses; only parser locations discarded |
| COR-04 | Exact ACL entries and catalog NULL guard; privilege/revocation/owner negatives fail |
| COR-05 | Existing `evidence_diff.py`, mismatch observer and value-free diagnostics preserved; all 87 prior tests pass |
| COR-06 | Legacy evidence rows consumed directly; synthetic dump/restore exercises both confirmed categories |
| COR-07 | Capture/manifests unchanged; no production archive access or rewriting |
| COR-08 | Real PostgreSQL 16, 18 and 19 matrices plus full encrypted recovery |
| COR-09 | Grouping, operator, constant, cast, identifier, literal, NULL, function, collation and attribute negatives |
| COR-10 | Owner, type, grantor/grantee, privilege, grant-option, PUBLIC, empty ACL and column negatives |
| COR-11 | Workflow extended and linted locally; independent review and hosted execution still pending |
| COR-12 | Local commits only; installation and production-data recovery not performed |

## Actual verification

Commands ran from `/tmp/data-backup-restore-evidence` unless an absolute path specifies otherwise. Logs under `/tmp` are local synthetic test logs and are not committed. All original 87 tests passed before implementation (`/tmp/data-backup-corr-baseline.log`, 13.684 s).

Parser environment was created under `/tmp/data-backup-corr-venv`; `pglast==8.9` was installed there. System site packages were enabled so its interpreter can import the preinstalled distro Borg 1.2.0 module. No package or production code was installed system-wide.

Final unit command:

```bash
/tmp/data-backup-corr-venv/bin/python -m unittest discover -s data-backup/tests -v
```

Actual output: **Ran 124 tests in 13.928s — OK**, no skips. This preserves all 87 existing tests and adds 37. Log: `/tmp/data-backup-corr-unit-final.log`. Unit matrices also test unsupported/malformed expressions, parser absence/version mismatch, identity/order/duplicate/shape failures, immutable inputs, unsafe SQL-name quoting, failed catalog queries, diagnostic privacy and the actual recovery comparison call site.

Real representation integration command:

```bash
/tmp/data-backup-corr-venv/bin/python -B data-backup/tests/synthetic_evidence_compare.py
```

| PostgreSQL | CHECK positives | Real parsed/deparsed CHECK negatives | ACL/owner/column negatives | Result |
| --- | ---: | ---: | ---: | --- |
| 16 | 8 | 14 | 9 | PASS |
| 18 | 8 | 15 | 9 | PASS |
| 19 | 8 | 15 | 9 | PASS |

PostgreSQL 16 lacks the newer NOT ENFORCED syntax, so that one live case is exercised on 18/19; the structural negative is also tested in the unit matrix. All three live versions create and dump/restore synthetic schema/table explicit defaults to true catalog NULLs. The CHECK fixture adds redundant grouping to deparsed definitions **in memory only**, preserving PostgreSQL-inserted casts and qualification. It checks comparison without mutating either input. Each version rejects PUBLIC grants, changed grantees, grant options, column/table grants, owner changes, and explicit schema/table privilege revocations; the empty-ACL ambiguity has a dedicated real catalog negative. Unit tests separately reject changed grantors and object types.

Logs: `/tmp/data-backup-corr-postgres-final.log` (final committed-code rerun), `/tmp/data-backup-corr-postgres.log` (earlier successful matrix). Each fixture removes its own target.

Complete encrypted recovery command (UID 65534, host Docker socket supplementary GID 999):

```bash
setpriv --reuid=65534 --regid=65534 --groups=999 \
  env USER=data-backup-ci LOGNAME=data-backup-ci HOME=/tmp \
  /tmp/data-backup-corr-venv/bin/python -B data-backup/tests/synthetic_recovery.py
```

PASS: **nine databases across PostgreSQL 16/18/19**, owners, role membership, ACLs, RLS/policies, PostGIS/vector data, remapped tablespaces, inactive cron and extension/schema/data evidence. Also PASS: UID 999 mode-0700 PGDATA/tablespace cleanup on success, failure, stopped container and SIGTERM; insufficient combined extraction/recovery reserve rejected before extraction; reserve violation during pg_restore cleaned staging and database scratch; manifest-fingerprint mismatch rejected. This is the unchanged complete encrypted recovery scenario, using a fresh synthetic repokey-blake2 Borg repository. Logs: `/tmp/data-backup-corr-recovery-final.log` (committed-code rerun), `/tmp/data-backup-corr-recovery.log` (earlier pass).

Additional preserved integration commands:

```bash
/tmp/data-backup-corr-venv/bin/python -B data-backup/tests/synthetic_postgres.py
/tmp/data-backup-corr-venv/bin/python -B data-backup/tests/synthetic_evidence_session.py
```

PASS: capture/selected database restore with one synthetic row on each of 16/18/19. PASS: existing PostgreSQL 16 timezone override still causes the strict sample-digest rejection, separate normalized diagnostic probes match, and target cleanup succeeds. This fixture does not install a timezone correction. Logs: `/tmp/data-backup-corr-capture.log`, `/tmp/data-backup-corr-session.log`.

Borg integration commands, executed separately with the pinned existing local images:

```bash
docker run --rm --pull=never --network=none --cap-drop=ALL \
  --security-opt=no-new-privileges --user 65534:65534 \
  --env USER=data-backup-ci --env LOGNAME=data-backup-ci --env HOME=/tmp \
  --mount type=bind,src=/tmp/data-backup-restore-evidence/data-backup,dst=/fixture,readonly,bind-recursive=disabled \
  data-backup-test-borg:1.2.0 /usr/bin/python3 -B \
  /fixture/tests/synthetic_borg.py --expected-version 1.2.0

docker run --rm --pull=never --network=none --cap-drop=ALL \
  --security-opt=no-new-privileges --user 65534:65534 \
  --env USER=data-backup-ci --env LOGNAME=data-backup-ci --env HOME=/tmp \
  --mount type=bind,src=/tmp/data-backup-restore-evidence/data-backup,dst=/fixture,readonly,bind-recursive=disabled \
  data-backup-test-borg:1.2.8 /usr/bin/python3 -B \
  /fixture/tests/synthetic_borg.py --expected-version 1.2.8
```

Both PASS: repokey-blake2 encryption, locked repository/archive identity, replacement rejection, extraction, 13 synthetic historical archives preserved and five managed synthetic archives removed. Logs: `/tmp/data-backup-corr-borg-1.2.0.log`, `/tmp/data-backup-corr-borg-1.2.8.log`.

Static commands:

```bash
/tmp/data-backup-corr-venv/bin/python -m compileall -q data-backup
bash -n data-backup/tests/systemd-ci.sh
git diff --check
systemd-analyze verify data-backup/systemd/*.service data-backup/systemd/*.timer

docker run --rm --pull=never --network=none --cap-drop=ALL \
  --security-opt=no-new-privileges \
  --mount type=bind,src=/tmp/data-backup-restore-evidence,dst=/src,readonly \
  koalaman/shellcheck:stable /src/data-backup/tests/systemd-ci.sh

docker run --rm --pull=never --network=none --cap-drop=ALL \
  --security-opt=no-new-privileges \
  --mount type=bind,src=/tmp/data-backup-restore-evidence,dst=/src,readonly \
  --workdir /src rhysd/actionlint:1.7.9 -shellcheck= .github/workflows/data-backup.yml
```

All exited 0. `systemd-analyze verify` emitted an unrelated installed snapd RestartMode warning and sandbox connection warnings; this is static verification, not a clean hosted runtime result. The guarded systemd runtime fixture was not run on this production host: it explicitly requires a fresh GitHub-hosted VM. It remains in hosted CI. No local systemd unit or timer was installed or activated.

### Setup and fixture failures corrected before final verification

The first dependency download was blocked by sandbox network access; the authorized escalated download succeeded. The first isolated venv hid the distro Borg module, causing one failure and three import/worker errors; enabling system site packages resolved them. The initial unprivileged recovery attempt lacked the real host Docker socket group and created no container; supplementary GID 999 fixed access. Early representation-fixture attempts used pre-deparse SQL (missing PostgreSQL-inserted casts), a non-JSON scalar query, and undeclared negative-case columns/functions. Those harness issues were fixed; the comparator did not gain broader equivalence rules to accommodate them. Final unit and integration results above supersede these failed attempts. Docker and Git metadata operations used approved sandbox escalations; no automatic approval rejection occurred.

## Production preservation and remaining gates

No production database connection, payload/manifest/archive access, backup, restore or dry-run occurred. No installed backup file, production Compose file, unit, timer, configuration, retention or notification setting was changed. No push, PR, merge or deployment occurred. All Docker mutations were fixture-owned containers with synthetic data or static check containers; recovery targets use the existing isolation protections. No production PGDATA was traversed.

Read-only preservation checks found the main checkout still at its original checkout state (`bc191c4`, existing Compose modifications and untracked `data-backup/`). Its Compose SHA256s match the previously recorded diagnostic report:

| File | SHA256 |
| --- | --- |
| `/opt/stacks/data/docker-compose.yml` | `763e1a75563a5f66a1117c5273327652f5f06557b0a6bf671d8908d53e4b1995` |
| `/opt/stacks/data/docker-compose.local.yml` | `7d804b01b1e1fd751139e5fc751e231c1ec72152c2c54889794a7df77ebf4617` |

Installed `/opt/stacks/data/data-backup/{capture,evidence,recovery}.py` each compare byte-for-byte equal to the original `f8049ecd...` baseline, consistent with the earlier preservation evidence. No new complete production service-state snapshot was taken; this report does not claim a new archive reconciliation or service-state audit. Filtered post-fixture container checks returned no matching synthetic/recovery containers.

Remaining gates and limits:

- Independent reviewer approval and successful hosted CI, including its disposable systemd runtime test, are required before release. Local Actionlint is not hosted execution.
- Production installation and any second pinned production-data recovery need separate owner authorization. These local synthetic passes do not clear those gates.
- Only the supported CHECK structure and schema/relation default-ACL transition are normalized. Missing parser support, other ACL object classes, reverse legacy NULL transitions and all other unexplained differences still fail.
- Existing evidence remains bounded: sampled rows are not complete database equivalence; legacy ACL null/empty information loss and uncaptured catalog attributes cannot be reconstructed.
- The first production mismatch is explained, but the remaining databases, historical extension states and final production checks are unverified. No timezone correction or speculative mismatch correction is included.

Stop after the local report commit and verification. No production action follows from this report.
