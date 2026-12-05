# DATA-BACKUP-03-CORR-02 — Recovery image CI remediation

## Hosted failure

The complete `recovery` job logs for the two hosted `ubuntu-24.04` runs show the same failure. The runner image was `20261129.29.1`. The original encrypted nine-database recovery completed before the image failure. The synthetic and both pinned Borg jobs passed. The mixed PostGIS recovery step was skipped after the Bookworm image build exited `100`. [Run 47577776265](https://github.com/avrcan-stacks/data/actions/runs/47577776265/job/145854969753) · [Run 47577785876](https://github.com/avrcan-stacks/data/actions/runs/47577785876/job/145854999846)

In both runs the Bookworm fixture came from the floating `postgres:16-bookworm` tag, resolved at the time to `sha256:cd0e9518bda5f2ea667ff84d22795d089720c883f288e215d97ce57437e8ef37`. Its live PGDG install picked PostGIS `3.7.0+dfsg-2.pgdg12+1`, `libgdal39` `3.13.3+dfsg-2.pgdg12+1` and `libsfcgal2` `2.3.0-1.pgdg12+1`. The recovery Dockerfile then selected PostGIS `3.6.2+dfsg-1.pgdg12+1`, which requires `libgdal32 (>= 2.4.0)` and `libsfcgal1 (>= 1.4.1)`. It searched only `bookworm-pgdg-archive/main`, which supplied the requested PostGIS package and lacked both Debian library candidates. The already-installed newer SONAMEs could not satisfy those dependencies. The legacy Bullseye build passed in both runs using the pinned legacy parent and its Debian and PGDG indexes. [PGDG archive](https://apt-archive.postgresql.org/) · [Debian libgdal32](https://packages.debian.org/bookworm/libgdal32) · [Debian libsfcgal1](https://packages.debian.org/bookworm/libsfcgal1)

## Corrective implementation

- Build 3.6.2 directly on the official PostgreSQL 16.13 Bookworm AMD64 manifest and copy VectorChord 1.1.1 from the TensorChord PG16 AMD64 manifest. Keep the approved Bullseye PostGIS parent for 3.4.3. The BuildKit script pulls those immutable inputs and reruns the package layers on every invocation.
- Both recipes allow the PGDG archive to supply only the named, exact PGDG packages. APT resolves native dependencies from the signed Debian snapshots dated `20261204T000000Z`. The Bookworm security snapshot uses `check-valid-until=no` for that fixed historical source. APT requires the signed `InRelease` metadata and verifies the indexed package hashes. The host CA is mounted as a build secret during the network step. [Debian Snapshot](https://snapshot.debian.org/) · [APT source authentication and freshness options](https://manpages.debian.org/bookworm/apt/sources.list.5.en.html)
- The hosted recovery job builds both candidates without cache. The existing PostgreSQL 16 capture, comparison and nine-database runner use the corrected 3.6.2 fixture. The mixed runner receives both immutable local IDs and verifies actual PostgreSQL and extension installs, prerequisites, required shared objects and the legacy routine contract before exercising the existing recovery and failure scenarios.

## Clean image builds and provenance

Both final recipes ran on a separate Linux/amd64 Docker Engine 29.10.1 daemon with a fresh `vfs` store under `/tmp`. Dependencies were rebuilt with `--pull --no-cache`. Builds reached only public package and registry sources. The temporary daemon ran with bridge and firewall changes disabled. BuildKit used the host network for package retrieval on this daemon. All runtime fixtures used `--network=none` and created their own data.

| Input | Registry manifest SHA-256 |
| --- | --- |
| `postgis/postgis`, Bullseye AMD64 | `44126d872ac91993766c341e369c539e8196614321765d36a6f1bab0419a5fa5` |
| `postgres:16.13-bookworm`, AMD64 | `57c55aefb81a937d21171b7c2266264b5552cb1a4f90459bbdfc417a36883a4d` |
| `ghcr.io/tensorchord/vchord-postgres:pg16-v1.1.1`, AMD64 | `5abd2ad6fa35befa780fbfbea26e649be96a53c7992e0a7f1b90c83330773206` |

| Output | Local Docker image ID | Verified OCI export manifest |
| --- | --- | --- |
| PostGIS 3.4.3, Debian 11 Bullseye, Linux/amd64 | `sha256:a82a0589a6c584a81bd58826eda07ed9aa5cb7c6560be8c8d5ca4ef50e219bbe` | `sha256:6a474e3ed4e30f2d9a53c5f27c39e9814a1c6ceedf73c58fcebec747b36edc3c` |
| PostGIS 3.6.2, Debian 12 Bookworm, Linux/amd64 | `sha256:3d884904f30abcfb107b57d604232bbe26e24fc333daf4216276231e82947199` | `sha256:b6be08aa78c0658de8a647eefb8d5f923aa80060049e4777c5df578cf0046723` |

`docker image inspect` confirmed the IDs and platform. Each export manifest matched its digest and referenced the inspected image config ID. The local tar export SHA-256 values were `7a1bdf38f4d2b9e4a7e8a31b0bc9b10b8ed75748340acf6a14116c207f7fe40d` for 3.4.3 and `66236f6a16e6a7819b4626d6d4a43e2e596496f14d8c2861600bb4b1e9dbc1de` for 3.6.2. The PGDG signing key in both images had fingerprint `B97B0AFCAA1A47F044F244A07FCC7D46ACCC4CF8`. The IDs describe the observed builds. Package selection and upstream image identity are pinned. A byte-identical rebuild across Docker versions or build timestamps was outside this verification.

| Installed component | Bullseye 3.4.3 | Bookworm 3.6.2 |
| --- | --- | --- |
| PostgreSQL server and client | `16.13-1.pgdg11+1` | `16.13-1.pgdg12+1` |
| PostGIS binary and SQL packages | `3.4.3+dfsg-2.pgdg110+1` | `3.6.2+dfsg-1.pgdg12+1` |
| `pg_cron` package and extension | `1.6.7-2.pgdg11+2`, SQL `1.6` | `1.6.7-2.pgdg12+1`, SQL `1.6` |
| `pgvector` package and extension | `0.8.2-1.pgdg11+1`, SQL `0.8.2` | `0.8.2-1.pgdg12+1`, SQL `0.8.2` |
| VectorChord | Unavailable in this compatibility image | SQL `1.1.1` from the pinned TensorChord artifacts |
| GDAL | `libgdal28` `3.2.2+dfsg-2+deb11u2` | `libgdal32` `3.6.2+dfsg-1+b2` |
| SFCGAL | `libsfcgal1` `1.3.9-2` | `libsfcgal1` `1.4.1-5` |
| GEOS | `libgeos-c1v5` `3.9.0-1` | `libgeos-c1v5` `3.11.1-1` |
| glibc | `2.31-13+deb11u11` | `2.36-9+deb12u13` |
| `libpq5` | `17.0-1.pgdg110+1` | `18.3-1.pgdg12+1` from the pinned PostgreSQL base |

APT fetched the Bullseye `libllvm16` pin `1:16.0.6-15~deb11u2` from the signed Debian snapshot. The final Bookworm build fetched `libgdal32` and `libsfcgal1` from `bookworm/main` in that snapshot. The subsequent local rebuild reused only content-addressed upstream base layers. Both package installation steps executed and fetched their signed indexes and dependency packages.

## Local verification

```bash
bash data-backup/recovery-images/build-postgis16.sh 3.4.3 data-backup-ci-postgis:3.4.3
bash data-backup/recovery-images/build-postgis16.sh 3.6.2 data-backup-ci-postgis:3.6.2
docker image tag data-backup-ci-postgis:3.6.2 postgis-local:16-bookworm-postgis3-cron-vchord1.1.1
python -B -m unittest discover -s data-backup/tests
python -B data-backup/tests/synthetic_evidence_compare.py
python -B data-backup/tests/synthetic_postgres.py
python -B data-backup/tests/synthetic_recovery.py
python -B data-backup/tests/synthetic_recovery_postgis.py \
  --legacy-image "$(docker image inspect --format '{{.Id}}' data-backup-ci-postgis:3.4.3)" \
  --modern-image "$(docker image inspect --format '{{.Id}}' data-backup-ci-postgis:3.6.2)"
shellcheck data-backup/tests/systemd-ci.sh data-backup/recovery-images/build-postgis16.sh
python -m compileall -q data-backup
systemd-analyze verify data-backup/systemd/*.service data-backup/systemd/*.timer
actionlint .github/workflows/data-backup.yml
git diff --check
```

The Python tests used the repository's pinned `pglast==8.9`. Both encrypted recovery runners and the Borg containers ran as UID 65534. The Borg packages and test arguments matched the hosted matrix.

| Check | Result |
| --- | --- |
| Complete Python unit suite | **156 passed**, zero failures or skips. |
| PostgreSQL 16, 18 and 19 capture/restore and comparison | Passed. The capture fixture restored one row per server. The comparison fixture accepted the established CHECK and default ACL equivalents and rejected the semantic and privilege differences. |
| Original encrypted recovery | Passed all nine databases. Verified roles, privileges, extensions, tablespaces, inactive cron, reserve rejection and cleanup after interruption. |
| Mixed PostGIS extension smoke and recovery | Passed both smoke checks, including fresh extension creation and declared dependencies, `ldd` resolution of PostGIS core, raster, SFCGAL, topology and auxiliary libraries, and the 15 required legacy routine members with all three conflicting signatures absent in the legacy image. Five strict synthetic databases passed. The missing-image scenario rejected both legacy databases and verified the remaining three. The wrong-image and changed-grant scenario kept two real strict restore failures and one ACL failure, verified the other two databases and propagated aggregate failure with cleanup. |
| Borg 1.2.0 and 1.2.8 | Both passed. Each checked repokey-BLAKE2, locked identity, replacement rejection, extraction, protection of 13 synthetic historical archives and removal of five eligible synthetic archives. |
| Static validation | ShellCheck, `bash -n`, Python compilation, `actionlint` 1.7.7, `systemd-analyze verify`, timer calendar parsing and `git diff --check` passed. The systemd static verifier emitted an unrelated host `snapd.service` warning. The disposable systemd runtime check is still scheduled in the hosted synthetic job. |

Build and regression logs are under `/tmp/data-backup-corr02-docker.6volyE/`. Cached production or prior development images supplied no recovery candidate layers. Hosted verification of this change remains pending. Scope ended before production diagnostic replay. This work used synthetic databases and archives throughout and made no GitHub metadata changes.

## Twelve remaining production evidence cases

The independent-review count is two version-matched strict-recovery residuals plus ten unresolved PostgreSQL 16 evidence rows. Each case below is keyed to the archived inventory identifier already published in the correction report. The six other rows have a proposed correction or a previously successful version-matched trial and still require an acceptance replay. [Original correction and full reconciliation](DATA-BACKUP-03-CORRECTION-REPORT.md#reconciliation-of-all-18-diagnostic-failures) · [Diagnostic findings](DATA-BACKUP-03-DIAGNOSTIC-REPORT.md#additional-failures-confirmed-in-fresh-targets) · [Draft PR reconciliation](https://github.com/avrcan-stacks/data/pull/5)

| Case | Residual evidence | Prepared probe and acceptance question |
| --- | --- | --- |
| Farma `db-0001` | Version-matched replay restored the dump with ten differing object entries and differing database metadata. Three standalone routine signatures overlap with 3.6.2 extension members. | Compare database metadata, owners and exact ACLs on the ten differing identities. Resolve the three overloads by complete signature and verify standalone ownership, explicit grantors, grant options, extension membership and direct dependencies. Compare the synthetic duplicate-function failure against the expected TOC phase. |
| `db-0002` | 34 owner changes, three of those with ACL changes, and one index difference. The existing policy already resolved 250 ACL representations. | Compare namespace-qualified identities from captured and restored evidence. Trace owner changes through the matching synthetic owner or role setup and compare raw ACL grantor, grantee, privilege and grant option. Inspect the index keys, operator classes, collations, options and predicate. |
| `db-0006` | Two trigger definition differences. | Inspect event/timing/level, enabled state, predicate, transition tables, trigger routine identity, arguments and constraint binding. Exercise one bounded synthetic row and compare the expected effects. |
| Legacy PostgreSQL 16 Mozzart `db-0009` | Version-matched replay restored the dump with 265 differing object entries and differing database metadata. Fifteen historical ACL-bearing routine identities existed. | Compare the database and changed object metadata and isolate the 15 routine identities by full signature. Confirm membership in core PostGIS, owner and raw ACL, including grant option. Preserve the expected wrong-image missing-function failure at ACL replay. |
| `db-0016` | Eight constraints and one index differ after the proven database ACL representation case. | Compare constraint type/expression, validation, deferrability and backing index, then the index predicate and key metadata. Keep the ACL proof scoped to the database grants. |
| `db-0017` | Eight constraints and one index differ. | Run the same definition probes. Test NULL and paired values at the expression boundary where relevant. Check the existing structural CHECK rule against synthetic spelling and semantics changes. |
| `db-0019` | Six constraints, two indexes and one trigger differ after the proven database ACL representation case. | Match the constraint and index identities and flag linked trigger or constraint records. Compare trigger definition and enabled state, and keep the database ACL proof separate from these differences. |
| `db-0020` | One constraint and two indexes differ. | Check constraint validation and backing-index relationship. Compare both index definitions and predicates individually. |
| `db-0025` | One constraint and one index differ. | Check the same definitions and establish whether the two differing objects share a backing-index relationship. |
| `db-0026` | One partial-index predicate changed. Explicit collation clauses matched. | Compare `pg_get_expr(indpred, indrelid, false)` and resolved collation and operator class names. Probe NULL and boundary inputs in a synthetic relation under the same test collation. A source collation version discrepancy stays a separate maintenance question. |
| `db-0027` | One index definition differs. | Compare key order versus `INCLUDE`, access method, expressions, uniqueness, NULL handling, operator classes, collations and predicate. |
| `db-0028` | One constraint and two indexes differ. | Compare each definition and verify the constraint-to-index relationship, validation, and predicate membership on bounded synthetic values. |

### Bounded probe procedure

Use two disposable clusters seeded with synthetic roles, objects and values. Disable networking and publish zero ports. Give each side a fresh `corr02_probe` database and connect as the same bootstrap role with `psql -X -v ON_ERROR_STOP=1`. Capture with `umask 077`. Supply qualified `relation`, `index`, and `routine` identifiers plus the unqualified `constraint` and `trigger` names via `psql -v`. For the multiple-routine cases, run one signature at a time using `CONFLICTING` and `OBSOLETE` from `data-backup/restore_errors.py`. For larger case sets, start with the changed keys and owner/ACL fields in the existing `evidence.OBJECTS` rows, retaining each row's object kind and identity. Take targeted catalog readings one identity at a time. Run the existing strict verifier separately as the acceptance check.

Use the following read-only query set on each side. Its selectors bind exact names. Table and sequence grants are read through `pg_class`. Optional `role` and `type` arguments add membership and type ACL detail. Each multirow result caps output at 32 and includes the pre-limit total. Zero rows for a required object are a missing-object result. A NULL ACL, an explicit empty ACL, and an ACL with entries remain distinguishable. Use the existing `database_difference`, `routine_acl_defaults` and `compare_index_definition` helpers for the already defined representation analysis. Keep the captured evidence, server-side definitions and strict failure state intact.

```sql
BEGIN READ ONLY;
SET LOCAL statement_timeout = '2s';
SET LOCAL lock_timeout = '250ms';
SET LOCAL search_path = pg_catalog;
SELECT 1 / (current_database() = 'corr02_probe')::integer AS synthetic_database_guard;

SELECT pg_get_userbyid(datdba) AS owner, datistemplate, datallowconn, datconnlimit,
       pg_encoding_to_char(encoding), datcollate, datctype, datlocprovider, daticulocale,
       (SELECT spcname FROM pg_tablespace WHERE oid = d.dattablespace) AS tablespace,
       datacl, acldefault('d', datdba) AS owner_default
FROM pg_database AS d WHERE datname = current_database();

SELECT c.oid::regclass AS relation, c.relkind, pg_get_userbyid(c.relowner) AS owner,
       c.relacl, n.nspname, pg_get_userbyid(n.nspowner) AS schema_owner, n.nspacl
FROM pg_class AS c JOIN pg_namespace AS n ON n.oid = c.relnamespace
WHERE c.oid = to_regclass(:'relation');

SELECT conname, contype, convalidated, condeferrable, condeferred, connoinherit,
       NULLIF(conindid, 0)::regclass AS backing_index,
       pg_get_constraintdef(oid, false) AS definition
FROM pg_constraint WHERE conrelid = to_regclass(:'relation') AND conname = :'constraint';

SELECT idx.oid::regclass AS index, am.amname, idx.reloptions,
       i.indnkeyatts, i.indnatts, i.indisunique, i.indnullsnotdistinct,
       i.indisvalid, i.indisready,
       pg_get_indexdef(i.indexrelid, 0, false) AS definition,
       pg_get_expr(i.indexprs, i.indrelid, false) AS expressions,
       pg_get_expr(i.indpred, i.indrelid, false) AS predicate,
       ARRAY(SELECT CASE WHEN c.oid IS NOT NULL THEN format('%I.%I', ns.nspname, c.collname) END
             FROM unnest(i.indcollation) WITH ORDINALITY AS k(oid, pos)
             LEFT JOIN pg_collation AS c ON c.oid = k.oid
             LEFT JOIN pg_namespace AS ns ON ns.oid = c.collnamespace
             ORDER BY k.pos) AS collation_names,
       ARRAY(SELECT format('%I.%I', ns.nspname, op.opcname)
             FROM unnest(i.indclass) WITH ORDINALITY AS k(oid, pos)
             JOIN pg_opclass AS op ON op.oid = k.oid
             JOIN pg_namespace AS ns ON ns.oid = op.opcnamespace
             ORDER BY k.pos) AS opclasses
FROM pg_index AS i JOIN pg_class AS idx ON idx.oid = i.indexrelid
JOIN pg_am AS am ON am.oid = idx.relam
WHERE i.indrelid = to_regclass(:'relation') AND i.indexrelid = to_regclass(:'index');

SELECT t.tgname, t.tgtype, t.tgenabled, t.tgisinternal, t.tgdeferrable, t.tginitdeferred,
       t.tgoldtable, t.tgnewtable, c.conname, t.tgfoid::regprocedure AS function,
       pg_get_triggerdef(t.oid, false) AS definition
FROM pg_trigger AS t LEFT JOIN pg_constraint AS c ON c.oid = t.tgconstraint
WHERE t.tgrelid = to_regclass(:'relation') AND t.tgname = :'trigger';

SELECT p.oid::regprocedure AS routine, pg_get_userbyid(p.proowner) AS owner,
       p.proacl, acldefault('f', p.proowner) AS owner_default,
       e.extname, e.extversion, md5(pg_get_functiondef(p.oid)) AS definition_md5
FROM pg_proc AS p LEFT JOIN pg_depend AS d
  ON d.classid = 'pg_proc'::regclass AND d.objid = p.oid AND d.objsubid = 0
 AND d.refclassid = 'pg_extension'::regclass AND d.deptype = 'e'
LEFT JOIN pg_extension AS e ON e.oid = d.refobjid
WHERE p.oid = to_regprocedure(:'routine') AND p.prokind IN ('f', 'p');

SELECT pg_describe_object(classid, objid, objsubid) AS dependent, deptype,
       count(*) OVER () AS total_direct_dependents
FROM pg_depend WHERE refclassid = 'pg_proc'::regclass
 AND refobjid = to_regprocedure(:'routine') AND refobjsubid = 0
ORDER BY dependent, deptype LIMIT 32;

SELECT attname, attacl, count(*) OVER () AS total_column_acls
FROM pg_attribute WHERE attrelid = to_regclass(:'relation')
 AND attnum > 0 AND NOT attisdropped AND attacl IS NOT NULL
ORDER BY attnum LIMIT 32;

\if :{?role}
SELECT pg_get_userbyid(roleid) AS granted_role, pg_get_userbyid(member) AS member,
       pg_get_userbyid(grantor) AS grantor, admin_option, inherit_option, set_option,
       count(*) OVER () AS total_memberships
FROM pg_auth_members WHERE member = to_regrole(:'role') OR roleid = to_regrole(:'role')
ORDER BY granted_role, member, grantor LIMIT 32;
\endif

\if :{?type}
SELECT oid::regtype AS type, pg_get_userbyid(typowner) AS owner, typacl
FROM pg_type WHERE oid = to_regtype(:'type');
\endif
ROLLBACK;
```

For synthetic semantics checks, use paired values such as `NULL`, `0`, `1`, and `2`. Evaluate CHECK truth and partial-index membership separately because CHECK accepts NULL and an index predicate requires true. For triggers use two fresh disposable fixtures to compare effects on the same INSERT and UPDATE. Exercise an owner transfer, a changed ACL grantor or grant option, a constraint or predicate boundary change, and a changed trigger event or enabled state as known differences. Compare full routine definitions privately if a diagnostic hash differs. Preserve `pg_restore --exit-on-error` and aggregate failure for any unexplained mismatch. A matching sample, text representation or fingerprint alone supplies diagnostic evidence rather than acceptance.

Ran the published SQL on two offline PostGIS 3.4.3 clusters with synthetic data. Six targeted comparisons verified owner, grantor, grant option, column and type ACLs, role membership, changed constraint and index predicates, changed trigger event, and standalone versus extension-member routine metadata. The test also checked NULL and boundary inputs, observed distinct INSERT and UPDATE trigger effects, and verified that the SQL guard aborted on both non-fixture databases.

## PR metadata and production gates

PR #5 is a draft and currently contains `Fixes #2`. Replace that phrase with `Refs #2` at the next authorized GitHub review operation. Issue #2 stays open through production acceptance. [Draft PR #5](https://github.com/avrcan-stacks/data/pull/5) · [Open issue #2](https://github.com/avrcan-stacks/data/issues/2)

1. Obtain green hosted CI for the reviewed commit and independently review the two recovery images, their package provenance, offline exports and custody records.
2. Obtain separate approval for production evidence replay. Resolve the twelve residual cases and verify all 39 databases, including the six correction candidates, against pinned evidence in isolated strict recovery. Confirm any requirements for the legacy environment's differing libc, PostGIS binary and VectorChord support.
3. Keep `POSTGIS-01` and `POSTGRES-COLLATION-01` on their own approval paths. They cover separate production extension, ACL migration and collation decisions.
4. Reconcile all 13 historical archive identities and retention namespace safeguards, verify email and external heartbeat monitoring, and confirm independent recovery-key and passphrase custody. Resolve or explicitly accept the previous secret-exposure risk and record the append-only protection disposition.
5. Obtain explicit owner authorization for installation, a live backup, isolated production-data restore, timer and retention activation, and deployment as applicable. [Issue #2 release gates](https://github.com/avrcan-stacks/data/issues/2) · [Prior production gate details](DATA-BACKUP-03-CORRECTION-REPORT.md#traceability-and-release-gates)
