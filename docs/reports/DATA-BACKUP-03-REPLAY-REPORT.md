# DATA-BACKUP-03-REPLAY-01 diagnostic replay

**REPLAY HOLD — SPECIFIC EVIDENCE BLOCKERS REMAIN**

| Measurement | Result |
| --- | --- |
| Databases tested | 39 of 39 |
| Strict `pg_restore --exit-on-error` | 39 passed, 0 failed |
| Complete evidence | 27 passed, 12 failed, 0 untested |
| Roles, memberships and remapped tablespaces | 39 targets passed before restore and again after restore |
| Target cleanup | 39 passed |
| Confirmed mechanisms in this replay | 4 distinct classes, detailed below |
| Unresolved definition discrepancies | 38 array operands across 25 constraints and 13 indexes |
| Substantive differences | 68 owner entries across two databases, including 6 with changed ACL grantors |
| Newly failing databases | 0 |

Owner authorization `DATA-BACKUP-03 REPLAY approve` covers this isolated replay. The approved candidate was clean at `ae59197756c4d9fbc9a129d98a301590adafd347` on `fix/data-backup-postgis-recovery`. The approved baseline `f5bfb2aef49fdf54b661e7ea2fc2336dcf79d11a` matched its merge base and the local `origin/main` reference. GitHub reported success for both workflows on the candidate. [Push](https://github.com/avrcan-stacks/data/actions/runs/47621489016) · [Draft PR](https://github.com/avrcan-stacks/data/actions/runs/47621494231) · [Issue #2](https://github.com/avrcan-stacks/data/issues/2)

The prior diagnostic, correction and CORRECTION-02 reports supplied the earlier 39-row baseline, the twelve independent-review residuals and the prepared catalog and synthetic probes. The GitHub connector returned no formal review submissions or inline review threads for PR #5. The local candidate unit suite passed 156 tests. [Diagnostic report](DATA-BACKUP-03-DIAGNOSTIC-REPORT.md) · [Correction report](DATA-BACKUP-03-CORRECTION-REPORT.md) · [CORRECTION-02 and independent-review reconciliation](DATA-BACKUP-03-CORRECTION-02-REPORT.md#twelve-remaining-production-evidence-cases)

## Archive and environment

| Item | Pin |
| --- | --- |
| Repository | `ssh://storagebox/./backups/postgres/repository` |
| Repository ID | `0d89819fb0aa07c6adc1583c0f0696955391535a536b6645141b9bc10ce1b86b` |
| Archive | `data-daily-20261205T180605Z` |
| Archive ID | `304c8834db892803588bfe276a33fb079f46594e170ba2b8aec4b7a0b435ff4c` |
| Manifest SHA-256 | `a0b904ba568025e443ddfc9fd22a353dbf90b714888bad529d27a2d7e1c859a7` |
| Expected connectable databases | 39 |

| Matrix image | Exact runtime image ID, Linux/amd64 | Reviewed image config when distinct |
| --- | --- | --- |
| PG16-L, PostgreSQL 16.13 and PostGIS 3.4.3 | `sha256:6a474e3ed4e30f2d9a53c5f27c39e9814a1c6ceedf73c58fcebec747b36edc3c` | `sha256:a82a0589a6c584a81bd58826eda07ed9aa5cb7c6560be8c8d5ca4ef50e219bbe` |
| PG16-M, PostgreSQL 16.13 and PostGIS 3.6.2 | `sha256:b6be08aa78c0658de8a647eefb8d5f923aa80060049e4777c5df578cf0046723` | `sha256:3d884904f30abcfb107b57d604232bbe26e24fc333daf4216276231e82947199` |
| PG18, PostgreSQL 18.7 | `sha256:f03c22cfc33cb739d7f8e05b3723b5011ee6b69bf7b3243905ddd0632938e6e3` | — |
| PG19, PostgreSQL 19.0 | `sha256:9762c76df6c6c2e60292d9e47efe1008a142def55691a8337bbfe0e3a1bd6a65` | — |

The first preflight stopped during the PostgreSQL 16 image import and before archive extraction. The production Docker 29.10.1 containerd image store presented the imported image by the OCI manifest digest. CORRECTION-02 also recorded its config digest from a different image store. The resumed preflight verified each entire export, OCI manifest and config SHA-256 and the manifest-to-config reference before resolving the same reviewed images by exact manifest ID. No build or registry pull was required. Concurrent host activity created an unrelated Docker container during preflight. It lacked the replay label and used a different image. [CORRECTION-02 image provenance](DATA-BACKUP-03-CORRECTION-02-REPORT.md#clean-image-builds-and-provenance)

The temporary runner and catalog instrumentation lived under a private `/tmp` directory, separate from the approved worktree. The runner retained the candidate comparison rules, collected each evidence category independently, preserved strict restore exit status, and used a new disposable target per database. Catalog reads were read-only and used controlled `search_path`, string, time-zone and date settings. Each target had no network or published ports, used only its dedicated scratch mount and image-local storage, and preserved the candidate’s scheduler isolation and tablespace remapping. Each had limits of 4 CPUs, 12 GiB memory with no added swap and 384 PIDs. The container log driver was disabled.

## Complete recovery matrix

Borg verified the repository and archive identity and extracted the archive once. The capture completion marker, pinned manifest and captured file checksums passed before restore. The extracted tree contained 51 files and was made read-only for reuse. All four immutable image identities and native PostgreSQL versions passed preflight. Twelve combinations of captured extension versions installed in clean targets, using the captured dependencies and required preload configuration. Runtime PostGIS libraries resolved, and the 3.4.3 image passed its legacy membership contract.

The verifier checked each target's archive role inventory and memberships, remapped tablespaces, captured extensions, object evidence, bounded row samples, database metadata and subscriber/cron safety. Archive roles, memberships and tablespaces were checked both before and after the restore in every target. The runner preserved the normal global checks independently of per-database evidence failures. Object evidence remained FAIL where the approved comparator could not establish equality. Safe dump aliases are used outside the explicitly named incident databases.

| Cluster | Safe database | Dump | PostgreSQL captured / restored | Image | Captured / restored extensions | Strict | Evidence | Classification | Seconds | Cleanup |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | ---: | --- |
| `postgres` | `db-0000` | `db-0000.dump` | 19.0 / 19.0 | PG19 | plpgsql 1.0 (same) | PASS (0) | PASS | — | 6.378 | PASS |
| `postgres` | `db-0001` | `db-0001.dump` | 19.0 / 19.0 | PG19 | plpgsql 1.0 (same) | PASS (0) | PASS | — | 4.173 | PASS |
| `postgres` | `db-0002` | `db-0002.dump` | 19.0 / 19.0 | PG19 | plpgsql 1.0 (same) | PASS (0) | PASS | — | 4.084 | PASS |
| `postgres` | `mozzart_db` | `db-0003.dump` | 19.0 / 19.0 | PG19 | plpgsql 1.0 (same) | PASS (0) | PASS | — | 7.617 | PASS |
| `postgres` | `db-0004` | `db-0004.dump` | 19.0 / 19.0 | PG19 | plpgsql 1.0 (same) | PASS (0) | PASS | — | 2.816 | PASS |
| `postgres` | `db-0005` | `db-0005.dump` | 19.0 / 19.0 | PG19 | plpgsql 1.0 (same) | PASS (0) | PASS | — | 2.850 | PASS |
| `postgis` | `db-0000` | `db-0000.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0 (same) | PASS (0) | PASS | — | 832.313 | PASS |
| `postgis` | `farma_db` | `db-0001.dump` | 16.13 / 16.13 | PG16-L | fuzzystrmatch 1.2, plpgsql 1.0, postgis 3.4.3, postgis_tiger_geocoder 3.4.3, postgis_topology 3.4.3 (same) | PASS (0) | FAIL | database evidence | 9.572 | PASS |
| `postgis` | `db-0002` | `db-0002.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0, postgis 3.6.2 (same) | PASS (0) | FAIL | database evidence | 65.835 | PASS |
| `postgis` | `db-0003` | `db-0003.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0, postgis 3.6.2 (same) | PASS (0) | PASS | — | 4.694 | PASS |
| `postgis` | `db-0004` | `db-0004.dump` | 16.13 / 16.13 | PG16-M | pgcrypto 1.3, plpgsql 1.0 (same) | PASS (0) | PASS | — | 4.014 | PASS |
| `postgis` | `db-0005` | `db-0005.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0, uuid-ossp 1.1 (same) | PASS (0) | PASS | — | 3.327 | PASS |
| `postgis` | `db-0006` | `db-0006.dump` | 16.13 / 16.13 | PG16-M | cube 1.5, earthdistance 1.2, pg_trgm 1.6, plpgsql 1.0, postgis 3.6.2, unaccent 1.1, uuid-ossp 1.1, vchord 1.1.1, vector 0.8.2 (same) | PASS (0) | FAIL | database evidence | 31.721 | PASS |
| `postgis` | `db-0007` | `db-0007.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0 (same) | PASS (0) | PASS | — | 4.176 | PASS |
| `postgis` | `db-0008` | `db-0008.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0, postgis 3.6.2 (same) | PASS (0) | PASS | — | 4.311 | PASS |
| `postgis` | `mozzart_db` | `db-0009.dump` | 16.13 / 16.13 | PG16-L | plpgsql 1.0, postgis 3.4.3 (same) | PASS (0) | FAIL | database evidence | 63.020 | PASS |
| `postgis` | `db-0010` | `db-0010.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0 (same) | PASS (0) | PASS | — | 6.597 | PASS |
| `postgis` | `db-0011` | `db-0011.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0 (same) | PASS (0) | PASS | — | 3.847 | PASS |
| `postgis` | `db-0012` | `db-0012.dump` | 16.13 / 16.13 | PG16-L | fuzzystrmatch 1.2, plpgsql 1.0, postgis 3.4.3, postgis_tiger_geocoder 3.4.3, postgis_topology 3.4.3 (same) | PASS (0) | PASS | — | 5.884 | PASS |
| `postgis` | `db-0013` | `db-0013.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0 (same) | PASS (0) | PASS | — | 3.433 | PASS |
| `postgis` | `db-0014` | `db-0014.dump` | 16.13 / 16.13 | PG16-M | pg_cron 1.6, plpgsql 1.0 (same) | PASS (0) | PASS | — | 7.885 | PASS |
| `postgis` | `db-0015` | `db-0015.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0 (same) | PASS (0) | PASS | — | 6.793 | PASS |
| `postgis` | `db-0016` | `db-0016.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0 (same) | PASS (0) | FAIL | database evidence | 4.701 | PASS |
| `postgis` | `db-0017` | `db-0017.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0 (same) | PASS (0) | FAIL | database evidence | 4.542 | PASS |
| `postgis` | `db-0018` | `db-0018.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0 (same) | PASS (0) | PASS | — | 3.191 | PASS |
| `postgis` | `db-0019` | `db-0019.dump` | 16.13 / 16.13 | PG16-M | pageinspect 1.12, plpgsql 1.0 (same) | PASS (0) | FAIL | database evidence | 5.514 | PASS |
| `postgis` | `db-0020` | `db-0020.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0, postgis 3.6.2 (same) | PASS (0) | FAIL | database evidence | 4.898 | PASS |
| `postgis` | `db-0021` | `db-0021.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0, postgis 3.6.2 (same) | PASS (0) | PASS | — | 4.248 | PASS |
| `postgis` | `db-0022` | `db-0022.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0 (same) | PASS (0) | PASS | — | 3.838 | PASS |
| `postgis` | `db-0023` | `db-0023.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0 (same) | PASS (0) | PASS | — | 2.899 | PASS |
| `postgis` | `db-0024` | `db-0024.dump` | 16.13 / 16.13 | PG16-L | fuzzystrmatch 1.2, plpgsql 1.0, postgis 3.4.3, postgis_tiger_geocoder 3.4.3, postgis_topology 3.4.3 (same) | PASS (0) | PASS | — | 3.266 | PASS |
| `postgis` | `db-0025` | `db-0025.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0, postgis 3.6.2 (same) | PASS (0) | FAIL | database evidence | 5.256 | PASS |
| `postgis` | `db-0026` | `db-0026.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0 (same) | PASS (0) | FAIL | database evidence | 4.308 | PASS |
| `postgis` | `db-0027` | `db-0027.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0 (same) | PASS (0) | FAIL | database evidence | 4.364 | PASS |
| `postgis` | `db-0028` | `db-0028.dump` | 16.13 / 16.13 | PG16-M | plpgsql 1.0, postgis 3.6.2 (same) | PASS (0) | FAIL | database evidence | 5.023 | PASS |
| `immich-db` | `db-0000` | `db-0000.dump` | 18.7 / 18.7 | PG18 | cube 1.5, earthdistance 1.2, pg_trgm 1.6, plpgsql 1.0, unaccent 1.1, uuid-ossp 1.1, vchord 1.1.1, vector 0.8.2 (same) | PASS (0) | PASS | — | 36.024 | PASS |
| `immich-db` | `db-0001` | `db-0001.dump` | 18.7 / 18.7 | PG18 | cube 1.5, earthdistance 1.2, pg_trgm 1.6, plpgsql 1.0, unaccent 1.1, uuid-ossp 1.1, vchord 1.1.1, vector 0.8.2 (same) | PASS (0) | PASS | — | 31.744 | PASS |
| `immich-db` | `db-0002` | `db-0002.dump` | 18.7 / 18.7 | PG18 | plpgsql 1.0 (same) | PASS (0) | PASS | — | 2.878 | PASS |
| `immich-db` | `db-0003` | `db-0003.dump` | 18.7 / 18.7 | PG18 | plpgsql 1.0 (same) | PASS (0) | PASS | — | 2.875 | PASS |

## Reconciliation of the twelve known cases

The existing verifier accepted the four database-default ACL-only cases (`db-0003`, `db-0011`, `db-0021`, `db-0022`) and the compatible PostGIS recoveries of `db-0012` and `db-0024`. Each of the twelve remaining cases passed strict restore and failed complete evidence. No additional database failed. The database with the active PostgreSQL 19 Mozzart workload and the legacy PostgreSQL 16 recovery target are separate matrix rows.

| Case | Captured and restored evidence | Disposition and smallest correction |
| --- | --- | --- |
| R01 · `postgis/db-0001` · Farma | Ten differing entries. Nine relation ACLs and the database ACL are captured explicit defaults with the same owner and an identical restored catalog default proven against SQL NULL. The tenth entry is a partial-index array predicate. PostGIS core, topology and tiger 3.4.3 restored. The restored catalog has 12 application geometry columns and zero geography columns. The three historical standalone signatures and 15 historical member ACL targets resolved with matching owner, explicit grants and grant options. | The existing ACL rules explain the ACL differences. The predicate retains FAIL pending operator and collation proof. Preserve standalone versus member identity in the recovery profile. Replay captured spatial and topology configuration strictly, and extend future capture to record independently comparable configuration, sequence and spatial-reference fingerprints. The legacy archive's bounded sample and object evidence cannot independently prove every spatial-reference and topology setting. |
| R02 · `postgis/db-0002` | There are 285 differing rows. Existing proof resolved 250 relation ACLs. The remainder is 34 owner rows and one index predicate. The 34 owner entries comprise 19 columns, two constraints, one index, four relations, six types and two views. The archived and restored evidence identifies owners by role name. All 34 matched the PostGIS membership graph or dependent identities on an exact-image PG16-M target and each source owner differed from the fresh member owner. There are no separate archive owner statements for the four affected relations. Three relation ACLs each have eight changed grantors with grantees, privileges and grant options preserved. | Substantive extension object ownership and ACL grantor drift. `CREATE EXTENSION` generates member objects under its installation owner, and the archive lacks the affected object-owner overrides. Keep strict failure. Design a typed, dependency-checked post-restore ownership and grantor reconciliation for only the archived roles and extension objects where historical intent is independently verifiable. The separate predicate remains subject to structural proof. |
| R03 · `postgis/db-0006` | Two trigger definition strings differ. Both source and target parse to the same trigger statement under PostgreSQL syntax. The archived schema agrees on the selected trigger fields, and restores matched the exact trigger identities. Restored catalog reads covered flags, timing and events, transition tables, arguments, function and constraint binding. | Definition text differs without a different trigger parse. Require stable resolved trigger routine, enabled state, predicate and constraint linkage before allowing a narrow comparison. The archive's separate capture does not independently contain a full source `pg_trigger` snapshot. |
| R04 · `postgis/db-0016` | Eight constraints and one index differ at array-operand definitions. Existing database ACL default proof matched. | Retain ACL equivalence and prioritize proving the common array presentation against resolved catalog fields. |
| R05 · `postgis/db-0017` | Eight constraints and one index differ at array-operand definitions. Database metadata matched. | Apply the same structural proof gate. |
| R06 · `postgis/db-0019` | Six constraints and two index differences involve the array operand, including nested Boolean expressions. One trigger differs in text with an identical parse. Existing database ACL default proof matched. | Preserve the ACL proof, and validate the array and trigger differences independently. |
| R07 · `postgis/db-0020` | One constraint and two indexes differ at the array operand. Restored catalog readings include linked index, validity and constraint attributes. | Prove equality of the resolved constraint and both indexes individually. |
| R08 · `postgis/db-0025` | One constraint and one index differ at the array operand. The capture has definition strings rather than independent source backing-index catalog evidence. | Preserve strict comparison until the constraint and index association and operands are proven. |
| R09 · `postgis/db-0026` | Partial-index predicate difference localized to the right-hand array operand. No other index AST field differed. The restored catalog probe included predicate, expressions, keys, `INCLUDE`, access method, index flags, opclasses and resolved collations. The prior explicit-collation clauses matched. The replay target's recorded and actual database-default version were both 2.36. | A predicate rendering difference persists after the logical index rebuild. Cross-version collation equivalence and source-side operator and collation OIDs remain unproved. Require a narrow proof of the specific array operand, resolution and index metadata. |
| R10 · `postgis/db-0027` | One index predicate differs at the array operand. The other parsed index fields did not differ. | Require predicate proof and preserve exact key, method, collation, operator class and index property checks. |
| R11 · `postgis/db-0028` | One constraint and two indexes differ at the array operand. | Require independent proof for each definition, plus constraint validation and backing-index relationship. |
| R12 · `postgis/db-0009` · legacy Mozzart | Exactly 265 object entries differ. Existing relation ACL rules explain 231 and database default ACL evidence explains the database metadata difference. The remaining 34 owner identities are precisely the R02 identities, with three overlapping ACL rows. Each of the 15 historical routines kept exact captured owner and resolved grantor, grantee, privilege and grant option, and is a core PostGIS extension member in the recovered database. | Retain substantive owner and grantor failure. Reuse the R02 correction scope for the exact shared identity set and keep separate acceptance of the 15 historical routine grants. PG19 Mozzart passed its own matrix checks. |

### Confirmed mechanisms and evidence still needed

Four mechanisms were confirmed in this replay. Captured explicit database ACL defaults can equal restored catalog NULL. The same relation-level equivalence explained 490 ACL entries across R01, R02 and R12. Fresh PostGIS member ownership accounts for 34 changed identity slots in each of two archives, with six ACL rows also showing changed grantor identity. The three trigger definition strings differ in representation at the parser level. Trigger acceptance still requires matched catalog resolution and relevant enabled-state and effect checks. None of those proofs waives the candidate's FAIL outcomes.

The 38 constraint and index discrepancies are localized to array operands. The archive DDL probe compared captured definitions with emitted schema-only statements and matched ordered constants in affected array operands. Stripping the `A_ArrayExpr` source-coordinate fields `list_start` and `list_end` accounted for the apparent AST differences in the 11 affected entries where the explicit offset-stripping rerun completed. The separate ordered-constant check completed for all 38. The captured-to-restored comparison still detected changes within the array operand for the observed definitions after those offsets were removed. The evidence supports a change during PostgreSQL parsing or deparsing on replay, but does not yet prove the specific restored coercion or all resolved source operators and collations. An extra restored-array detail probe stopped with `NameError` before recording results. The primary comparisons, archived SQL probe and restored catalog shape checks completed. The first static cast probe also missed nested nodes until its traversal was corrected. The archive does not carry an independent historical catalog graph for every definition. The 38 array entries remain unresolved. The 68 database-qualified owner rows are confirmed substantive failures, and six of those rows also have confirmed grantor drift.

The historical wrong-image failures remain explained by duplicate or missing routine signatures and mismatched extension defaults. All four dumps needing legacy PostGIS restored with the reviewed 3.4.3 image and their captured extension inventories matched. No strict restore failure was attributed to PostGIS or collation in this run. The older `POSTGIS-01` and `POSTGRES-COLLATION-01` findings continue to require separate source-maintenance authorization. This replay used the pinned archive as its historical reference and did not query a production database. [Prior PostGIS and collation findings](DATA-BACKUP-03-DIAGNOSTIC-REPORT.md#collation-inventory)

### Legacy Mozzart routine grant verification

Each row confirms an archived ACL TOC entry. The owner and resolved grantor, grantee, privilege and grant-option tuples matched the captured routine evidence. The target catalog recorded PostGIS core membership for each exact signature. The dump carries the legacy core extension and ACL entries rather than separate declarations of captured member OIDs. [Prior source membership evidence](DATA-BACKUP-03-DIAGNOSTIC-REPORT.md#postgis-catalog-and-archive-reconciliation)

| PostgreSQL 16 public signature | Owner | All grant fields | Restored membership |
| --- | --- | --- | --- |
| `_st_concavehull(geometry)` | Match | Match | `postgis` |
| `addauth(text)` | Match | Match | `postgis` |
| `checkauth(text,text)` | Match | Match | `postgis` |
| `checkauth(text,text,text)` | Match | Match | `postgis` |
| `checkauthtrigger()` | Match | Match | `postgis` |
| `disablelongtransactions()` | Match | Match | `postgis` |
| `enablelongtransactions()` | Match | Match | `postgis` |
| `gettransactionid()` | Match | Match | `postgis` |
| `lockrow(text,text,text)` | Match | Match | `postgis` |
| `lockrow(text,text,text,text)` | Match | Match | `postgis` |
| `lockrow(text,text,text,text,timestamp)` | Match | Match | `postgis` |
| `lockrow(text,text,text,timestamp)` | Match | Match | `postgis` |
| `longtransactionsenabled()` | Match | Match | `postgis` |
| `st_asgeojson(record,text,integer,boolean)` | Match | Match | `postgis` |
| `unlockrows(text)` | Match | Match | `postgis` |

Farma's `st_asgeojson(record,text,integer,boolean,text)`, `st_hasm(geometry)` and `st_hasz(geometry)` each had archived standalone and ACL entries, matched owner and explicit grant tuples, and had no target extension membership. Farma's 15 historical ACL targets were members of core PostGIS and matched their archived grants. These checks cover routine identities and grants. They do not prove all historical binary-library or spatial operation semantics.

### Final correction proposed, pending the evidence gates

| Scope | Synthetic fixture and positive acceptance | Negative rejection |
| --- | --- | --- |
| Exact ownership and grantors for proven extension members and dependent objects | Restore a small PG16 PostGIS database in which archived extension tables, views, owned types and dependent column rows resolve to a fixture role distinct from the bootstrap role. Apply an explicit, reviewed recovery-only owner and grantor map and verify each resolved identity and grant tuple. Repeat for 3.4.3 and 3.6.2. | Reject an uncaptured owner, changed grantor, dropped grant, different grantee, changed grant option, or an object whose extension membership or dependency path differs. Never treat differing names as an OID-only change. |
| Routine and database ACL preservation | Reuse both legacy mixed fixtures. Verify the three standalone overloads and all 15 historical signatures individually, their owners, memberships and grant tuples. Verify an explicit owner-specific database or relation default against a restored catalog NULL. | Require strict failure on missing routine, duplicate standalone function, revoked or re-granted privilege under a different grantor, explicit empty ACL, different owner or ambiguous source NULL. |
| Array predicate and CHECK evidence | Build PG16 fixtures using only synthetic text data, explicit `varchar` elements and a `text[]` cast under controlled collation. Compare CHECK expressions and partial-index predicates through dump/replay, including exact operator, coercion, collation, key, opclass and constraint-to-index metadata. Remove only nonsemantic parse offsets in diagnostics. Assert the same truth value on NULL, both matching values, and an out-of-set value, and compare actual index membership. Adopt a specific comparator rule only after full source/target proof for the observed transformation. | Reject changed literal, cast target or domain, NULL behavior, resolved comparison operator, collation, key order, `INCLUDE`, opclass, uniqueness, validation state, or backing-index relationship. A matching sample or a matching unresolved parse tree cannot overrule these differences. |
| Trigger definition evidence | Compare paired spelling variants with the same resolved function and schema, event/timing/level bits, predicate, enabled state, arguments, transition tables and constraint binding in fresh synthetic targets. Verify identical INSERT and UPDATE effects. | Reject event, timing, level, enabled state, binding, argument, predicate, transition table or resolved function differences. |

Synthetic parser checks exercised a whitespace change inside `ARRAY[...]` and a FUNCTION/PROCEDURE trigger spelling pair, plus changed-literal and changed-event negatives. Both positive and negative parser expectations passed. SQL-level resolution and effect tests remain in the proposed fixtures above.

Retain the current approved image selection, strict TOC replay and narrow database/relational default ACL rules. No permanent comparison or recovery changes were applied. Before release, prove or retain failure for every unresolved array case, validate the ownership and grantor treatment under the exact image policy, independently review the correction and run hosted CI and a separately authorized acceptance replay including global checks. Continue the separate review, monitoring, recovery-key custody and production authorization gates in the earlier reports. [Earlier release gates](DATA-BACKUP-03-CORRECTION-02-REPORT.md#pr-metadata-and-production-gates)

## Runtime and disk

| Measurement | Observed value |
| --- | ---: |
| Locked replay through final preservation check | 1,413.407 seconds |
| Start through verified archive and manifest | 158.437 seconds |
| Longest per-database operation (`postgis/db-0000`) | 832.313 seconds |
| Local disk reserve | 80 GiB, plus the capacity helper's 1 GiB reaction margin |
| Projected extracted payload and peak recovery allocation | 90.701 GiB, plus a separate 10 GiB image import allowance |
| Free space at the start | 2,298.584 GiB |
| Lowest observed free space, sampled every second | 2,253.379 GiB |
| Difference from initial free space at the observed low | 45.205 GiB, including concurrent filesystem activity |
| Free space after cleanup | 2,299.534 GiB |
| Available host memory at preflight | 88.136 GiB |

The restored target bind and Docker image store were on the same filesystem. The minimum free space remained above the reserve and reaction margin. `data-backup-restore.service` was the only failed unit at the beginning and remained the only failed unit at the independent final check. Its existing failure receipt was preserved. The workload remained within the explicit container resources while active.

## Production preservation and cleanup

| Measurement | Preserved baseline |
| --- | --- |
| Checkout | `bc191c45f0fbe06de1e4485b8ed6ebe30c1a185b` with the two existing Compose edits and untracked installed `data-backup/`. Porcelain status SHA-256 `42f86b420659804c38bd668463ae5a1bce2d76352d3a9b85a441979c27a73f56` |
| `data/docker-compose.yml` | `763e1a75563a5f66a1117c5273327652f5f06557b0a6bf671d8908d53e4b1995` |
| `data/docker-compose.local.yml` | `7d804b01b1e1fd751139e5fc751e231c1ec72152c2c54889794a7df77ebf4617` |
| `data/docker-compose.postgres-new.yml` | `36dbc1ee7ee56b02bf88a78c5896063b66cf6d749409946b9aaf726179d7c19c` |
| `immich/docker-compose.yml` | `31d6a5958e3d7df59f10cc9f5fa3dbd8d0882c899a6073596d1444af75682bec` |
| Installed backup code | Aggregate canonical module-fingerprint digest `d5a7314cb24b20cf378e2a54d9228b79162cc6ecd64209e4b73f040c2e9089bd` |
| Installed backup config | SHA-256 `cb562c8d921cb09267b3440cc70bb04c9fc3f45eb6cb3aa06661353c045656f8` |
| Backup success receipt | SHA-256 `a59d654e4bc8956c1f0a5ad06324bf2d71ae6f8968ad46255d46e33a2e1cb9b4` |
| Restore receipts | Existing failure receipt SHA-256 `a8284bf9a9348e06299ba5628e9fff1cef6b9f70472ff33eca4d046b2aabe4bc`. Success receipt and restore report absent. |
| Protected archive set | 13 historical name/ID matches. All 14 listed archive identities, including the pinned daily, formed fingerprint `66581bd16de2c17b5ea8c4096204ab4e6cbefe705bf5d24528afe059cad6f049`. Protected inventory SHA-256 `79fd28b631123096b0a804cca3719221a2bcd621054cfef483f8d6a3ce862d03`. |
| Backup timers | `data-backup.timer`, `data-backup-restore.timer`, `data-backup-integrity.timer`, and `data-backup-monitor.timer`, each disabled and inactive. |
| Retention | Local and remote disabled. |

| Production container | ID | Started UTC | Restart count |
| --- | --- | --- | ---: |
| `postgis` | `429de7d1cae630d7c9c43eb4ecdb7da0d3c767e0b3620b17ddf853d8963ccbba` | `2026-12-05T06:48:20.787238239Z` | 0 |
| `postgres` | `469d3bd0b62a135098b43c7fb4b497ec039a7749744f4c9dcb3c0a12a5f84856` | `2026-12-05T06:48:20.875704049Z` | 0 |
| `immich-db` | `e68461fd653dee0b3a7723e8447b02bfaade5ff7d5d40bd5eee0737c056f15fe` | `2026-12-05T06:48:20.865519128Z` | 0 |

The before-and-after production snapshots matched for every recorded key. All three production containers were running with the same IDs and start times. The locked Borg snapshots reconciled all thirteen historical pairs and the pinned daily pair. The campaign left no container, volume or network additions. An independent Docker and filesystem check confirmed both campaign-imported image references and the diagnostic scratch were gone, and the shared backup lock was free. The earlier OCI build exports and pre-existing host resources were outside campaign cleanup. The report is the only committed file from this replay.

## Diagnostic instrumentation and commands

The main runner executed the candidate's existing extraction and restore primitives from the clean worktree. Two short-lived image-provenance preflight variants and the sanitized analyses were identified by their SHA-256 digests. The extra parser experiments did not participate in acceptance decisions.

| Executed temporary file or revision | SHA-256 |
| --- | --- |
| First import preflight | `a86ad20d6d16d60775b70e1d6aa5f46ee71a6030ae053651a57a778ab42227a2` |
| Locked replay and cleanup runner | `0e011de9e4d3f4631b859c32446d5c40db3fa6f897695dbfb38abdf4022cf6ff` |
| Catalog evidence helper used by the locked replay | `56969660d29c4504f70d2baf052ed2fcecdce837cca48ab3df21c25a55965e34` |
| Archived schema comparison | `0e458a70d694d7903ec99a217b98d09efc2edb4837f6cf9d82d3816513ff1581` |
| Archived owner statement matching | `cf252097d2d93e8bd9376424914d051fdd0c6c15e7c81e96d67096871546bcda` |
| Initial and corrected archived cast probe | `fc704065203fa003985531cc70352e30670749a58a096119324d6ee83a100264`, `6b9a2308a80d5511d0fd5288b273bcc70d1d2aa68c9868718086eb9b4763efb1` |
| Archived array operand comparison | `cc06c162eff0484daf28db98e0effc8dba0c63cdd08508a027f20cab24d0e682` |
| Archived parser-offset verification | `61fa4e2e4e92ffdf46c41b68e3c5717f43345eb9bb3fe1006fb139c2ec91fa90` |
| Restored definition and parser-offset check | `7ad8c7c018b99590ccde054c3d1b451077ae3998eb3acb3eb487bdab36854a96` |
| PostGIS member and dependent owner check | `1417683f0fb6f11bd645e0b900f9fa2c4958c0933fa7c5054dd1bb7a9f0a2574` |
| Extra restored-array detail probe that stopped before recording results | `06f4d4a622d310b587e400db45addcceacb5fe5f93133dfda0250307d07d7341` |

```bash
# Approved recovery worktree
 git status --porcelain=v1
 git rev-parse HEAD
 git merge-base HEAD f5bfb2aef49fdf54b661e7ea2fc2336dcf79d11a
 /opt/data-backup-venv/bin/python -B -m unittest discover -s data-backup/tests

# Temporary diagnostic runner. Its private scratch and supporting files were removed after reporting.
 /opt/data-backup-venv/bin/python -B /tmp/data-backup-03-replay-work.WcDx0A48/replay.py

# Read-only final checks
 docker ps -aq --filter label=org.avrcan.data-backup.replay=DATA-BACKUP-03-REPLAY-01
 flock -n /run/lock/data-backup.lock true
 systemctl --failed --no-legend --plain
 git diff --check
```

## Sanitized discrepancy identifiers

An identifier is the cluster, dump token, and the displayed stable token for the object category and captured identity. The tokens cover all 599 changed object entries. A group shares its captured and restored evidence classification, correction scope and positive/negative fixture from the reconciliation tables. Database-level ACL differences have the database token and the field `database_acl`. The ACL counts below compare explicitly recorded grant tuples. Where the catalog proves an equivalent implicit default, the effective grants match even though the recorded tuples differ.

### postgis/db-0001

- 1 index entries (definition_or_flags) with AST IndexStmt/whereClause/BoolExpr/args/A_Expr/rexpr/TypeCast.

  `95ba72ac586ea0078658`

- 9 relation entries (acl) with captured explicit default equals restored catalog NULL under existing rule.

  `9e0a52fd99b4f1017a38` `207cf57b37af0a4aa04c` `8e71704a9cda8a427aeb` `9a422b4b5612fca66c5b` `a6df8f74033d0ddb6135` `8c261dc5b666a03252b8`
  `4e1bfda3aaa2fe7ebace` `a7dedb5cb4d533053a1f` `f449ede028dfb94e7235`

### postgis/db-0002

- 19 column entries (owner) with owner identity differs.

  `a498cffea71ec74df6ad` `7727293e4f034faad3d6` `e33ef2b88502403a9a95` `7c8a58fbd0a02cb042aa` `83cc1f4cfc2f419b68a2` `a015c8a3a005f7e1018e`
  `1cbf63f879ea8b1476eb` `e3b73eb58881e7333804` `d70380fa0d531071c963` `28021b7440d70f780e79` `19ae1629067868dc7e23` `27782821eb1dc99c26b5`
  `136bdb68c5f56dce0e6f` `4ac26587d3990158fa08` `edcd2ef8d3b0cda7fcf2` `250d5213b45d5a886352` `24c95ee3dc8a2b7b3f1a` `a24221f4b8b05c3b70c8`
  `7df83a5d0acceec0bbe8`

- 2 constraint entries (owner) with owner identity differs.

  `be9a59414edac780857f` `17831254de8af75139b2`

- 1 index entries (definition_or_flags) with AST IndexStmt/whereClause/A_Expr/rexpr/TypeCast.

  `7de4f0125014ad2e7738`

- 1 index entries (owner) with owner identity differs.

  `895d78c41ce3ee6830bf`

- 250 relation entries (acl) with captured explicit default equals restored catalog NULL under existing rule.

  `7af5c7f6ea3bbe6b2ccb` `4b70809bc9ead9156155` `f21ff699e278980841e4` `4a00356c46caa11b1c2c` `5e956dc66421a6b0106d` `ec3d75b59967b0028918`
  `9a79e849eeed73ffc1dd` `3b005ac426f3188195cf` `6d5bd71a238d3a9618c6` `53ea41bde96fbddd7ece` `ee115d32ead8d1f4c503` `f6f0dc68783fc8f945ad`
  `6c3150ff8beb8018632e` `ed4e24f0caefda826bdc` `4395f32f187e0471d113` `7c03d4a58dee3719c54b` `6317e534407e3d60f258` `53b95c9053159874eb45`
  `f5ade35358ef5ce59e5e` `cc0b736632b121e76de1` `53817a9c617ac8f96dfd` `b7310b9aacd88f864e2c` `5994dfb43280cc57e998` `b301dfb513e6bc105fc8`
  `6fca4a1cfd816fcccb80` `dc993e0bdba07f28ce00` `8ac23572bec111ba05be` `271a20dd6652101b4ea8` `97df6d83100829c35864` `5e5cd9b80493a7f4b9f9`
  `732907e5d1ae187902b0` `0f67ded397e306bee36e` `f733f3f937cc096ebe25` `49f97c2283ba1796ead5` `ab81aef5c39fe2180138` `ec04eb67ca47c576ff12`
  `456f245f67faf34ea4b8` `068fa8ac99cdb2e1bb21` `5dde06b034204cd6c334` `e96d64dce5fc52ea8758` `e6e4b13ff099854d2586` `4441e03565e7d24a7aa8`
  `3419a3d352c3889687f4` `3797f6be4248fa3cecee` `8e48d99babc96d12c0cc` `15bad530aae0b4ce8ff9` `92eb45604552e2c5b7cb` `969614cfc45d6398d898`
  `37c560a32e31b0904f3e` `ace180c4d2b59573ae21` `fd961b0d91c66ae16b5e` `0faab09b085dd39e229a` `d338a38e711f28af500e` `bd7d01f88262ba48baa8`
  `3eaa643fc9447f4b2296` `15c156c9efe9f72d1d0e` `4cd4b8affca7c8fa915d` `b66b3c86dd8dd05d519f` `a930d9a9a0e9f82cb97c` `3d6826bd0822e004d500`
  `b3afca9ddc9ac3fb0f7b` `849b5aa3b92d93e18ffd` `bd6f3bd473f9aea58894` `5026a33040173704b2d8` `cb42c7905d5a20636a10` `1c1097fca3b9a5f64f3b`
  `7c71bc99beda15b9da86` `e73c5af8e896833c3be8` `be2accb72d72a4514aa7` `745064338d2cfaa36238` `576d969989fa8b3a58da` `1b2456bccb3da48ddab1`
  `d8e71f1520e60375e7f2` `c9901ab8e307725a9a57` `0fa1089d2a65cef582da` `9f615456ba27c0f5f2f3` `b52140cb3f6f4d60a930` `54fd7ccdb896ea6639e5`
  `36358c266981ba6d338d` `4b76f70cf76e45ff940d` `c9d725fba6b68560134c` `eaa608f64df4d8bdbc9c` `e9e609d559a249cdbce7` `4ba22166f634f8ea3185`
  `50f53e81ea8c502287bb` `99362768a7a55c7dea64` `91ea86e174bf8a715457` `2bbb5cd799ce84524a67` `f46142895585ee5357b1` `b2fe888167b6c7004664`
  `402b0ddaebf88d76d8ca` `644e2097144ebff0d03f` `389db3bff9dcea5d0a4a` `2b1b1e0573a2ad377a8d` `f49cea9131b9d4ce3bfc` `04746c1d67a7667a44f0`
  `04db11f1e4dbde0e12e3` `953eaf98032c3bc3c793` `05b42718fb90c0ee2e91` `3361938030b91b6742b5` `1d6bc3d877d373152ef8` `b645e5669c6b787653ce`
  `9c7ade04aa7f50583b03` `259cb9a579a12b22ddf0` `ae46231eb467fe97fb39` `572bf87d8395e4f2b70b` `a69f2e592461e092642d` `9fe3461d2305d6b5b886`
  `807fff51579eaba6f2f9` `f48236ad14d23f0a67b2` `8aa16b752e43e324f2f6` `cd8ae4be0b9d3a728ba4` `00b3e57730cbdf01c0be` `2ca1a7f57933b75f998c`
  `58d36d6c38c1136ea7db` `392e5ef86e4dcc0930ee` `f93b42db316e12ceb168` `4be646774a8e1ca9e0e5` `ffe0446f2e24a1348a15` `da0dd773639bd4381126`
  `b5b6b019ee63a75bb6ed` `83966cc68c720a7026b3` `08b85d10a49a380c82ad` `042f18a8e787be9de06c` `b06c90e188543b6c815e` `24a0fc9c73d54ca62483`
  `79d052e77cf3b4474c04` `338ab5b02e4eca223d4b` `862283dd23fd78ae8f9e` `e4447fb5a11da3aba2d7` `63cbead699e38686249e` `0b0e60eb750542c0173a`
  `4a0aca4441c061fdb10b` `4707370648fb75d3bea4` `4616e60a0e834ad4d2e0` `dece450d3ef43670e13d` `38f14f8d40f40bde2b15` `529a5ac2e8765fd3faec`
  `87a94cb3eb8a50c014f7` `90a4897eac234a78ba94` `b9e8fe5f492ed0fcd59f` `5a27f1dcc822f2c5ac5d` `a6c02b5e7b41848c3246` `7fc1eaa776864b0f41ba`
  `c9a4ec4ef750445a78a4` `8ef20da9996ffeac5649` `a9e353299ef602b589ff` `ed78d1facf46de07ffea` `b1c37d1ac3bddc1c5215` `82502cfd226ceb8f4d21`
  `f79fcfda2cbd85ebfe99` `a9452d156ee97a9106dc` `4bd18fe66761b9754b18` `af99df578d09ad9d00a5` `3687cba61f765c0fc708` `8f29d3c5ba43ace74447`
  `5bbd32d93ca340b65f2c` `aa3b58d528ff146b4643` `49c19b1fd6dcd7a9955f` `39d308ecd1fd747d7baf` `11a4bea1665573e2ac44` `c81aef745f1dd45433ee`
  `fb024c2023f7e5cd5cf4` `e44e6cb094cfeac33cff` `63cedd27780a9f45841e` `d21ef8a9f30677549982` `c7df3c7058a9d19bcd03` `e45a5d019d7a9a4174d0`
  `fe059fc71a1766bf59d3` `a6ac9bb71da26223d8b8` `30390e0d4e6903448168` `e0bb21b79eba35b50529` `2c4f4a690be29af99bfe` `a74cd76136fd24ab11f3`
  `2884cb5d1b064e600319` `336aa18d907cbee29aa3` `71b2575534bfe20fa89b` `8e793532331c39e904ac` `bd173ac7776e71ee90f9` `107e8ccf4e9354ae085c`
  `f40f636f532c761a28cb` `1a2f05a937e97cb845bf` `55d96b0c2ec7e93fda67` `b5c5e10ace8828711578` `23e57531f95922d56e8b` `7004a4e77070e63f05ab`
  `301b6f91e17a408d8059` `8cff9260c0b73d22d5f3` `13c2054f7d46001565bd` `b9cd189d7276d54eb1aa` `3840c5c31693ea9bb253` `41c1fca2db94f48033fd`
  `27c47a1c425c18a25a56` `ef7ba015d9d802595eea` `877c54f2a47bee2c71a4` `b80ea5d7dfb000bfc65c` `5a3e4fa991c0d6b0834c` `3dcb7863622f3b1f9a3b`
  `bbd74f9339f5fb83f284` `cd861cfec449db82f267` `d1e1b81463c90c561fad` `d3dd8a5b28a413e1087f` `569a0b8700cf948107e8` `353355018021b41576e3`
  `df6a8ce96cc6ed3bc640` `71612202df52feff34ac` `31f3dc3f0ccc62617ba7` `1b435b9c19ea5a5be441` `dd44b42d251db4e1087b` `094d7aaa3dd93eaba4bd`
  `4824df4ef468d4e16236` `aa036424ac10828b6c8e` `db52adca13bf6c630726` `01d6a8a126bb7040408f` `4ca797bb5c84667d999c` `45b697a1ed33d7fd0637`
  `4b3ef14e0b1574e5e6e6` `0a8c52e81030e4702f26` `9d0fd542928ba0d8e06d` `1b3e6aac7d9526bf6442` `c63a15cb93623c287ed6` `2e5ce18ca41c6045b70a`
  `78807906d80eddcde932` `53ee208b2f950a305816` `07042c4298ed3158efec` `892d72ab8c4e32aa2dec` `65e7708e6cfe26be3f8a` `85106919e5c6383517f2`
  `46e48ad934cd5ce2cf17` `942b4f0dbb1a48e7c32d` `3544b9175d926bbabfb7` `e86bb2cbd9975f42e97a` `c8f1db2e3f363b67558e` `35925be47fd6727e51ac`
  `f84064e8dc7ee5c80276` `6ef8184e351d0e7315aa` `a76a79337b0dcecba934` `433fddb90d376f274366` `2f404401c15b9fecbf3a` `eca25cdcb521b1910692`
  `ff3cd0f0d2bd973efe89` `32300061eb0810a16983` `4a9897ad0c24c735cb5f` `9c74bd88897f46e2b790` `afe731be964316fd6d05` `66215d5353e2104782c4`
  `f90eb08758097c8487b7` `b71dcb79bb830b080bc0` `952336fa8967cbe39a63` `0ec4fa1621fad0a11ba4`

- 1 relation entries (owner) with owner identity differs.

  `1a599f5d2e2be8dcce35`

- 3 relation entries (owner, acl) with owner identity differs.

  `55d4cbe82b5727d22468` `b7a5be0b28f3a2caf697` `7eb737f00b9b52d6f725`

- 6 type entries (owner) with owner identity differs.

  `77901bc9c01d6b4d597a` `b9167cad79611df90b0d` `4801eb442162d011274c` `4a2f699ca9a67ac76d0e` `cf746302a2f489cad268` `ac57407b1eaac50b86c3`

- 2 view entries (owner) with owner identity differs.

  `9787ac586ce60af0b845` `e01158498c09971800b1`

### postgis/db-0006

- 2 trigger entries (definition_or_flags) with identical unresolved SQL parse shapes.

  `befbb7621bf6af5b6bae` `53c2499e56a46dca2140`

### postgis/db-0009

- 19 column entries (owner) with owner identity differs.

  `a498cffea71ec74df6ad` `7727293e4f034faad3d6` `e33ef2b88502403a9a95` `7c8a58fbd0a02cb042aa` `83cc1f4cfc2f419b68a2` `a015c8a3a005f7e1018e`
  `1cbf63f879ea8b1476eb` `e3b73eb58881e7333804` `d70380fa0d531071c963` `28021b7440d70f780e79` `19ae1629067868dc7e23` `27782821eb1dc99c26b5`
  `136bdb68c5f56dce0e6f` `4ac26587d3990158fa08` `edcd2ef8d3b0cda7fcf2` `250d5213b45d5a886352` `24c95ee3dc8a2b7b3f1a` `a24221f4b8b05c3b70c8`
  `7df83a5d0acceec0bbe8`

- 2 constraint entries (owner) with owner identity differs.

  `be9a59414edac780857f` `17831254de8af75139b2`

- 1 index entries (owner) with owner identity differs.

  `895d78c41ce3ee6830bf`

- 231 relation entries (acl) with captured explicit default equals restored catalog NULL under existing rule.

  `d4afbf78d3f23cd54508` `636a44d63e5ab0b4265c` `53817a9c617ac8f96dfd` `b7310b9aacd88f864e2c` `faabf59c502239c3e6d0` `24217fd32ea64adb191c`
  `c1f5cdecaf8f7b1c5bb4` `819e67b9d8f0b69bf7e4` `807443f4786d61c0d75d` `d88ef1c22712b4c8790c` `1a68e7eb76013af320a3` `af551e421edcd76d0985`
  `ef04f3ff52c35753a724` `fee8568c3cd9b0e567dd` `d6cf12a4bed81632d547` `3c581aa7cfe6b83895eb` `5b30f645d853de2ea675` `5df4272172f7ae769878`
  `fcd41b6b5142fd2ed995` `884fcd86ee76e0213518` `41ca015aed093c9f5301` `233a9922a7691bd17807` `1f10bdb5ba6c23224d8c` `d11abb039740d3e85718`
  `23762105958d3725e0a0` `57bfe924e4abc1ba09ac` `a470b57dc28e2a91d90b` `50cc6d42c2efffd64f44` `b435a30a0f3d79e86e52` `a4e476737e9a2864efda`
  `9fa7a723884c91d22da4` `49c9daf6916e0a5bb92c` `84a7ccb904124664d7f7` `ab2af585f4f77c5d1c4b` `cb42c7905d5a20636a10` `1c1097fca3b9a5f64f3b`
  `7c71bc99beda15b9da86` `e73c5af8e896833c3be8` `be2accb72d72a4514aa7` `745064338d2cfaa36238` `576d969989fa8b3a58da` `1b2456bccb3da48ddab1`
  `d8e71f1520e60375e7f2` `c9901ab8e307725a9a57` `0fa1089d2a65cef582da` `9f615456ba27c0f5f2f3` `94b083a1ea47dac0c65d` `f4575b74465a5f249ed4`
  `3105368fbea89ea2310c` `31066d74930d7a3e7d9d` `6834ef863c23e12d1a89` `8049d08742c2883dadce` `54f5f632b2c4b60aca96` `3990c7a6a565f32d5b57`
  `cfd40b0bdb5d674d689b` `058a6feaf77754ff5fb6` `69813ef52834f4be4f9f` `7b4c3ff1879f4da0d4e3` `2541dce802fa360cc3e9` `07ca3820850dbc9bc39e`
  `355b543541937b504e09` `22ccd8bd553d9020b750` `de0186c101235269fc45` `ba7e349c11f7b75d780e` `6e9f43b03cbabea363ac` `cb384702b90a27f7e65a`
  `4c2f03cdb976bc5aa107` `5fef060231639b24d2b6` `a295d79bfea87a0e7c5f` `651729c043c29aef8452` `2210a87c915e11852fc8` `5d96ae34d00342c48852`
  `a49ca705c0de5a07bd27` `583105a276034388078b` `c22aae988b3a6edef751` `f247a8d18dc64fb92b42` `75d90bb8f188eaea6357` `209445b309c000e42549`
  `d78758cb743f06430540` `e43a899b9ce669eb7994` `b3a418f88160e2792841` `5581e63d60ae767f2d15` `b52e31c72c6c0d6b648d` `73c29f340f5838f566c2`
  `e8fcaf69c08340d6aa5c` `8c5de0ece2e1ae61e69f` `b596166940198b6406bf` `54a8343a4a70b2203d25` `407580b77e73f3967908` `ce41861a93367553007c`
  `af5c901b34842f40f9e0` `56236bcb81223f05fdf3` `f4e0dad5593a46cbfab4` `4afacc69669cb4877be5` `7813f61e534c23ccd987` `1318d6e10f9fe138b15a`
  `11bab15b0899451c3193` `759f9a7d2aa5ec2cd5f9` `d80ee4a133be9d18154f` `914a46d8138735402d94` `25e3ad85cf8325847460` `f89ace1f8089d8908787`
  `201eef0babb8d98a8af2` `1fea8fb6f168b2f75de5` `63947f077efd76c8b7bd` `dea60dd4b6faadde95f6` `dd12ae67949a6580f987` `78c979a57f645ef5ece1`
  `8e8aed1cc719eda73d02` `003da99ecdd8ceab3cc1` `07a5902b7c3f499302f4` `67c541fff12689956aef` `807fff51579eaba6f2f9` `f48236ad14d23f0a67b2`
  `338ab5b02e4eca223d4b` `862283dd23fd78ae8f9e` `e4447fb5a11da3aba2d7` `63cbead699e38686249e` `0b0e60eb750542c0173a` `78abe1e5a775807551a9`
  `4c8945ab39e4f7f8a23d` `6d4729b8cc46274d9830` `0c370f1e26166f2e70a1` `3305e5b3dcaa8b183131` `c027e139423a18ed7a0b` `a6ed31001fc88591e3e3`
  `ff84a765548c84f1b8ee` `c9f27fe1dfc950517c25` `f977a71278f2348e2aff` `8ba859b50540cb419745` `48f4b903c098ad5f8afe` `f019a397254e117e62f8`
  `7b620b26e0aadf40570c` `423a783444c4ba1812e1` `dcd50f5f3a39d3008183` `9d5b23d148fff7bd64a0` `925ef92d605abafe14c0` `5e35b89f9a94af2827a9`
  `094a3f429f0176432407` `353770f1ca98c5aec5e3` `bec2a7b76cd20138c7ff` `8e1dd578e140ec75daae` `5cd359f6e8083ff85e31` `2d604636f2afaddc1b65`
  `009565836824093be19c` `33520a0d8a1ef89f798a` `a20dd75fd398bedc0f51` `a8d2e35a7952c13abe0f` `f01680a7f1fd21b2e8aa` `3d85730fa7f7311866bd`
  `6b8897f522f8bfb0669d` `79b1bdc062880ae19c28` `d6c2dfd7f943de492d60` `fd4b26161f548ddd35f6` `9b60855f0398507e51bb` `22688ea6724ef01fb4ff`
  `f3670c4c1b53b2cdc72c` `8e203dd9e220c9347f89` `ace16d1d345d0da66331` `0a5e12b03decda4510c6` `a4d7a878e78e750a9752` `132e65fd7ebf6d7b89b8`
  `f7097f9a5c7e3e46f4d8` `b666a13350aa8dc6bbcb` `38bb4f733396c6537e1b` `703c1b3e767e99a5c892` `5eb0bb9ec590b853fcba` `4702caa47b1e5018ce5a`
  `325177e17eb221bf9521` `54c123d56f03959a6112` `7fe7a1b893dab81d26b9` `4dc410bc95407dd07e06` `091b3fb89d72d1f5bc5d` `cafcc915806d3381a9e2`
  `d28365c8e70f31d99b10` `911f73d37d2ce4811e2f` `70011077a04f9c2702ca` `71ad753cc71397e5d1bf` `673afa310bb3eb2bb644` `66ab18cdb6a07db8cf66`
  `0a003973ff4da8952136` `7192152fe80902f7d178` `ae3698079f2684df7cf1` `c43bee7d17111eba838b` `910c299ddbfed48e4549` `6866ef0f4a86fa1fc1d3`
  `bc1b25e2c674d50b887e` `102718a37f1aa91721d5` `0644a34f89cf8b75d47b` `5f7ff38bf6519d729a2b` `96753f9e9f61bd4b29db` `94a77218d1a8c2127696`
  `6e7cc1bba274363b4837` `ce59b82f2c8767a48910` `7cbd441c7ab88cd6103f` `f0d9d7197cdacafc5b4d` `e0bf798b00205b9a4a23` `3f0563ff6e884f7bc47d`
  `1751e08c9727017a68bf` `1f81e086f00d003900fc` `4ca8b58acf4ab2bb5f11` `e608cf87067332230eae` `fdb041bf8cd35c7df3fe` `d31a6484fece397807ad`
  `aee6c8b2d395a1550108` `2ccc4a809123991cd351` `a19fd778787fdc2ab133` `ccb37375326ec0e26aa8` `61e047f5779c74cdae0b` `d67f336d25be3e5ea584`
  `ed0641110766e528efb3` `601dd0110dc65076a5df` `15548ab69f79ca0e589a` `90cffd44391904b8816f` `b458d7c70b73c58a2c39` `982e80f1b6539543455f`
  `d82cde719d70ad69a4af` `b793d3ec6c04e4c86799` `0694eeb77462fc986633` `158f2e5039d9eaf9934e` `99fe643df945f60b1958` `13614b50b5413de3afc1`
  `8fbb93db61d747329578` `ef0a5369e5af4d514399` `5cd3867133b7d30c145c` `58c7d366f87f51726540` `d6943cf24a19df296002` `59f3962a6953c6ac67da`
  `e6437d0437632f2a1752` `7e8fbaa037baaba046fb` `4334f56e12058c373e47`

- 1 relation entries (owner) with owner identity differs.

  `1a599f5d2e2be8dcce35`

- 3 relation entries (owner, acl) with owner identity differs.

  `55d4cbe82b5727d22468` `b7a5be0b28f3a2caf697` `7eb737f00b9b52d6f725`

- 6 type entries (owner) with owner identity differs.

  `77901bc9c01d6b4d597a` `b9167cad79611df90b0d` `4801eb442162d011274c` `4a2f699ca9a67ac76d0e` `cf746302a2f489cad268` `ac57407b1eaac50b86c3`

- 2 view entries (owner) with owner identity differs.

  `9787ac586ce60af0b845` `e01158498c09971800b1`

### postgis/db-0016

- 8 constraint entries (definition_or_flags) with AST Constraint/raw_expr/A_Expr/rexpr/TypeCast.

  `33b964422e3fa47baf28` `f4c75de583512203f5ca` `6e65f84aa14eeb62d769` `e87102cacf9ef3ea0923` `c140967e6c3f1b19ffdc` `7c00b048eebbf8899d6a`
  `8be4f4117dce4e252f19` `25c43eeb0acf5cb9493b`

- 1 index entries (definition_or_flags) with AST IndexStmt/whereClause/A_Expr/rexpr/TypeCast.

  `6f589fb0517a08296090`

### postgis/db-0017

- 8 constraint entries (definition_or_flags) with AST Constraint/raw_expr/A_Expr/rexpr/TypeCast.

  `33b964422e3fa47baf28` `f4c75de583512203f5ca` `6e65f84aa14eeb62d769` `e87102cacf9ef3ea0923` `c140967e6c3f1b19ffdc` `7c00b048eebbf8899d6a`
  `8be4f4117dce4e252f19` `25c43eeb0acf5cb9493b`

- 1 index entries (definition_or_flags) with AST IndexStmt/whereClause/A_Expr/rexpr/TypeCast.

  `6f589fb0517a08296090`

### postgis/db-0019

- 1 constraint entries (definition_or_flags) with AST Constraint/raw_expr/BoolExpr/args/A_Expr/rexpr/TypeCast.

  `05e40f1f8ff7f2525216`

- 4 constraint entries (definition_or_flags) with AST Constraint/raw_expr/BoolExpr/args/BoolExpr/args/A_Expr/rexpr/TypeCast.

  `8c9b04f9c0d557a584d3` `46dddf2149c8609b09fb` `2b3f280f12f458ba63db` `e97d8be0d8d130478257`

- 1 constraint entries (definition_or_flags) with AST Constraint/raw_expr/BoolExpr/args/BoolExpr/args/A_Expr/rexpr/TypeCast, AST Constraint/raw_expr/BoolExpr/args/BoolExpr/args/BoolExpr/args/A_Expr/rexpr/TypeCast.

  `50f12bf4c2751cf7e17d`

- 2 index entries (definition_or_flags) with AST IndexStmt/whereClause/A_Expr/rexpr/TypeCast.

  `d4f31019cef79dd56943` `047d4c72b06b50e60951`

- 1 trigger entries (definition_or_flags) with identical unresolved SQL parse shapes.

  `76a36af648a69694f2a0`

### postgis/db-0020

- 1 constraint entries (definition_or_flags) with AST Constraint/raw_expr/BoolExpr/args/BoolExpr/args/A_Expr/rexpr/TypeCast.

  `8c9b04f9c0d557a584d3`

- 2 index entries (definition_or_flags) with AST IndexStmt/whereClause/A_Expr/rexpr/TypeCast.

  `d4f31019cef79dd56943` `047d4c72b06b50e60951`

### postgis/db-0025

- 1 constraint entries (definition_or_flags) with AST Constraint/raw_expr/BoolExpr/args/BoolExpr/args/A_Expr/rexpr/TypeCast.

  `d3925110bf9a524fae26`

- 1 index entries (definition_or_flags) with AST IndexStmt/whereClause/A_Expr/rexpr/TypeCast.

  `cffda09f6d9eab47f173`

### postgis/db-0026

- 1 index entries (definition_or_flags) with AST IndexStmt/whereClause/A_Expr/rexpr/TypeCast.

  `69eda25f92bb4e1d358e`

### postgis/db-0027

- 1 index entries (definition_or_flags) with AST IndexStmt/whereClause/A_Expr/rexpr/TypeCast.

  `047d4c72b06b50e60951`

### postgis/db-0028

- 1 constraint entries (definition_or_flags) with AST Constraint/raw_expr/BoolExpr/args/BoolExpr/args/A_Expr/rexpr/TypeCast.

  `8c9b04f9c0d557a584d3`

- 2 index entries (definition_or_flags) with AST IndexStmt/whereClause/A_Expr/rexpr/TypeCast.

  `d4f31019cef79dd56943` `047d4c72b06b50e60951`
