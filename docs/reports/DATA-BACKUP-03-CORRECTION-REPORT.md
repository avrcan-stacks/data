# DATA-BACKUP-03-CORR-01 recovery correction

**HOLD — production evidence gaps remain.**

The correction implements version-compatible image selection, strict database-by-database verification, and the proven database-default ACL equivalence. Synthetic tests exercise both historical PostGIS restore errors and preserve application objects and routine grants in the compatible environment. The diagnostic archive still has unresolved ownership and DDL discrepancies. Evidence equivalence for those discrepancies could not be decided from the authorized sanitized findings. [Owner issue](https://github.com/avrcan-stacks/data/issues/2) · [Diagnostic report and complete 39-database matrix](DATA-BACKUP-03-DIAGNOSTIC-REPORT.md)

| Revision | Commit |
| --- | --- |
| Approved baseline | `f5bfb2aef49fdf54b661e7ea2fc2336dcf79d11a` |
| Diagnostic starting point | `0fce9bfe9b26cee2d5c5aabc3bf104b7fa7ea95d` |
| Implementation | `7269fb788023bb189cf12e302a842645090ffd9d` |

The starting worktree was clean on `fix/data-backup-postgis-recovery` at `/tmp/data-backup-postgis-recovery`. The approved baseline is an ancestor of the diagnostic starting point. The diagnostic report recorded 39 databases, 21 complete passes, two strict restore failures, 16 evidence failures following successful restore, and zero untested databases.

## Work package results

| Work package | Result | Evidence |
| --- | --- | --- |
| WP-01 Version-compatible environments | Implemented and exercised | Local image IDs, native architecture, verified boot identity, PostgreSQL major, complete extension defaults, fixed schemas, dependencies and legacy routine contract. Mixed PG16 inventory exercised with both built images. |
| WP-02 Strict legacy recovery | Synthetic acceptance complete. Production evidence pending. | The fixture recreated both historical errors on an incompatible image and recovered the intact synthetic dumps on 3.4.3. Verified membership, signatures, owners, ACLs, grant options, spatial data and configuration. |
| WP-03 Evidence reconciliation | Safe correction implemented. Unproved cases remain failed. | Six database ACL differences have catalog proof, four of them ACL-only. Two extension drift cases use the compatible environment. Ten of the sixteen retain owner, privilege or definition blockers. |
| WP-04 Per-database reporting | Implemented and exercised | Private atomic report with image ID, phase, strict restore and evidence states, timing, safe categories and cleanup. An aggregate PASS requires complete successful verification and cleanup. |
| WP-05 Regressions and CI | Local suites exercised. Hosted CI and independent review pending. | The workflow retains existing jobs and adds both pinned PostGIS package builds and mixed-image encrypted recovery. The runtime systemd test remains in the hosted disposable VM job. |

## Image compatibility and build evidence

| PostgreSQL / platform | Extension environment | Concrete local evidence |
| --- | --- | --- |
| 16.13, Linux/amd64, Bullseye | PostGIS core/topology/tiger 3.4.3, pg_cron 1.6 and pgvector 0.8.2 where captured. GEOS 3.9 and glibc 2.31. | Built image `sha256:7adee895ff2e141c34f21920664da104297153cbe8e4b47880c9a95f82090fc5`. OCI manifest `sha256:cf78de25b83402b961aa17a4b90480c6add5d627f0e4cc396c606f3a20742759`. |
| 16.13, Linux/amd64, Bookworm | PostGIS core/topology/tiger 3.6.2. pg_cron, pgvector and VectorChord from the parent for matching inventories. glibc 2.36. | Built image `sha256:1868fbb81ff849304f62b013cf0a7eaaf764fd3bcf111f3a82f304250cbf7ec1`. OCI manifest `sha256:4263937076263301ad9d79ec84f88252f6d5b6d0ee1446cdea799ce2c42fa3f5`. |
| 18.7, Linux/amd64 | Existing matching standard Immich profile. | Original nine-database fixture with image `sha256:f03c22cfc33cb739d7f8e05b3723b5011ee6b69bf7b3243905ddd0632938e6e3`. |
| 19.0, Linux/amd64 | Existing matching standard PostgreSQL profile. | Original nine-database fixture with image `sha256:9762c76df6c6c2e60292d9e47efe1008a142def55691a8337bbfe0e3a1bd6a65`. |

The upstream Bullseye manifest `sha256:44126d872ac91993766c341e369c539e8196614321765d36a6f1bab0419a5fa5` matched the local image and the Docker registry. The recipe uses signed PGDG and Debian indexes to install the pinned PostgreSQL 16.13 server/client, 3.4.3 PostGIS packages, pg_cron, pgvector and LLVM. The Bookworm recipe uses the approved source image `sha256:33e372cc42ccaa91156d5072e48836abb2e532063dfdc79aa30e17df333a3bf0` as its pinned local parent. It uses signed PGDG metadata and the exact Bookworm PostGIS 3.6.2 package versions. The builds checked the installed extension defaults and native library resolution. The runbook gives the rebuild, offline export and independent approval steps. [PGDG signed package archive](https://apt-archive.postgresql.org/) · [Recovery image custody](../../data-backup/RUNBOOK.md#recovery-images-and-offline-custody)

The initial Bookworm 3.4.3 candidate had the correct catalog version but lacked the archived `_st_concavehull(geometry)` member. The Bullseye package contains that routine. Offline probes rejected the Bookworm 3.4.3 image and accepted the Bullseye build. The verifier now checks actual legacy membership in a clean probe, including all 15 archived legacy signatures and the absence of the three overlapping newer signatures. The source archive stores extension SQL versions and schemas. It does not record enough binary and libc information to prove equivalence to the mixed production state of PostGIS SQL 3.4.3 with the 3.6.2 library. The Bullseye profile is restricted to inventories whose other dependencies match, including its lack of VectorChord support.

## Reconciliation of all 18 diagnostic failures

All rows below are from PostgreSQL 16 `postgis`. Dump tokens refer to the unchanged archive inventory. Synthetic positive and negative checks exercise the mechanism, with the old production outcomes preserved in the diagnostic report.

| Database / dump token | Confirmed finding and significance | Correction or retained failure | Regression and remaining evidence |
| --- | --- | --- | --- |
| `farma_db` / `db-0001` | Substantive extension/member collision at standalone `st_asgeojson(record,text,integer,boolean,text)`. | Select the legacy routine-compatible image and retain every archived object and grant. | Mixed fixture verifies the standalone function, owner and ACL with grant option. Real wrong-image replay produces duplicate-function exit 1. Diagnostic 3.4.3 restored the dump but still differed on ten object entries and database metadata. |
| `db-0002` | 250 equivalent relation default ACL representations. 34 entries changed owner, including three ACL changes, and one index definition differed. | Preserve existing proven relation ACL comparison. Keep the 35 unresolved entries failed. | Existing default-ACL positives plus ownership, privilege and index-predicate rejection tests. Requires private source/target owner and definition comparison. |
| `db-0003` | Equivalent captured explicit database default and restored catalog NULL. | Catalog-proven database ACL equivalence. | Real mixed fixture positive. Unit negatives for privilege, grantor, owner, grant option and explicit empty ACL. Production acceptance pending. |
| `db-0006` | Two trigger definition differences. Equivalence unproved. | Exact trigger evidence remains required. | Trigger definition change negative. Needs private replay of the differing definitions. |
| PG16 `mozzart_db` / `db-0009` | Substantive missing member `_st_concavehull(geometry)` in 3.6.2 during ACL replay. | Select legacy image with the actual extension member. | Real mixed fixture retains legacy routine ACL and grant option. Wrong-image replay produces missing-function exit 1. Diagnostic 3.4.3 still differed on 265 object entries and database metadata. The separate active PG19 database passed the diagnostic. |
| `db-0011` | Equivalent database default ACL representation. | Same catalog proof as `db-0003`. | Real ACL positive and strict grant/owner negatives. Production acceptance pending. |
| PG16 `postgres` / `db-0012` | Substantive extension and object drift on 3.6.2. Original 3.4.3 evidence passed. | Exact defaults and legacy membership select 3.4.3. | Mixed exact-version success and wrong/missing-image negatives. Corrected production replay pending. |
| `db-0016` | Proven database default ACL equivalence. Eight constraint and one index definition differences remain. | Correct the ACL comparison. Retain the definition failure. | ACL positive plus constraint and index negatives. Needs predicate/constraint equivalence evidence. |
| `db-0017` | Eight constraint and one index definition differences. Equivalence unproved. | Existing CHECK structural rule and exact comparison remain in force. | Existing CHECK positive and semantic constraint/index negatives. Needs private definition evidence. |
| `db-0019` | Proven database default ACL equivalence. Six constraint, two index and one trigger definition differences remain. | Correct the ACL comparison. Retain the definition failure. | ACL positive and constraint, index, trigger negatives. Needs private definition evidence. |
| `db-0020` | One constraint and two index differences. Equivalence unproved. | Preserve strict definition evidence. | Constraint/index change negatives. Needs private definition evidence. |
| `db-0021` | Equivalent database default ACL representation. | Same catalog proof as `db-0003`. | Real ACL positive and strict grant/owner negatives. Production acceptance pending. |
| `db-0022` | Equivalent database default ACL representation. | Same catalog proof as `db-0003`. | Real ACL positive and strict grant/owner negatives. Production acceptance pending. |
| `template_postgis` / `db-0024` | Substantive extension and object drift on 3.6.2. Original 3.4.3 evidence passed. | Select the compatible legacy environment and verify the archived template properties. | Mixed version success and wrong/missing-image negatives. Original encrypted fixture also verifies template restoration. Corrected production replay pending. |
| `db-0025` | One constraint and one index definition difference. Equivalence unproved. | Preserve strict definition evidence. | Constraint/index change negatives. Needs private definition evidence. |
| `db-0026` | Parsed partial-index predicate changed. Explicit collation clauses matched. Equivalence unproved. | Preserve strict index predicate evidence. | Predicate change negative. Needs private predicate replay and proof of unchanged semantics. |
| `db-0027` | One index definition difference. Equivalence unproved. | Preserve strict index evidence. | Index change negative. Needs private definition evidence. |
| `db-0028` | One constraint and two index definition differences. Equivalence unproved. | Preserve strict definition evidence. | Constraint/index change negatives. Needs private definition evidence. |

The only new comparison accepts a nonempty captured explicit database ACL with equal database metadata and an identical owner-specific `acldefault('d', …)` proven by a read-only query on the restored target whose catalog ACL is SQL NULL. Default ACL strings must match exactly, including grantors, grantees, privileges and grant options. The existing CHECK and schema/relation ACL rules are unchanged. The reverse transition remains ambiguous under legacy capture because empty ACLs and NULL serialize identically. The archived database settings and sequence commands are replayed strictly. The synthetic fixture independently checks settings and sequence state. The original captured evidence is bounded and does not provide complete independent source evidence for every setting, sequence value, or row.

## Traceability and release gates

| Decision | Traceability |
| --- | --- |
| COR-01 | Pinned, signed-package Bullseye 3.4.3 build and matching Bookworm 3.6.2 build. |
| COR-02 | Verified captured inventory drives per-database candidate selection, with a second compatibility check in the selected container. |
| COR-03 | Root-controlled image ID policy, no links or duplicate JSON keys, local identity and architecture validation, and no pull on the verifier. |
| COR-04 | All sixteen evidence rows reconciled above. Ten retain unresolved substantive or unproved differences. |
| COR-05 | Strict exact grants and object ownership, plus the narrow catalog-proven database default equivalent. |
| COR-06 | `pg_restore --exit-on-error` and unsuccessful aggregate result if any row fails. |
| COR-07 | Full dump replay. The legacy routine list validates candidate membership and does not filter restore entries. |
| COR-08 | No production Borg access. The archive, manifest, receipt and captured inventory formats remain compatible and unmodified. |
| COR-09 | `POSTGIS-01` remains a separate source maintenance task. |
| COR-10 | `POSTGRES-COLLATION-01` remains a separate source maintenance task. |
| COR-11 | All original 141 unit tests preserved. |
| COR-12 | Added synthetic regressions for compatibility, exact legacy behavior, database ACL proof, substantive differences and failure isolation. Cases with unavailable underlying production DDL retain negative coverage and a documented proof gap. |
| COR-13 | Atomic private `last-restore-report.json` includes every database and its strict outcome, comparison, selected image, duration and cleanup. |
| COR-14 | Independent review and hosted CI remain pending. Runtime systemd verification stays in the hosted synthetic runner. |
| COR-15 | Production installation requires a separate approval after review and CI. |
| COR-16 | Production-data recovery and any targeted production evidence replay require a separate approval. |

### Required next action

Independently review the code, image provenance and change matrix, then run hosted CI. Obtain explicit authorization for a recovery-only evidence campaign against the pinned archive before any production installation or acceptance. Use private captured/restored catalog comparisons to establish the causes of the remaining ownership, grant and definition differences, then review any narrowly justified comparator or recovery correction. The production 39-database result remains the diagnostic result until a separately authorized acceptance verifies all rows.

**POSTGIS-01.** Review Farma’s conflicting standalone functions, their dependencies and their owners and grants. Rehearse a supported upgrade with an independent rollback archive, application tests, spatial checks and a documented migration for legacy Mozzart’s 15 ACL-bearing retired routines. Version-compatible recovery remains available for strict dump replay independently of source upgrades.

**POSTGRES-COLLATION-01.** Start with the eight recorded mismatches, map dependent objects, rehearse and validate rebuilt indexes and ordering/uniqueness, and refresh recorded collation versions only after the rebuild checks. No strict restore error in the diagnostic campaign was attributed to collation. [PostgreSQL collation guidance](https://www.postgresql.org/docs/16/sql-altercollation.html)

### Pinned archive compatibility

The code consumes the unchanged manifest and inventory layout for `data-daily-20261205T180605Z`, archive ID `304c8834db892803588bfe276a33fb079f46594e170ba2b8aec4b7a0b435ff4c`, repository ID `0d89819fb0aa07c6adc1583c0f0696955391535a536b6645141b9bc10ce1b86b`, manifest SHA-256 `a0b904ba568025e443ddfc9fd22a353dbf90b714888bad529d27a2d7e1c859a7`, and 39 expected databases. These values are documentary pins in this correction. All payload access and restore activity in the implementation tests used disposable synthetic archives.

## Changed files

- `.github/workflows/data-backup.yml`
- `data-backup/README.md`
- `data-backup/RUNBOOK.md`
- `data-backup/evidence_compare.py`
- `data-backup/postgis_diagnostic.py`
- `data-backup/recovery-images/Dockerfile.postgis16`
- `data-backup/recovery-images/Dockerfile.postgis16-legacy`
- `data-backup/recovery-images/build-postgis16.sh`
- `data-backup/recovery.py`
- `data-backup/recovery_images.py`
- `data-backup/restore_errors.py`
- `data-backup/tests/synthetic_recovery.py`
- `data-backup/tests/synthetic_recovery_postgis.py`
- `data-backup/tests/test_recovery_correction.py`
- `docs/reports/DATA-BACKUP-03-CORRECTION-REPORT.md`

## Verification commands and actual results

Commands ran from the isolated worktree. The networked builds fetched only public signed package data. The restore and Borg tests used synthetic repositories and offline containers.

```bash
/opt/data-backup-venv/bin/python -B -m unittest discover -s data-backup/tests
/opt/data-backup-venv/bin/python -B data-backup/tests/synthetic_evidence_compare.py
bash data-backup/recovery-images/build-postgis16.sh \
  sha256:44126d872ac91993766c341e369c539e8196614321765d36a6f1bab0419a5fa5 \
  3.4.3 data-backup-corr-legacy16:3.4.3
bash data-backup/recovery-images/build-postgis16.sh \
  sha256:33e372cc42ccaa91156d5072e48836abb2e532063dfdc79aa30e17df333a3bf0 \
  3.6.2 data-backup-corr-postgis16:3.6.2

setpriv --reuid=65534 --regid=65534 --groups="$(stat -c %g /var/run/docker.sock)" \
  env USER=data-backup-ci LOGNAME=data-backup-ci \
  /opt/data-backup-venv/bin/python -B data-backup/tests/synthetic_recovery.py

setpriv --reuid=65534 --regid=65534 --groups="$(stat -c %g /var/run/docker.sock)" \
  env USER=data-backup-ci LOGNAME=data-backup-ci \
  /opt/data-backup-venv/bin/python -B data-backup/tests/synthetic_recovery_postgis.py \
  --legacy-image sha256:7adee895ff2e141c34f21920664da104297153cbe8e4b47880c9a95f82090fc5 \
  --modern-image sha256:1868fbb81ff849304f62b013cf0a7eaaf764fd3bcf111f3a82f304250cbf7ec1

for v in 1.2.0 1.2.8; do
  docker run --rm --pull=never --network=none --cap-drop=ALL --security-opt=no-new-privileges \
    --user 65534:65534 --env USER=data-backup-ci --env LOGNAME=data-backup-ci \
    --mount type=bind,src=/tmp/data-backup-postgis-recovery/data-backup,dst=/fixture,readonly,bind-recursive=disabled \
    "data-backup-test-borg:$v" /usr/bin/python3 -B \
    /fixture/tests/synthetic_borg.py --expected-version "$v" || exit $?
done

systemd-analyze verify data-backup/systemd/*.service data-backup/systemd/*.timer
bash -n data-backup/recovery-images/build-postgis16.sh data-backup/tests/systemd-ci.sh
git diff --check
```

| Local execution | Final result |
| --- | --- |
| Python unit suite | **156 passed, 0 failed, 0 skipped.** This includes all 141 existing tests and 15 correction regressions. |
| Real CHECK and ACL comparison | Passed on PostgreSQL 16, 18 and 19. Existing tests accepted proven equivalents and rejected semantic CHECK, owner, ACL and column changes. |
| Original encrypted recovery fixture | Passed on all nine databases across PostgreSQL 16, 18 and 19, including scheduler, privileges, tablespaces, invalid manifest, reserve enforcement and cleanup after interruption. |
| Mixed PostGIS encrypted fixture | Five successful strict synthetic restores in the positive scenario. Two missing-image failures preserved in the second scenario. The negative scenario preserved two real strict restore failures and one substantive ACL failure, verified the other two databases in fresh targets, and propagated aggregate failure. Both final image IDs were used. |
| Native legacy contract probe | Bullseye 3.4.3 passed. Bookworm 3.4.3 returned `legacy_postgis_contract_mismatch`. |
| Real Borg integrations | 1.2.0 and 1.2.8 both passed, including locked identity, replacement rejection, extraction, protection of 13 synthetic historical archives and removal of five eligible synthetic archives. |
| Shell, YAML and systemd static checks | ShellCheck, Actionlint, `bash -n` and staged diff whitespace checks passed. Static systemd verification exited 0 with an existing unrelated snapd `RestartMode` warning. Hosted runtime systemd verification remains pending. |

The initial build attempts exposed a missing public CA bundle inside the image and a Bullseye LLVM dependency. The final recipes pass the public trust bundle only to the BuildKit APT step and use the signed Debian dependency repository. The unapproved Bookworm legacy candidate exposed the missing routine despite identical version text. An initial run of the existing encrypted fixture hit its entrypoint readiness race. The fixture now waits for the final postmaster and the rerun passed. The mixed fixture compares stored database settings directly to its synthetic source after an initial assertion assumed a specific textual unit representation.

## Production preservation

The before and after read-only fingerprints matched. The production main checkout retained its previous Compose modifications and untracked installed `data-backup/` directory. Both Compose file hashes, the installed recovery and comparator hashes, and the original success receipt hash matched. All three production database container IDs, start times and restart counts matched, and all three were running. All four backup timers remained disabled and inactive, and both retention flags remained disabled. The baseline historical protection is preserved by avoiding any production Borg operation. Fixture containers, temporary build aliases and worktree-generated bytecode were cleaned up. The two built candidate images remain local for review.

Production preservation checks used `git -C /opt/stacks/data status --porcelain=v1`, `sha256sum` on the two Compose files, installed verifier and comparator and success receipt, `systemctl show -p UnitFileState -p ActiveState` for the four timers, and formatted `docker inspect` for the three database containers. Production database connections, repository access, installation, timer activation, credential changes, pushes and deployment were outside the implementation run.
