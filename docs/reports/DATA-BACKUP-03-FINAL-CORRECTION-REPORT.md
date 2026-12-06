# DATA-BACKUP-03 final correction report

December 6, 2026 UTC

**FINAL CORRECTION COMPLETE — EVIDENCE V2 VERIFIED — PENDING INDEPENDENT REVIEW AND HOSTED CI**

Owner authorization was `DATA-BACKUP-03 FINAL-CORR approve`, covering FC-01 through FC-20. The worktree was clean at the approved starting HEAD on `fix/data-backup-postgis-recovery`. Its resolved merge base and all listed implementation and diagnostic ancestors matched the approved identities. [Issue #2](https://github.com/avrcan-stacks/data/issues/2) · [Draft PR #5](https://github.com/avrcan-stacks/data/pull/5)

| Revision | Exact commit |
| --- | --- |
| Approved main baseline and merge base | `f5bfb2aef49fdf54b661e7ea2fc2336dcf79d11a` |
| Forensic diagnostic | `0fce9bfe9b26cee2d5c5aabc3bf104b7fa7ea95d` |
| First version-compatible correction | `7269fb788023bb189cf12e302a842645090ffd9d` |
| Last independently reviewed and hosted-CI-green implementation | `ae59197756c4d9fbc9a129d98a301590adafd347` |
| Comprehensive replay report | `9d79ca08b3ebe1a578be04be374c6c90827af486` |
| Final diagnostic instrumentation | `862767a64a866b2317bccbfc82f2a3db613955a7` |
| Final diagnostic report and starting HEAD | `f0fe2eeed53fb90097bd216b92e292a0b9d1f643` |
| Final implementation | `2c1ccf9f228a0a0f66b3e424b381f4467582fb5e` |
| Report | The subsequent documentation commit containing this file. |

The five preceding reports establish the historical 39 strict restore successes, 27 complete verification successes, twelve known evidence failures, no newly failing or untested databases, and passing cluster-wide checks. Final targeted work identified a missing `Counter` import, 38 equivalent target-local rebinding results with insufficient independent source evidence, three representational trigger differences, 68 reconciled owner entries, and six ACL rows with 48 changed grantor tuples. This implementation used synthetic databases and disposable repositories. The historical production measurements are carried forward. [Original diagnostic](DATA-BACKUP-03-DIAGNOSTIC-REPORT.md) · [Correction](DATA-BACKUP-03-CORRECTION-REPORT.md) · [CORRECTION-02](DATA-BACKUP-03-CORRECTION-02-REPORT.md) · [Replay](DATA-BACKUP-03-REPLAY-REPORT.md) · [Final diagnostic](DATA-BACKUP-03-FINAL-DIAGNOSTIC-REPORT.md)

## Architecture and changed files

| Area | Files and changes |
| --- | --- |
| Versioning and integrity | `data-backup/capture.py`, `offsite.py`, `evidence_v2.py`. Manifest member, mandatory bound envelopes, serializer, strict reader, and versioned readback receipt. |
| Source and recovery evidence | `data-backup/evidence.py`, `evidence_compare.py`, `evidence_v2_catalog.py`, `evidence_v2_nodes.py`, `recovery.py`. Read-only source and target collection, explicit catalog adapters, semantic comparison and failure classifications. |
| Faithful recovery | `data-backup/postgis_ownership.py`, `recovery.py`, `capacity.py`. Bounded member repair, in-transaction proofs, isolated execution, and watched private input for large transactions. |
| Tests and CI | `data-backup/tests/evidence_v2_fixtures.py`, `synthetic_evidence_v2.py`, `synthetic_recovery.py`, `synthetic_recovery_postgis.py`, `test_capture.py`, `test_capacity.py`, `test_evidence_v2.py`, and `.github/workflows/data-backup.yml`. CI also runs `synthetic_final_diagnostic.py` with a synthetic reserve. |
| Operations | `data-backup/README.md`, `data-backup/RUNBOOK.md`, and this report. Source and recovery guarantees, release sequence, installation and rollback. |

## FC-01 through FC-20

| Decision | Candidate disposition |
| --- | --- |
| FC-01 | Capture writes Evidence V2 with an authenticated format marker and dump-bound inventory. Readers validate V1 and V2 explicitly. |
| FC-02 | Resolved identities for type, function and operator references are derived independently on source and target. |
| FC-03 | Capture retains supported expression structure, binary and function cast paths, context and method, operand typmods, array semantics and collation. |
| FC-04 | Constraint evidence includes keys and referenced columns, validation, deferral, actions, inheritance, partition links and dependencies. |
| FC-05 | Index evidence includes method and handler, key and included columns, opclasses and families, expressions and predicates, ordering, storage, state and dependencies. |
| FC-06 | Trigger evidence includes function, WHEN, arguments, event bits, enablement, update columns, constraint linkage, timing and transition tables. |
| FC-07 | Named and default collation capture separates recorded and actual versions and preserves provider, locale, encoding and determinism. |
| FC-08 | The scoped owner repair is transactional and restricted to managed recovery for the three evidenced PostGIS parents on PG16.13. |
| FC-09 | Relevant grantor, grantee, privilege and grant-option tuples must match exactly. V2 also verifies independent source effective privileges for this scope. |
| FC-10 | The original V1 marker-free layout and prior proven CHECK and ACL comparisons remain supported. |
| FC-11 | V1 unresolved historical definitions retain FAIL. A recognized representation pattern can identify the insufficiency without changing the verdict. |
| FC-12 | Existing archive bytes, manifests and receipts are preserved. Synthetic repositories were used for this phase. |
| FC-13 | Production history was outside the execution scope. The 13-identity protection was exercised on both pinned Borg clients in disposable repositories. |
| FC-14 | No production payload or repeat historical replay was used. |
| FC-15 | The first authorized live V2 backup remains a separate release decision. |
| FC-16 | Complete verification of the new archive and all expected databases is an explicit release gate. |
| FC-17 | PostGIS upgrades remain a separately reviewed maintenance task. |
| FC-18 | Independent review and hosted CI on the exact candidate SHA remain pending. |
| FC-19 | Timer activation remains HOLD. |
| FC-20 | Both retention activation decisions remain HOLD. |

## Evidence V2 schema and integrity

The authenticated manifest still maps relative paths to byte size and SHA-256. It now includes canonical `EVIDENCE-FORMAT.json` with `{"format":"data-backup-postgresql-evidence","version":2}` and the complete deterministic `inventory.json`. Inventory objects use sorted JSON keys and a fixed rendering. Semantic collections sort by canonical identity, with ordered keys, array elements, trigger arguments and other ordered fields preserved. No archive reader executes V2 evidence as SQL.

| Level | Mandatory content and verification |
| --- | --- |
| Format marker | Exact marker name, format identifier and integer version. The authenticated marker governs the writer and reader contract. |
| Cluster | Existing server and database inventory, role and membership graph, tablespaces, and `evidence_version=2`. |
| Connectable database | Existing evidence for objects and ACLs, bounded data fingerprints, cron when applicable and the extension inventory. `evidence_v2` adds `version`, `database`, exact `postgres`, `snapshot`, `dump` and `catalog`. |
| Dump relationship | `dump` contains exact archive member name, byte size and SHA-256. The reader validates the pair against manifest and database inventory, after locked Borg extraction and archive identity verification. |
| Catalog | Constraints, indexes, triggers, partition identities and bounds, type and cast evidence, operators, routine identities, opclasses, operator families, collations, database-default collation and the scoped PostGIS member profile. |
| Offsite receipt | Existing archive and repository IDs, manifest hash, readback size and capacity estimate, plus `evidence_version`. The verifier compares the receipt and authenticated format. |

A missing marker with V2 fields, unsupported format, contradictory version, duplicate JSON key, malformed mandatory record, mismatched dump binding, or missing semantic subject fails closed. V2 does not use a V1 proof when a V2 binding or comparison fails. Future schema changes require a new version with an explicit compatibility adapter. The current expression grammar is allowlisted for PostgreSQL 16, 18 and 19 on Linux/amd64, with matching source and target `server_version_num`. Unknown nodes and layouts are explicit failures.

The adapters decode resolved server catalog nodes and resolve local type, operator, procedure, collation, operator-class and family references independently by namespace and signature. Relation/index/constraint/trigger addresses use qualified names and column identities. FK-generated trigger identities use the constrained relation, constraint, executing function and event bits. The internal TOAST dependency is identified by its verified owning relation. These forms survive independent OID allocation. Types include base and element identities, typmods, relevant storage and collation, and enum-label fingerprints in order. Constants use typed fingerprints with enum and supported OID-alias values resolved before comparison. Named C routine libraries resolved through PostgreSQL's package library directory are fingerprinted alongside routine definitions. This covers the named loadable file and the selected recovery environment still governs transitive library compatibility.

Constraint rows preserve type, namespace, columns and references, operator identities, normalized resolved expressions, validation, enforcement where present, deferral, referential actions, ancestry and backing indexes. Index rows preserve the access method and handler, attribute order, INCLUDE boundaries, expression and predicate nodes, opclass/support and ordered options, collation, uniqueness and NULLS NOT DISTINCT, storage, readiness/validity and dependency state. Trigger rows preserve kind and event/timing/level bits, enablement, function identity and fingerprint, argument bytes by digest, update columns, predicate, constraint and parent links and transition relations. Table partitions also carry resolved bounds, strategy, key expressions, keys, opclasses, collations and default/parent relationships.

The comparator permits the two display forms of a verified builtin `varchar` to `text` relabel. It requires the same resolved binary cast, already-resolved operand, resulting type, typmod and collation. The parser's implicit or explicit presentation flag is the only permitted difference for that conversion. Array casts and contents, enclosing expressions, function and operator bindings and logical metadata still participate. Capture preserves the display flags for review. Position fields are excluded explicitly by the supported adapters. No target recreation is treated as independent historical source evidence. [PostgreSQL relabel evaluation](https://raw.githubusercontent.com/postgres/postgres/REL_16_13/src/backend/executor/execExpr.c#L1451) · [PostgreSQL coercion display fields](https://raw.githubusercontent.com/postgres/postgres/REL_16_13/src/include/nodes/primnodes.h#L614)

For each used collation the evidence retains the named provider, locale fields, determinism, version, database encoding and actual runtime version. The special default collation is bound to the database-default evidence. Recorded/actual divergence at the source fails separately from a differing target profile. An unavailable version for non-versionless libc or ICU use fails. `db-0026` remains a historical evidence gap, independent of successful synthetic version-mismatch rejection. [PostgreSQL collation catalogs](https://www.postgresql.org/docs/19/catalog-pg-collation.html)

## Capture consistency and confidentiality

The exporting read-only repeatable-read transaction stays open across evidence queries and `pg_dump --snapshot`. Each catalog, routine-binding and bounded sample query imports that same database snapshot before querying. Source and recovery configure `search_path=pg_catalog`, standard strings, UTC, ISO YMD, interval rendering, bytea and float rendering. A local semantic-catalog fingerprint from the exported view is reconciled with a fresh post-dump witness. Cluster globals and inventory have their own before/after reconciliation. DDL observed at those boundaries invalidates the stage. The synthetic DDL test produced an incomplete stage, and the concurrent INSERT test proved that both captured evidence and the actual restored dump had the pre-insert rows. [PostgreSQL exported snapshots and pg_dump](https://www.postgresql.org/docs/19/app-pgdump.html)

Each database has an independent MVCC snapshot. Cluster-global objects, physical file/library state, sequences and external data have separate or limited consistency properties. The schema witness can miss fully reverted changes between its observations. Concurrent catalog work may time out or abort snapshot verification. Application-level access, cross-database atomicity, PITR, full data equality beyond the existing bounded samples, and dependency behavior outside the captured runtime scope remain separate verification concerns.

Archive staging and recovery extraction remain private. Borg encrypts the archive and authenticates the manifest on full readback. The existing inventory and expanded evidence are sensitive, including stored definitions and privilege information. Normal diagnostics carry only scoped IDs or tokens, categories and counts. Object text, function bodies, application constants, rows and raw stderr stay private. Runtime owner DDL uses three fixed qualified identities and a strictly quoted role from the archived role inventory. The large guard script goes through an unlinked, capacity-checked input file. This fixes a reproduced subprocess hang when a timed input pipe left its remaining bytes unregistered.

## Transactional PostGIS owner and ACL repair

The verifier runs the repair only after strict dump replay and compatible image and role/tablespace preparation. It checks managed, socket-only isolation with the verified scratch bind, exact PostgreSQL 16.13, exact PostGIS 3.4.3 or 3.6.2 in `public`, three specific direct extension members and the dependent object scope. The one available archived owner must differ from the actual bootstrap owner, and all 34 entries must agree with the documented relationship and definition evidence. The index is the exact `public.spatial_ref_sys_pkey`. Parent DDL is `ALTER TABLE … OWNER TO` for `spatial_ref_sys` and `ALTER VIEW … OWNER TO` for the two views.

The transaction checks that the original evidence and dependency scope still match before applying DDL. It verifies all changed rows against the archive, every other captured object against its pre-transfer evidence, the role graph, exact dependency fingerprint, bounded application samples and effective privilege decisions. V2 additionally compares independently captured effective privileges and dependency facts from the source inside the transaction. V1 uses the exact archived ACLs and role graph where they establish the required authority. The only approved ACL rewrite is to the archived owner grantor with the archived grantees, privileges and grant options preserved. A wrong role, changed grant or unexpected dependency fails before commit. The fixture injects an extra grant after transfer and demonstrates rollback of the complete transaction. Normal acceptance compares the restored target independently after the repair commits.

The affected two database-qualified sets each contain 19 columns, two constraints, one index row, four relation rows, six types and two view rows. The complete owner register below applies independently to `db-0002` and legacy Mozzart `db-0009`, giving 68 identities. The same three parents and six ACL rows are tracked in each set as indicated. Historical owner and bootstrap tokens are `ba280d62fd836d3ae336` and `957f5b088667eb4a1af7`. The SELECT ACL grantee token `2a14946e48cf5b3b0eac` is the diagnostic serialization of PUBLIC. Seven owner ACL privileges and PUBLIC SELECT per row account for the 48 changed grantor tuples. The V1 mixed fixture reproduces these counts using ordinary synthetic roles.

| Safe object token | Evidence kind | PostGIS member | Relationship |
| --- | --- | --- | --- |
| `1cbf63f879ea8b1476eb` | column | `public.geography_columns` | parent column |
| `7727293e4f034faad3d6` | column | `public.geography_columns` | parent column |
| `7c8a58fbd0a02cb042aa` | column | `public.geography_columns` | parent column |
| `83cc1f4cfc2f419b68a2` | column | `public.geography_columns` | parent column |
| `a015c8a3a005f7e1018e` | column | `public.geography_columns` | parent column |
| `a498cffea71ec74df6ad` | column | `public.geography_columns` | parent column |
| `e33ef2b88502403a9a95` | column | `public.geography_columns` | parent column |
| `55d4cbe82b5727d22468` | relation | `public.geography_columns` | extension member |
| `4a2f699ca9a67ac76d0e` | type | `public.geography_columns` | row type |
| `77901bc9c01d6b4d597a` | type | `public.geography_columns` | row type array |
| `9787ac586ce60af0b845` | view | `public.geography_columns` | same relation |
| `136bdb68c5f56dce0e6f` | column | `public.geometry_columns` | parent column |
| `19ae1629067868dc7e23` | column | `public.geometry_columns` | parent column |
| `27782821eb1dc99c26b5` | column | `public.geometry_columns` | parent column |
| `28021b7440d70f780e79` | column | `public.geometry_columns` | parent column |
| `4ac26587d3990158fa08` | column | `public.geometry_columns` | parent column |
| `d70380fa0d531071c963` | column | `public.geometry_columns` | parent column |
| `e3b73eb58881e7333804` | column | `public.geometry_columns` | parent column |
| `b7a5be0b28f3a2caf697` | relation | `public.geometry_columns` | extension member |
| `b9167cad79611df90b0d` | type | `public.geometry_columns` | row type array |
| `cf746302a2f489cad268` | type | `public.geometry_columns` | row type |
| `e01158498c09971800b1` | view | `public.geometry_columns` | same relation |
| `24c95ee3dc8a2b7b3f1a` | column | `public.spatial_ref_sys` | parent column |
| `250d5213b45d5a886352` | column | `public.spatial_ref_sys` | parent column |
| `7df83a5d0acceec0bbe8` | column | `public.spatial_ref_sys` | parent column |
| `a24221f4b8b05c3b70c8` | column | `public.spatial_ref_sys` | parent column |
| `edcd2ef8d3b0cda7fcf2` | column | `public.spatial_ref_sys` | parent column |
| `17831254de8af75139b2` | constraint | `public.spatial_ref_sys` | parent constraint |
| `be9a59414edac780857f` | constraint | `public.spatial_ref_sys` | parent constraint |
| `895d78c41ce3ee6830bf` | index | `public.spatial_ref_sys` | parent index |
| `1a599f5d2e2be8dcce35` | relation | `public.spatial_ref_sys` | parent index |
| `7eb737f00b9b52d6f725` | relation | `public.spatial_ref_sys` | extension member |
| `4801eb442162d011274c` | type | `public.spatial_ref_sys` | row type array |
| `ac57407b1eaac50b86c3` | type | `public.spatial_ref_sys` | row type |

### Six ACL grantor rows

| Database | ACL row token | Member | Archived grantor | Restored grantor | Trial result |
| --- | --- | --- | --- | --- | --- |
| `db-0002` | `55d4cbe82b5727d22468` | `public.geography_columns` | Archived owner | Bootstrap owner | Exact archived ACL |
| `db-0002` | `b7a5be0b28f3a2caf697` | `public.geometry_columns` | Archived owner | Bootstrap owner | Exact archived ACL |
| `db-0002` | `7eb737f00b9b52d6f725` | `public.spatial_ref_sys` | Archived owner | Bootstrap owner | Exact archived ACL |
| `db-0009` | `55d4cbe82b5727d22468` | `public.geography_columns` | Archived owner | Bootstrap owner | Exact archived ACL |
| `db-0009` | `b7a5be0b28f3a2caf697` | `public.geometry_columns` | Archived owner | Bootstrap owner | Exact archived ACL |
| `db-0009` | `7eb737f00b9b52d6f725` | `public.spatial_ref_sys` | Archived owner | Bootstrap owner | Exact archived ACL |

## Definition and historical database reconciliation

The complete 38-entry register below retains source evidence HOLD for the pinned V1 archive. Each CHECK row is covered in V2 by independent constraint and expression evidence. Each index row is covered by independent predicate and index metadata. All rows also use resolved types, array coercion and collation evidence. `P` retains the historical source graph gap. `L` retains the additional historical collation gap. No V2 source evidence is inferred for an existing V1 archive.

| Database | Object token | Correction | Observed shape and typmods | Further evidence |
| --- | --- | --- | --- | --- |
| `db-0001` | `95ba72ac586ea0078658` | I | Nested Boolean array comparison, `-1, 6` | — |
| `db-0002` | `7de4f0125014ad2e7738` | I | Array comparison, `-1, 14` | — |
| `db-0016` | `25c43eeb0acf5cb9493b` | C | Array comparison, `-1, 20` | — |
| `db-0016` | `33b964422e3fa47baf28` | C | Array comparison, `-1, 20` | — |
| `db-0016` | `6e65f84aa14eeb62d769` | C | Array comparison, `-1, 20` | — |
| `db-0016` | `7c00b048eebbf8899d6a` | C | Array comparison, `-1, 20` | — |
| `db-0016` | `8be4f4117dce4e252f19` | C | Array comparison, `-1, 20` | — |
| `db-0016` | `c140967e6c3f1b19ffdc` | C | Array comparison, `-1, 20` | — |
| `db-0016` | `e87102cacf9ef3ea0923` | C | Array comparison, `-1, 20` | — |
| `db-0016` | `f4c75de583512203f5ca` | C | Array comparison, `-1, 20` | — |
| `db-0016` | `6f589fb0517a08296090` | I | Array comparison, `-1, 20` | — |
| `db-0017` | `25c43eeb0acf5cb9493b` | C | Array comparison, `-1, 20` | — |
| `db-0017` | `33b964422e3fa47baf28` | C | Array comparison, `-1, 20` | — |
| `db-0017` | `6e65f84aa14eeb62d769` | C | Array comparison, `-1, 20` | — |
| `db-0017` | `7c00b048eebbf8899d6a` | C | Array comparison, `-1, 20` | — |
| `db-0017` | `8be4f4117dce4e252f19` | C | Array comparison, `-1, 20` | — |
| `db-0017` | `c140967e6c3f1b19ffdc` | C | Array comparison, `-1, 20` | — |
| `db-0017` | `e87102cacf9ef3ea0923` | C | Array comparison, `-1, 20` | — |
| `db-0017` | `f4c75de583512203f5ca` | C | Array comparison, `-1, 20` | — |
| `db-0017` | `6f589fb0517a08296090` | I | Array comparison, `-1, 20` | — |
| `db-0019` | `05e40f1f8ff7f2525216` | C | Nested Boolean array comparison with bool, `-1, 20, 28` | — |
| `db-0019` | `2b3f280f12f458ba63db` | C | Nested Boolean array comparison with bool, `-1, 20, 36, 68` | — |
| `db-0019` | `46dddf2149c8609b09fb` | C | Nested Boolean array comparison with bool, int8, `-1, 20` | — |
| `db-0019` | `50f12bf4c2751cf7e17d` | C | Nested Boolean array comparison with bool, `-1, 20, 28` | — |
| `db-0019` | `8c9b04f9c0d557a584d3` | C | Nested Boolean array comparison with bool, int8, `-1, 20` | — |
| `db-0019` | `e97d8be0d8d130478257` | C | Nested Boolean array comparison with bool, `-1, 20, 28` | — |
| `db-0019` | `047d4c72b06b50e60951` | I | Array comparison, `-1, 24` | — |
| `db-0019` | `d4f31019cef79dd56943` | I | Array comparison, `-1, 20` | — |
| `db-0020` | `8c9b04f9c0d557a584d3` | C | Nested Boolean array comparison with bool, int8, `-1, 20` | — |
| `db-0020` | `047d4c72b06b50e60951` | I | Array comparison, `-1, 24` | — |
| `db-0020` | `d4f31019cef79dd56943` | I | Array comparison, `-1, 20` | — |
| `db-0025` | `d3925110bf9a524fae26` | C | Nested Boolean array comparison with bool, int8, `-1, 14` | P |
| `db-0025` | `cffda09f6d9eab47f173` | I | Array comparison, `-1, 24` | P |
| `db-0026` | `69eda25f92bb4e1d358e` | I | Array comparison, `-1, 20` | L |
| `db-0027` | `047d4c72b06b50e60951` | I | Array comparison, `-1, 24` | — |
| `db-0028` | `8c9b04f9c0d557a584d3` | C | Nested Boolean array comparison with bool, int8, `-1, 20` | — |
| `db-0028` | `047d4c72b06b50e60951` | I | Array comparison, `-1, 24` | — |
| `db-0028` | `d4f31019cef79dd56943` | I | Array comparison, `-1, 20` | — |

The three trigger discrepancies were proved representational in the final diagnostic scope. V2 records independently bound function signatures and definitions and all enabled and predicate fields. The existing V1 archive retains its historical proof boundary.

| Database | Trigger token | V2 treatment |
| --- | --- | --- |
| `db-0006` | `befbb7621bf6af5b6bae` | AFTER UPDATE row trigger. Compare resolved timestamp, UUID and enum equality, ordinary enabled mode and exact execution properties. |
| `db-0006` | `53c2499e56a46dca2140` | BEFORE UPDATE row trigger. Same checks, with its own function and timing identity. |
| `db-0019` | `76a36af648a69694f2a0` | BEFORE UPDATE row trigger. Compare resolved numeric, text, integer and time operands, mode and exact execution properties. |

| Historical case | Replay residual and correction coverage | Historical verification |
| --- | --- | --- |
| R01 `db-0001` Farma | One index predicate. V2 captures resolved coercion and index evidence. Legacy routine and ACL contracts remain. | Source operand/index binding and bounded spatial evidence remain. |
| R02 `db-0002` | One index plus 34 ownership and three ACL rows. V2 proves index fields and accepts the scoped transactional repair only on exact evidence. | Index source binding remains insufficient. |
| R03 `db-0006` | Two trigger differences. V2 captures both full trigger bindings and ordinary enabled modes. | Prior strict replay and evidence failure remain the production record. |
| R04 `db-0016` | Eight CHECKs and one index. V2 captures resolved trees and state. Prior default ACL proof applies. | Historical definition bindings remain insufficient. |
| R05 `db-0017` | Eight CHECKs and one index. V2 captures resolved trees and state. | Historical definition bindings remain insufficient. |
| R06 `db-0019` | Six CHECKs, two indexes and one trigger. Independent V2 catalogs cover each. Prior default ACL proof applies. | Historical array/catalog bindings remain insufficient. |
| R07 `db-0020` | One CHECK and two indexes. Capture scoped backing metadata and exact predicates. | Historical definition bindings remain insufficient. |
| R08 `db-0025` | One CHECK and one index. Capture their ancestry, backing relationships and exact state. | Independent historical source graph is absent. |
| R09 `db-0026` | One index. Record provider, locale, recorded and actual version and compare exact predicate/key metadata. | Historical collation and source index binding remain unproved. |
| R10 `db-0027` | One index. Capture resolved key and predicate evidence. | Historical index binding remains insufficient. |
| R11 `db-0028` | One CHECK and two indexes. Capture each definition and source dependency graph. | Historical definition bindings remain insufficient. |
| R12 `db-0009` legacy Mozzart | 34 owners and three ACL rows. V1 and V2 repair when their own prerequisites hold. Preserve the 15 routine grant contracts. | The scoped mechanism is supported synthetically. Historical production outcome awaits separate acceptance authority. |

Pinned V1 archive `data-daily-20261205T180605Z`, archive ID `304c8834db892803588bfe276a33fb079f46594e170ba2b8aec4b7a0b435ff4c`, repository ID `0d89819fb0aa07c6adc1583c0f0696955391535a536b6645141b9bc10ce1b86b`, manifest SHA-256 `a0b904ba568025e443ddfc9fd22a353dbf90b714888bad529d27a2d7e1c859a7`. The prior report supplies the 39-database production matrix. A strict restore, complete verification, insufficient historical semantic evidence, substantive mismatch and unsupported target are separate outcomes. No verdict from this phase supersedes the earlier production matrix. [Pinned replay](DATA-BACKUP-03-REPLAY-REPORT.md)

## Test matrix and execution

Local commands ran in the worktree against disposable fixtures. Docker recovery and Borg verification ran as UID 65534 except for the root diagnostic fixture. The pinned Python environment supplied the distro Borg module and `pglast==8.9`. The two existing local encrypted recovery fixtures retained their expected database counts and per-database failure semantics.

| Test surface | Positive result | Negative result |
| --- | --- | --- |
| Evidence version and integrity | Marker-free V1 and valid mandatory V2 envelopes, unchanged manifest format and exact dump binding | Unknown or mismatched format, missed marker or fields, malformed or duplicate JSON, unsafe path, substituted dump, missing catalog identity and downgraded receipt fail |
| Snapshot and drift | Real dump and imported evidence read the same row set during concurrent INSERT | Concurrent committed DDL prevents the completion marker, cluster role/database drift rejects a stage |
| PostgreSQL resolved semantics | Independent object OIDs, array-level and element-level spellings, implicit/explicit builtin binary relabels, enum and domain values, FK triggers, partition properties, PostgreSQL 16/18/19 encrypted replay | Changed array typmod, element/NULL placement, validation, predicate, access properties, opclass, collation, bound, function definition or trigger enabled mode fail |
| V1 guarantees | Existing normalized CHECK positives and schema/relation default ACL proofs on PostgreSQL 16/18/19, exact PostgreSQL 16 mixed image selection | Substantive constraints, type/column/owner/ACL and grant-option changes fail, V1 missing semantic evidence remains insufficient |
| Collation | Independent source/target identities and same selected profile | Stale source with matching target capture is rejected, different target locale/metadata is rejected |
| Ownership and ACL | Two V1 image profiles reproduce 68 owner rows, six ACL rows and 48 grantor tuples. V2 checks archived effective privileges and stable dependency evidence in a real encrypted archive. The delegated synthetic chain remains exact. | Wrong member, missing archived role, unexpected restored owner, extra or missing grant, changed option and unrelated object fail or cannot authorize DDL. Injected post-transfer grant forces complete rollback. |
| Partial and isolated recovery | Synthetic V1 five-database mixed pass, V2 nine-database pass on three majors, V2 three-database PostGIS pass, no network or application connectivity, role and tablespace evidence, inactive cron | Missing and wrong images, real strict dump failures, substantive ACL failure, identity mismatch, reserve rejection, interruption and extraction/target cleanup checked |
| Borg and operational safeguards | Borg 1.2.0 and 1.2.8 passed on private repokey-BLAKE2 repositories, with locked checks and 13 protected fixtures. ShellCheck, static systemd, calendar parsing and Actionlint passed. | Repository replacement, insufficient space, unrelated archives, and scoped retention attempts exercised by the existing fixtures. Runtime systemd remains scheduled on the hosted disposable VM. |

| Command | Actual result |
| --- | --- |
| `git status --short --branch`, `git rev-parse HEAD`, `git merge-base HEAD f5bfb2ae`, ancestry checks | Exact clean starting revision and approved baseline and diagnostics verified. |
| `/opt/data-backup-venv/bin/python -B -m unittest discover -s data-backup/tests` | **179 passed, 0 failed, 0 skipped**. All 156 pre-existing tests were retained. Added 22 version/semantic checks and one watched-input regression. |
| `python -B data-backup/tests/synthetic_recovery.py` | **9 of 9** V2 databases restored from Borg and fully verified on PostgreSQL 16, 18 and 19. Downgrade, manifest, reserve, interruption and cleanup checks passed. |
| `python -B data-backup/tests/synthetic_evidence_v2.py <PG16-M-ID>` | **23 integration checks passed**, including **3 of 3** V2 PostGIS databases restored and fully verified after Borg readback, snapshot and DDL tests, ownership rollback, collation and semantic negatives. |
| `python -B data-backup/tests/synthetic_recovery_postgis.py --legacy-image <PG16-L-ID> --modern-image <PG16-M-ID>` | **5 of 5** V1 mixed databases passed using an original-style receipt. Exact 68 owners and 48 grantor tuples reproduced across both profiles. Missing image and wrong image/ACL aggregate negatives passed. |
| `python -B data-backup/tests/synthetic_final_diagnostic.py --reserve-bytes=0 <PG16-L-ID> <PG16-M-ID>` | **27 behavioral checks**, one PostgreSQL version check and two cleanup checks passed. The same fixture also passed locally with its default 80 GiB synthetic reserve. |
| `python -B data-backup/tests/synthetic_evidence_compare.py`, `synthetic_postgres.py`, `synthetic_evidence_session.py` | Existing real comparison and one-row dump/restore fixtures passed on all three supported majors. Session-asymmetry negative and normalized positive passed. |
| `docker run --rm --pull=never --network=none … data-backup-test-borg:<version> /usr/bin/python3 -B /fixture/tests/synthetic_borg.py --expected-version <version>` | Both 1.2.0 and 1.2.8 passed as UID 65534, including locked identity, replacement rejection, extraction, protection of 13 synthetic archive IDs and scoped removal of five eligible synthetic archives. |
| `shellcheck data-backup/tests/systemd-ci.sh data-backup/recovery-images/build-postgis16.sh`, `bash -n`, `actionlint .github/workflows/data-backup.yml` | Passed. |
| `systemd-analyze verify data-backup/systemd/*.service data-backup/systemd/*.timer`, `systemd-analyze calendar …` | Passed. Static verification emitted an unrelated existing host `snapd.service` warning. No service was started. |
| Python compilation of 53 sources, `git diff --check` and staged whitespace verification | Passed. |
| Exact image cleanup and filtered Docker container inspection | Both task-imported IDs absent and zero synthetic recovery containers remained. |

Development runs identified PostgreSQL's JSON OID-vector representation, deparser-added explicit binary relabels, the transactional stdin-polling stall, and the OID-derived internal TOAST name. The corrections resolved each case and were tested in the final candidate. Synthetic restore/repair rejection scenarios are counted as successful tests when they reject and clean up as expected.

### Reviewed image evidence

| Profile | Native runtime and immutable local image used |
| --- | --- |
| PG16-L | PostgreSQL 16.13, PostGIS 3.4.3, Debian Bullseye, glibc 2.31. `sha256:6a474e3ed4e30f2d9a53c5f27c39e9814a1c6ceedf73c58fcebec747b36edc3c` |
| PG16-M | PostgreSQL 16.13, PostGIS 3.6.2, Debian Bookworm, glibc 2.36. `sha256:b6be08aa78c0658de8a647eefb8d5f923aa80060049e4777c5df578cf0046723` |
| PG18 | PostgreSQL 18.7 and the matching fixture extension inventory. `sha256:f03c22cfc33cb739d7f8e05b3723b5011ee6b69bf7b3243905ddd0632938e6e3` |
| PG19 | PostgreSQL 19.0 and the matching fixture extension inventory. `sha256:9762c76df6c6c2e60292d9e47efe1008a142def55691a8337bbfe0e3a1bd6a65` |

The nine-database fixture also uses the existing PG16 amd64 baseline image `sha256:33e372cc42ccaa91156d5072e48836abb2e532063dfdc79aa30e17df333a3bf0` for its three-database source and recovery profile. Tests matched each source to its own independently initialized image. `sha256sum -c` verified both prior reviewed PostGIS export tarballs against `7a1bdf38f4d2b9e4a7e8a31b0bc9b10b8ed75748340acf6a14116c207f7fe40d` and `66236f6a16e6a7819b4626d6d4a43e2e596496f14d8c2861600bb4b1e9dbc1de`. The temporary imports matched the exact OCI IDs and native architecture. Package and PostGIS smoke checks verified required libraries, extension defaults and the historical legacy routine contract. The candidate leaves the clean image build recipes and hosted rebuild jobs in place. [Reviewed builds, signed dependencies and custody](DATA-BACKUP-03-CORRECTION-02-REPORT.md#clean-image-builds-and-provenance)

## Limits and production preservation

V2 requires the supported Linux/amd64 expression and datum layout, matching PostgreSQL version, reviewed image and applicable collation and extension environment. It rejects unsupported expression nodes, unresolvable functions or libraries, and incomplete evidence. Historical V1 gaps remain open, particularly the 38 definition bindings and the additional `db-0026` collation evidence. An independent maintenance task must determine any required collation or PostGIS work for the current source inventory.

This phase was confined to the linked worktree, synthetic offline PostgreSQL instances, temporary image imports and disposable repositories. There was no live production inventory, backup, archive access, restore, collation operation, role change, installation or activation. The most recent live preservation measurements remain those in the final diagnostic report. The phase makes no new live preservation claim. Temporary fixture resources were cleaned up and the implementation and report were committed only locally.

## Proposed release sequence and remaining gates

1. Independently review the exact candidate and fixture results.
2. Run hosted CI on that exact SHA, including image rebuilds, Borg integration and the disposable runtime systemd check.
3. Obtain separate merge authorization and merge the reviewed candidate.
4. Verify post-merge CI on the resulting SHA.
5. Obtain separate production installation authorization and record the previous code, service configuration and image policy for rollback.
6. Obtain separate authorization to run one new production V2 backup. Independently discover and record the current inventory at execution time.
7. Verify the encrypted Borg archive, original protected history, full readback, receipt, format and manifest.
8. Obtain separate authorization for the complete isolated recovery of that new archive.
9. Require strict restore and complete versioned evidence for every listed database, all cluster-wide requirements and cleanup. Resolve any unsupported or changed evidence.
10. Obtain separate timer activation authorization after complete recovery and the notification, monitoring and key-custody gates.
11. Obtain separate local and remote retention activation authorization after review of protected identities and scoped retention.

Merge, installation, production backup and recovery acceptance, timer activation and retention activation remain **HOLD**. Production recovery acceptance requires the separate authorized release run. [Release and rollback procedures](../../data-backup/RUNBOOK.md) · [Earlier review, monitoring and custody gates](DATA-BACKUP-03-CORRECTION-02-REPORT.md#pr-metadata-and-production-gates)
