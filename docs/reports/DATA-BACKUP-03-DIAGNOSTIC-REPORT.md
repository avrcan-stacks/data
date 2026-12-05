# DATA-BACKUP-03 isolated recovery investigation

**DIAGNOSTICS COMPLETE — ROOT CAUSES CONFIRMED — CORRECTION PROPOSED**

Owner authorization `DATA-BACKUP-03 DIAG approve`. Investigation began December 5, 2026 UTC on the production backup host. [Related issue](https://github.com/avrcan-stacks/data/issues/2)

| Revision | Commit |
| --- | --- |
| Approved baseline | `f5bfb2aef49fdf54b661e7ea2fc2336dcf79d11a` |
| Strict survey instrumentation | `4d690286652ca87a4612e86574a56ebd8173751d` |
| Focused evidence replay | `5578733c2df8b3cf58679d0684d65e06b71b27f7` |
| Final strict-error and TOC replay | `b7851821a1d51c1dfc67824ced2d3814b956be04` |
| Final PostGIS and collation rehearsal | `203125ca12ca5ee9ee9cd18891a37e8cc5c8cf12` |
| Final diagnostic code revision | `03205956283cc382efd55711365e624a5ba37f7b` |

The isolated worktree is `/tmp/data-backup-postgis-recovery`, branch `fix/data-backup-postgis-recovery`. Diagnostic revisions were committed locally.


## Incident reproduced

**PostgreSQL 16.13, `postgis/farma_db`, `db-0001.dump`, exit 1.** The first error occurred during function creation at TOC entry 1010. The archive contains a standalone `st_asgeojson(record,text,integer,boolean,text)`. The source has PostGIS SQL 3.4.3 with a 3.6.2 library, and the same function signature is a PostGIS member in the approved target's default SQL 3.6.2. The target rejects creation of the second function. All six PostgreSQL 19 databases and the preceding PostgreSQL 16 dump passed restore and evidence comparison in the survey. The other clusters' `db-0001.dump` candidates both passed.

The legacy PostgreSQL 16 `mozzart_db` independently failed at ACL TOC entry 6193 on `_st_concavehull(geometry)`, which is present in PostGIS 3.4.3 and absent from the 3.6.2 target. The active PostgreSQL 19 `mozzart_db` passed. The PostgreSQL 16 `postgres` and `template_postgis` dumps restored with exit 0 and failed extension and object evidence because the target created 3.6.2 extensions.

**Approved-image acceptance across 39 databases was 21 passed, 18 failed, and 0 not tested.** This comprises 37 exit-0 restores, two strict SQL failures, and 16 evidence failures among the exit-0 restores. Evidence could not run for the two strict SQL failures.

## Pinned archive and isolation

| Evidence | Verified value |
| --- | --- |
| Repository | `ssh://storagebox/./backups/postgres/repository` |
| Repository ID | `0d89819fb0aa07c6adc1583c0f0696955391535a536b6645141b9bc10ce1b86b` |
| Archive | `data-daily-20261205T180605Z` |
| Archive ID | `304c8834db892803588bfe276a33fb079f46594e170ba2b8aec4b7a0b435ff4c` |
| Manifest SHA-256 | `a0b904ba568025e443ddfc9fd22a353dbf90b714888bad529d27a2d7e1c859a7` |
| Connectable database count | 39 |

The production success receipt matched the pins before remote payload access. Borg 1.2.0 verified the repository identity and repokey-BLAKE2 encryption mode. Borg archive metadata matched the receipt, followed by a single locked extraction that checked both IDs inside the repository lock. The extracted completion marker, manifest SHA-256, every manifest member and cluster inventory verified before use. The survey reused that one extraction.

Every strict attempt used its own newly initialized container, the approved immutable image for that cluster, archived globals, remapped tablespaces, the same database-creation and strict-exit flags, and the production 80 GiB disk reserve plus its 1 GiB reaction margin. The runner held the production shared backup lock. PostgreSQL used a Unix socket with Docker networking disabled, zero published ports, and a disposable scratch bind. Worker and pg_cron safeguards came from the normal verifier. The diagnostic runner kept the DATA-BACKUP-02 CHECK and ACL comparator and added per-database evidence and exit reporting. It checked the archived role and tablespace evidence at setup, then checked database metadata, installed extensions, schema, ACLs, data samples and scheduler safety after a successful restore. Database metadata is checked per database because each target holds its own restored database.

The instrumented path captures pg_restore stderr in an anonymous private temporary file and classifies the first error using fixed categories and a fixed PostGIS object allowlist. The report uses cluster-qualified dump identifiers for database names outside the incident's named scope. Data and privilege comparisons use the existing bounded logical-backup evidence.

## Historical evidence

- The November 18 strict migration rehearsal found a duplicate standalone function in `farma_db` and an obsolete PostGIS function ACL in the legacy `mozzart_db`. The two later `PASS_WITH_EXCEPTIONS` results omitted 18 and 15 TOC entries, respectively. Their counts comprise 15 historical ACL entries per database plus three conflicting standalone function signatures in `farma_db`. [November 18 restore test](../postgres-migration/71-postgres-isolated-restore-test.md)
- The migration inventory identified application geometry columns and spatial operations in Farma, and warned that extension membership must be determined through `pg_depend`. The risks register called for an isolated hard or soft upgrade rehearsal and separate collation work. Application dependency tests need to cover dynamic SQL and external callers in addition to catalog dependencies. [Migration inventory](../postgres-migration/01-inventory.md) · [Risks and decisions](../postgres-migration/06-risks-and-decisions.md)
- The active Mozzart database moved to PostgreSQL 19 on November 26. The migration removed PostGIS only on an isolated intermediate copy. The older PostgreSQL 16 database still has distinct recovery and preservation requirements. [Mozzart cutover](../postgres-migration/92-mozzart-postgres19-cutover.md)
- DATA-BACKUP-02 identified seven redundant CHECK-grouping differences and two equivalent explicit default ACL representations for PostgreSQL 19 `autotramita_dev`. Its correction still rejects differences outside those supported equivalences. The December 5 20:22:27 UTC production verifier stopped after 906.016 seconds with exit 1 for `db-0001.dump`. That filename occurs in all three clusters. [DATA-BACKUP-02 diagnosis](DATA-BACKUP-02-DIAGNOSTIC-REPORT.md) · [DATA-BACKUP-02 correction](DATA-BACKUP-02-CORRECTION-REPORT.md) · [Backup runbook](../../data-backup/RUNBOOK.md)

## Diagnostic commands

Commands ran from the isolated worktree unless shown otherwise. The diagnostic state and extracted archive were root-owned and mode 0700.

```bash
git worktree add -b fix/data-backup-postgis-recovery \
  /tmp/data-backup-postgis-recovery f5bfb2aef49fdf54b661e7ea2fc2336dcf79d11a

install -d -m 0700 /opt/stacks/data/backups/data-backup-03-diag-scratch /tmp/data-backup-03-diag-state

/opt/data-backup-venv/bin/python -B data-backup/postgis_diagnostic_prepare.py prepare \
  --scratch /opt/stacks/data/backups/data-backup-03-diag-scratch --state /tmp/data-backup-03-diag-state

/opt/data-backup-venv/bin/python -B data-backup/postgis_diagnostic.py \
  --scratch /opt/stacks/data/backups/data-backup-03-diag-scratch --state /tmp/data-backup-03-diag-state

/opt/data-backup-venv/bin/python -B -m unittest discover -s data-backup/tests
git diff --check
```

Preparation passed and independently verified 13 historical name/ID matches. The first instrumentation revision passed 130 unit tests, including six added sanitized restore diagnostic tests.

## Approved-image acceptance matrix

`Exact` means the archive dump restored without changes and the captured evidence passed, including the supported DATA-BACKUP-02 equivalences. The archive stores bounded data samples. The experimental version-matched results are in the rehearsal section.

| Cluster | Database | Dump | PostgreSQL source / target | Extension status | Strict pg_restore | Evidence | Classification | Recovery |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `postgres` | `db-0000` | `db-0000.dump` | 19.0 / 19.0 | Matched | PASS (0) | PASS | — | Exact |
| `postgres` | `autotramita_dev` | `db-0001.dump` | 19.0 / 19.0 | Matched | PASS (0) | PASS | — | Exact |
| `postgres` | `db-0002` | `db-0002.dump` | 19.0 / 19.0 | Matched | PASS (0) | PASS | — | Exact |
| `postgres` | `mozzart_db` | `db-0003.dump` | 19.0 / 19.0 | Matched | PASS (0) | PASS | — | Exact |
| `postgres` | `db-0004` | `db-0004.dump` | 19.0 / 19.0 | Matched | PASS (0) | PASS | — | Exact |
| `postgres` | `db-0005` | `db-0005.dump` | 19.0 / 19.0 | Matched | PASS (0) | PASS | — | Exact |
| `postgis` | `db-0000` | `db-0000.dump` | 16.13 / 16.13 | Matched | PASS (0) | PASS | — | Exact |
| `postgis` | `farma_db` | `db-0001.dump` | 16.13 / 16.13 | PostGIS 3.4.3 → 3.6.2 | FAIL (1) | NOT TESTED | Duplicate function `st_asgeojson(record,text,integer,boolean,text)` | Failed |
| `postgis` | `db-0002` | `db-0002.dump` | 16.13 / 16.13 | Matched | PASS (0) | FAIL | Owner, ACL and index definition differences | Failed evidence |
| `postgis` | `db-0003` | `db-0003.dump` | 16.13 / 16.13 | Matched | PASS (0) | FAIL | Database default ACL representation | Failed evidence |
| `postgis` | `db-0004` | `db-0004.dump` | 16.13 / 16.13 | Matched | PASS (0) | PASS | — | Exact |
| `postgis` | `db-0005` | `db-0005.dump` | 16.13 / 16.13 | Matched | PASS (0) | PASS | — | Exact |
| `postgis` | `db-0006` | `db-0006.dump` | 16.13 / 16.13 | Matched | PASS (0) | FAIL | Trigger definition evidence | Failed evidence |
| `postgis` | `db-0007` | `db-0007.dump` | 16.13 / 16.13 | Matched | PASS (0) | PASS | — | Exact |
| `postgis` | `db-0008` | `db-0008.dump` | 16.13 / 16.13 | Matched | PASS (0) | PASS | — | Exact |
| `postgis` | `mozzart_db` | `db-0009.dump` | 16.13 / 16.13 | PostGIS 3.4.3 → 3.6.2 | FAIL (1) | NOT TESTED | Missing ACL target `_st_concavehull(geometry)` | Failed |
| `postgis` | `db-0010` | `db-0010.dump` | 16.13 / 16.13 | Matched | PASS (0) | PASS | — | Exact |
| `postgis` | `db-0011` | `db-0011.dump` | 16.13 / 16.13 | Matched | PASS (0) | FAIL | Database default ACL representation | Failed evidence |
| `postgis` | `postgres` | `db-0012.dump` | 16.13 / 16.13 | PostGIS 3.4.3 → 3.6.2 | PASS (0) | FAIL | Extension and object drift | Failed evidence |
| `postgis` | `db-0013` | `db-0013.dump` | 16.13 / 16.13 | Matched | PASS (0) | PASS | — | Exact |
| `postgis` | `db-0014` | `db-0014.dump` | 16.13 / 16.13 | Matched | PASS (0) | PASS | — | Exact |
| `postgis` | `db-0015` | `db-0015.dump` | 16.13 / 16.13 | Matched | PASS (0) | PASS | — | Exact |
| `postgis` | `db-0016` | `db-0016.dump` | 16.13 / 16.13 | Matched | PASS (0) | FAIL | Database default ACL representation · Constraint, index definition evidence | Failed evidence |
| `postgis` | `db-0017` | `db-0017.dump` | 16.13 / 16.13 | Matched | PASS (0) | FAIL | Constraint, index definition evidence | Failed evidence |
| `postgis` | `db-0018` | `db-0018.dump` | 16.13 / 16.13 | Matched | PASS (0) | PASS | — | Exact |
| `postgis` | `db-0019` | `db-0019.dump` | 16.13 / 16.13 | Matched | PASS (0) | FAIL | Database default ACL representation · Constraint, index, trigger definition evidence | Failed evidence |
| `postgis` | `db-0020` | `db-0020.dump` | 16.13 / 16.13 | Matched | PASS (0) | FAIL | Constraint, index definition evidence | Failed evidence |
| `postgis` | `db-0021` | `db-0021.dump` | 16.13 / 16.13 | Matched | PASS (0) | FAIL | Database default ACL representation | Failed evidence |
| `postgis` | `db-0022` | `db-0022.dump` | 16.13 / 16.13 | Matched | PASS (0) | FAIL | Database default ACL representation | Failed evidence |
| `postgis` | `db-0023` | `db-0023.dump` | 16.13 / 16.13 | Matched | PASS (0) | PASS | — | Exact |
| `postgis` | `template_postgis` | `db-0024.dump` | 16.13 / 16.13 | PostGIS 3.4.3 → 3.6.2 | PASS (0) | FAIL | Extension and object drift | Failed evidence |
| `postgis` | `db-0025` | `db-0025.dump` | 16.13 / 16.13 | Matched | PASS (0) | FAIL | Constraint, index definition evidence | Failed evidence |
| `postgis` | `db-0026` | `db-0026.dump` | 16.13 / 16.13 | Matched | PASS (0) | FAIL | Index definition evidence | Failed evidence |
| `postgis` | `db-0027` | `db-0027.dump` | 16.13 / 16.13 | Matched | PASS (0) | FAIL | Index definition evidence | Failed evidence |
| `postgis` | `db-0028` | `db-0028.dump` | 16.13 / 16.13 | Matched | PASS (0) | FAIL | Constraint, index definition evidence | Failed evidence |
| `immich-db` | `db-0000` | `db-0000.dump` | 18.7 / 18.7 | Matched | PASS (0) | PASS | — | Exact |
| `immich-db` | `immich_failed_20261115t150714z_` | `db-0001.dump` | 18.7 / 18.7 | Matched | PASS (0) | PASS | — | Exact |
| `immich-db` | `db-0002` | `db-0002.dump` | 18.7 / 18.7 | Matched | PASS (0) | PASS | — | Exact |
| `immich-db` | `db-0003` | `db-0003.dump` | 18.7 / 18.7 | Matched | PASS (0) | PASS | — | Exact |

### Additional failures confirmed in fresh targets

- Six PostgreSQL 16 databases differed in database ACL representation. A read-only catalog query verified the restored ACL was SQL NULL and PostgreSQL’s owner-specific default matched the archived explicit ACL exactly. Four of the six had only this difference. The current policy has no database-level ACL equivalence rule, and the survey retains all six strict evidence failures.
- `postgis/db-0002` had 285 changed object entries. The existing policy proved equivalence for 250 relation ACLs. The remaining 35 comprise 34 entries with owner changes, including three that also changed ACL, plus one index definition difference. The rehearsal did not establish equivalent ownership or grants for these entries.
- Nine PostgreSQL 16 databases have unresolved constraint, index, or trigger definition differences. Two of those also had the database ACL representation difference. The narrow CHECK comparator did not establish equivalence for these differing definitions. The matrix preserves the failures.
- For PostgreSQL 16 `postgres` and `template_postgis`, each 3.6.2 restore had 77 missing identities, 57 unexpected identities and ten changed object entries. Both passed exact captured evidence in the version-matched environment.

## Collation inventory

Read-only `pg_database_collation_actual_version()` checks found eight database-default mismatches, all in `postgis` on PostgreSQL 16.13.

| Safe database identifier | Recorded → current libc | Strict restore / evidence |
| --- | --- | --- |
| `db-0000` | 2.31 → 2.36 | PASS / PASS |
| `db-0005` | 2.31 → 2.36 | PASS / PASS |
| `mozzart_db` | 2.31 → 2.36 | FAIL / NOT TESTED |
| `db-0013` | 2.31 → 2.36 | PASS / PASS |
| `db-0014` | 2.31 → 2.36 | PASS / PASS |
| `db-0018` | 2.31 → 2.36 | PASS / PASS |
| `template_postgis` | 2.31 → 2.36 | PASS / FAIL |
| `db-0026` | 2.31 → 2.36 | PASS / FAIL |

Neither strict restore error named collation. The failed restores and extension evidence have the PostGIS causes above. The `db-0026` index probe located the difference in the parsed partial-index predicate. Explicit collation clauses matched. The predicate difference remains unverified for equivalence. Logical rebuilds in a disposable target do not verify the ordering or uniqueness of existing production indexes.

`POSTGRES-COLLATION-01` should inventory affected database and named collations and their dependent indexes and objects, validate uniqueness and ordering under the selected libc/ICU versions, rehearse the rebuild and downtime or concurrency strategy, and verify affected objects before refreshing any recorded versions. PostgreSQL’s refresh updates catalog metadata and does not validate the rebuild. [PostgreSQL collation guidance](https://www.postgresql.org/docs/16/sql-altercollation.html) · [REINDEX guidance](https://www.postgresql.org/docs/16/sql-reindex.html)

## PostGIS catalog and archive reconciliation

The read-only production checks confirmed a 3.6.2 binary library for all four PostgreSQL 16 databases. Their ten captured PostGIS extension instances were SQL 3.4.3. The approved recovery image offers fresh installation at 3.6.2 for core, topology and tiger, and advertises the packaged update route `3.4.3--ANY--3.6.2` for each. The approved image has no installable 3.4.3 base version. An update route requires an existing 3.4.3 installation. [PostGIS upgrade procedure](https://postgis.net/docs/manual-3.6/en/postgis_administration.html)

| Database | Captured PostGIS extensions | Obsolete routine ACL entries in dump | Conflicting standalone functions in dump | ACL entries on the conflicting signatures |
| --- | --- | --- | --- | --- |
| `farma_db` | Core, topology, tiger | 15 | 3 | 3 |
| PG16 `mozzart_db` | Core | 15 | 0 | 0 |
| PG16 `postgres` | Core, topology, tiger | 0 | 0 | 0 |
| `template_postgis` | Core, topology, tiger | 0 | 0 | 0 |

The pinned TOCs reproduce the historical 18 and 15 exception counts. The three conflicting signatures are `st_asgeojson(record,text,integer,boolean,text)`, `st_hasm(geometry)` and `st_hasz(geometry)`. All three are standalone routines with explicit ACLs on the production Farma side and members of core PostGIS in the approved fresh 3.6.2 target. The 15 obsolete signatures are extension-owned on the 3.4.3 side and absent from the approved fresh target. The archived ACL entries on the three conflicting Farma routines are separate from the 15 obsolete ACL entries. The campaign preserved all dump TOC entries.

The catalog found no direct nonmember dependents on the 18 specifically tracked signatures. Farma has 12 application geometry columns in the relation catalog, nine in physical relations, and zero geography columns. The other three affected databases have no application geometry or geography columns under this catalog definition. Farma has nonmember catalog dependencies on core, topology, and tiger objects, including 172 direct dependent object addresses for core. Catalog dependencies cannot establish what dynamic SQL and external clients call. The version-matched Farma check covered all nine physical spatial columns using EWKB and fingerprinted 8,500 spatial-reference rows. The geometry encoding includes SRID information.

## Version-matched restore and upgrade rehearsal

The existing local PostgreSQL 16.13 image `sha256:151cbe7cad8075191571b825f9eb1af95726860325ca7112d7a71b13e981bc39` offers a 3.4.3 base installation for all three PostGIS extensions and uses glibc 2.31. The initial attempt to apply the entire source cluster's preload list stopped at startup because VectorChord was unavailable in this image. The four isolated retries loaded each database's captured requirements only. They retained the production zero-worker, cron, network, tablespace and reserve safeguards.

| Database | A · Restore into PostGIS 3.4.3 | B · Packaged upgrade on separate stopped-cluster clone | Rehearsal disposition |
| --- | --- | --- | --- |
| `farma_db` | Strict restore exit 0. Installed extensions matched. Ten object entries and database metadata still differed. | Core upgrade to 3.6.2 failed at standalone `st_hasz(geometry)`, SQLSTATE `55000`, extension membership conflict. | No exact evidence pass. A reviewed migration or repair is required. |
| PG16 `mozzart_db` | Strict restore exit 0. Installed extensions matched. 265 object entries and database metadata still differed. All 15 historical ACL-bearing routine identities existed. | Core upgrade completed. Verified samples, spatial-reference rows and configuration data matched before and after. Fifteen removed routine identities had explicit ACLs. | Upgrade requires reviewed privilege treatment. The original archive's strict evidence failure remains. |
| PG16 `postgres` | Strict restore exit 0 and captured evidence passed with 3.4.3. | Core, topology and tiger reached 3.6.2. The tested data, configuration registration and state, samples and surviving privilege evidence matched. | A passed. B succeeded within the tested checks and changes the extension versions. |
| `template_postgis` | Strict restore exit 0 and captured evidence passed with 3.4.3. | Core, topology and tiger reached 3.6.2. The tested data, configuration registration and state, samples and surviving privilege evidence matched. | A passed. B succeeded within the tested checks and changes the extension versions. |

Upgrade comparisons used the stopped, version-matched bases and separate disposable clones in the approved 3.6.2 image. For upgraded topology and tiger cases the probes compared registered configuration relations, topology sequence state, configuration rows, spatial-reference rows, and captured data samples. The topology sequence is read as sequence state, independently of table-row queries. The controlled clone transfers PGDATA and remapped tablespaces between isolated containers only. In legacy Mozzart, the preservation checks found zero changes to surviving owners or explicit ACLs and flagged the 15 removed ACL-bearing routines as a separate privilege migration issue.

C is the historical exception or future repair category. The November rehearsal explicitly left out archive entries, and today’s two application databases still need additional work even using a version-compatible target. D remains the strict failure state for the cases with unresolved evidence under the tested environments. These outcomes do not replace the results in the approved-image matrix.

The packaged update was exercised with explicit `ALTER EXTENSION … UPDATE TO '3.6.2'` in the clones, including tiger separately. The PostGIS helper does not list tiger among the extensions it upgrades. [PostGIS administration](https://postgis.net/docs/manual-3.6/en/postgis_administration.html) · [PostGIS extension upgrade helper](https://postgis.net/docs/PostGIS_Extensions_Upgrade.html)

## Smallest durable correction and approval gates

1. **Recover existing archives with version-compatible targets.** Select the recovery environment by the archived PostgreSQL major, installed extension versions and package compatibility for each database. Pin and test immutable images and retain the existing socket, scheduler, tablespace, capacity and evidence checks. This is the smallest change that addresses the historic archive without changing production or rewriting dumps. The tested 3.4.3 build is an experimental compatibility route. A production candidate must address its VectorChord and libc differences and the residual Farma and legacy Mozzart evidence failures before acceptance.
2. **Handle additional evidence discrepancies with separate, narrow proofs.** Prove any database-level ACL representation equivalence from the restored catalog's NULL ACL, equal owner and exact PostgreSQL defaults for the captured explicit ACL. Preserve strict rejection of nondefault privileges, ownership changes, ambiguous legacy NULL/empty ACLs and unexplained definitions. Trace the remaining owner, grant and DDL differences against known-good source definitions and application access requirements before any correction. Add synthetic regressions for cases with established equivalence and distinct real privilege changes.
3. **Treat PostGIS source normalization as a migration.** An installed extension upgrade on the source could improve future backups after a reviewed migration, but the pinned archive would still need a compatible restore route. The Farma membership conflict and legacy Mozzart routine grants require documented object-level decisions, explicit privilege mapping, application and spatial tests, an independently verified pre-change rollback backup and a maintenance window. Maintain the PostgreSQL 16 Mozzart legacy copy. Collation maintenance follows a separately approved plan.
4. **Review structured recovery diagnostics independently.** The verifier can report cluster, database token, major version, dump, restore phase, exit status and a fixed error category with tightly limited identity context. Keep raw SQL and stderr private. This reporting change should retain all existing acceptance gates.

Future production authorizations are required to install any reviewed diagnostic or compatibility changes, approve a version-matched recovery image and production-data recovery acceptance run, stage any PostGIS source migration, run any collation maintenance, and separately enable timers or retention. The repository and historical archives remain under the existing protection policy.

## Follow-up diagnostic commands and outcomes

Each production-data invocation acquired the same backup lock and reused the verified extraction.

```bash
/opt/data-backup-venv/bin/python -B data-backup/postgis_diagnostic.py --mode source-catalog \
  --scratch /opt/stacks/data/backups/data-backup-03-diag-scratch --state /tmp/data-backup-03-diag-state

/opt/data-backup-venv/bin/python -B data-backup/postgis_diagnostic.py --mode focus \
  --scratch /opt/stacks/data/backups/data-backup-03-diag-scratch --state /tmp/data-backup-03-diag-state

for diagnostic_mode in archived-toc restore-errors version-matched; do
  /opt/data-backup-venv/bin/python -B data-backup/postgis_diagnostic.py --mode "$diagnostic_mode" \
    --scratch /opt/stacks/data/backups/data-backup-03-diag-scratch --state /tmp/data-backup-03-diag-state || exit $?
done

/opt/data-backup-venv/bin/python -B data-backup/postgis_diagnostic.py --mode version-matched --db-preload \
  --scratch /opt/stacks/data/backups/data-backup-03-diag-scratch --state /tmp/data-backup-03-diag-state

/opt/data-backup-venv/bin/python -B data-backup/postgis_diagnostic.py --mode collation-evidence \
  --scratch /opt/stacks/data/backups/data-backup-03-diag-scratch --state /tmp/data-backup-03-diag-state

/opt/data-backup-venv/bin/python -B -m unittest discover -s data-backup/tests
git diff --check
```

- `source-catalog` confirmed ten extension-version mismatches, eight collation mismatches, and the known function memberships, dependencies, and spatial inventory using read-only catalog sessions.
- `focus` rebuilt all 18 failed rows in fresh approved-image targets. The focused run supplied the catalog proofs and bounded definition summaries above. The refined `restore-errors` replay captured both exact signatures, phases and TOC entries. `archived-toc` reconciled the four pinned dumps using signature-aware parsing.
- `version-matched` reproduced the old image's startup blocker with the full cluster-wide preload list. `version-matched --db-preload` restored all four dumps strictly into the older environment. The final rerun included the topology sequence-state check. `collation-evidence` narrowed the extra index difference to the partial-index predicate.
- Final unit suite passed **141 tests**, including 17 diagnostic regressions. Whitespace checks passed.

The normal verifier path also passed the full nine-database synthetic encrypted Borg recovery on PostgreSQL 16, 18 and 19. It covered scheduler safeguards, ACLs, remapped tablespaces, reserve rejection, cleanup on failure or interruption, and rejection of an invalid manifest fingerprint. The first fixture run caught a missing maintenance-database variable in the worktree refactor. The final diagnostic revision restored that reference and passed the fixture rerun. The production campaign used the separate per-database diagnostic path, and the installed verifier stayed byte-for-byte unchanged.

```bash
setpriv --reuid=65534 --regid=65534 --groups="$(stat -c %g /var/run/docker.sock)" \
  env USER=data-backup-ci LOGNAME=data-backup-ci \
  /opt/data-backup-venv/bin/python -B data-backup/tests/synthetic_recovery.py
```

## Production preservation and cleanup

```bash
/opt/data-backup-venv/bin/python -B data-backup/postgis_diagnostic_prepare.py verify-after \
  --scratch /opt/stacks/data/backups/data-backup-03-diag-scratch --state /tmp/data-backup-03-diag-state

docker ps -a --format '{{.Names}}'
findmnt -rn -o TARGET
git -C /opt/stacks/data status --short --branch
```

| Preservation check | Final outcome |
| --- | --- |
| Production database containers | All three running. Container IDs, start times and restart counts matched the initial check. |
| Production Compose and installed code | Four Compose hashes and 15 installed backup module hashes matched. The installed `recovery.py` also matched the approved baseline. |
| Receipt and repository | Original successful-backup receipt hash and all 14 archive name/ID pairs matched. All 13 historical IDs matched the protected inventory. |
| Timers and retention | All four timers were disabled and inactive in both checks. Both retention flags were disabled in both checks. |
| Legacy database | Read-only catalog query confirmed PostgreSQL 16 `mozzart_db` still exists. |
| Disposable resources | No campaign or synthetic containers, recovery binds, or mounts remained. Under the shared lock, the extractor scratch, diagnostic state and generated bytecode were removed after ownership and mount checks. |
| Git | The main checkout retained its pre-existing state. Diagnostic code and this report are local commits in the requested worktree. |

Production database sessions used read-only catalog probes. The campaign performed no production data or schema changes, PostGIS upgrades, reindexing, collation refresh, new production backup, archive mutation, timer activation, push, PR, merge or deployment.
