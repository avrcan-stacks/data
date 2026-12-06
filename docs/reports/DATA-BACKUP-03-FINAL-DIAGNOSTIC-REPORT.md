# DATA-BACKUP-03 final diagnostic report

**FINAL DIAGNOSTICS HOLD — SPECIFIC BLOCKERS REMAIN**

December 6, 2026 UTC

| Measurement | Result |
| --- | --- |
| Targeted archived databases restored | 12 distinct PostgreSQL 16 databases. All 17 strict restore attempts passed, including five targeted repeat probes. |
| Synthetic PostgreSQL checks | 27 behavioral checks passed on the two reviewed image profiles, plus one version check and two cleanup checks. |
| Constraint and index discrepancies | 38 of 38 have a resolved representation diagnosis in same-target catalog comparisons. Historical acceptance remains open for all 38. |
| Trigger differences | All 3 classified as representation-only within the archived trigger definition and enabled-state evidence. |
| Ownership differences | All 68 substantive entries reproduced and reconciled exactly in rolled-back trials. |
| ACL grantor differences | All 6 substantive ACL rows, comprising 48 changed grantor tuples, reconciled exactly by the owner transfers. |
| Previously failing databases | All 12 accounted for. The strict replay baseline remains 27 complete passes and 12 evidence failures across 39 databases. |
| Preservation | All protected historical archive IDs matched. All disposable targets and the temporary image imports were cleaned up. |

The approved phase was `DATA-BACKUP-03 DIAG-FINAL approve`, FD-01 through FD-12. The database-qualified identifiers refer to `postgis` throughout. The starting worktree was clean on `fix/data-backup-postgis-recovery`. [Issue #2](https://github.com/avrcan-stacks/data/issues/2) · [Draft PR #5](https://github.com/avrcan-stacks/data/pull/5)

| Revision | Commit |
| --- | --- |
| Approved main baseline and verified merge base | `f5bfb2aef49fdf54b661e7ea2fc2336dcf79d11a` |
| Forensic diagnostic | `0fce9bfe9b26cee2d5c5aabc3bf104b7fa7ea95d` |
| Last independently reviewed and CI-green implementation | `ae59197756c4d9fbc9a129d98a301590adafd347` |
| Starting diagnostic replay HEAD | `9d79ca08b3ebe1a578be04be374c6c90827af486` |
| Final diagnostic instrumentation | `862767a64a866b2317bccbfc82f2a3db613955a7` |
| Final report | The subsequent local commit containing this file. |

The full replay and preceding reports established the 39-database baseline, exact image policies, four confirmed discrepancy mechanisms, and production holds. The six cases cleared by the earlier correction retain their earlier outcomes. The final phase narrowed only the 12 outstanding cases and found no regression in strict dump compatibility. [Replay](DATA-BACKUP-03-REPLAY-REPORT.md) · [CORRECTION-02](DATA-BACKUP-03-CORRECTION-02-REPORT.md) · [Correction](DATA-BACKUP-03-CORRECTION-REPORT.md) · [Original diagnostic](DATA-BACKUP-03-DIAGNOSTIC-REPORT.md)

## WP-01 · Supplemental probe failure and repair

The historical failure was `NameError: name 'Counter' is not defined`. The replay assembly copied `cast_shape()` and its nested `fingerprint()` from the archive-array module. The destination imported `collections`, while the copied helper referenced bare `Counter()`. Its `from collections import Counter` statement was outside the copied range. Reconstruction from the prior execution record reproduced the exact historical script SHA-256 `06f4d4a622d310b587e400db45addcceacb5fe5f93133dfda0250307d07d7341`. A changed cast arm reproduced the exception. Restoring the import let the original helper distinguish the equivalent-constant case from the changed-constant case.

The catalog replacement passed 23 behavioral checks and the version check before the first archived payload access. The historical source was recovered after that initial targeted replay. The final revision imports `Counter` explicitly, records cast locations without altering SQL semantics, and exercises the exact array-level and element-level spellings on PG16 before the follow-up archived probes. The final run passed 27 behavioral checks and the version check. Negative cases verified failed database operations roll back, extra SQL statements are rejected, and an unmanaged target is rejected before DDL. Process output carried check names, pass/fail states, and a fixed exception category. No raw definitions, bodies, literals, row values or stderr were emitted. [Probe](../../data-backup/postgis_final_probe.py) · [Synthetic fixtures](../../data-backup/tests/synthetic_final_diagnostic.py)

## WP-02 and WP-03 · Array, constraint and index evidence

Each of the 38 known database-qualified entries was rebound in its own rollback transaction on the restored relation. The diagnostic took the existing catalog snapshot, recreated the object from captured definition text, and compared the full expression node vectors and catalog attributes in the same catalog namespace. It ignored only expression source coordinates. All 25 CHECK expressions and all 13 index expression and predicate vectors matched. All corresponding catalog attributes matched in the transaction. The original captured-to-restored text differences remain observable. This procedure proves the behavior of both representations under the reviewed target bindings.

All 38 resolved array expressions had `pg_catalog._text` and element type `pg_catalog.text` with `varchar` input and `pg_catalog.texteq` equality. Array and element type OIDs 1009 and 25 and default collation OID 100 matched in the detailed follow-up. OIDs here identify objects within the same PG16 target. Across clusters the comparison contract needs qualified type and routine identities, operator signatures, and collation provider, locale, determinism and version. The resolved `varchar → text` catalog path is implicit and binary-coercible. Its actual node was a relabel into `text`. The `varchar` typmod cast is a separate function-based path available in context, with the full set of typmod fields preserved in both trees. Other candidate `pg_cast` rows surfaced in the catalog lookups for the enclosing expressions. Their presence does not establish an executed conversion. [PostgreSQL 16 cast catalog](https://www.postgresql.org/docs/16/catalog-pg-cast.html)

The follow-up directly measured ten changed definitions, including simple and nested CHECK expressions, a CHECK with two affected operands, standard partial indexes and the collation case. The captured operand was a `text[]` cast over an array constructor with typed `varchar` constants. The restored text spelled the conversion on each `varchar` element to `text`. Ordered literal nodes matched privately. The server produced the same `ArrayExpr` and explicit-format `RelabelType` nodes in each pair. The `text = text` operator resolved to the same function and operator-family memberships, including `text_ops` and `text_pattern_ops`. PostgreSQL passes the explicit target element type into array construction, then can deparse the nonempty array using its coerced elements. The original replay tracked the same operand locus and ordered constants across all 38. The final full rebind compared every entry’s complete resolved tree. [PG16.13 array transform](https://raw.githubusercontent.com/postgres/postgres/REL_16_13/src/backend/parser/parse_expr.c#L1837) · [PG16.13 array deparser](https://raw.githubusercontent.com/postgres/postgres/REL_16_13/src/backend/utils/adt/ruleutils.c#L8675)

The fixture showed `ANY` yielding false on an empty array and `ALL` yielding true, including with a NULL left operand. A NULL array and a nonmatching array containing a NULL element yielded unknown with strict comparison. CHECK allowed the unknown result and the index predicate excluded it. The fixture also exercised explicit typmod truncation, multidimensional arrays, domain and enum values, an altered operator and quantifier, and a nondeterministic ICU collation where a comparison result changed. The accepted production pattern is restricted to the proved builtin conversion and expression tree. Array contents, element order, dimensions and lower bounds, NULL placements, quantifier, typmods, operator and collation semantics all remain invariants. [PostgreSQL array comparisons](https://www.postgresql.org/docs/16/functions-comparisons.html#FUNCTIONS-COMPARISONS-ANY-SOME)

The constraint snapshot covered constraint kind, parent and referenced relation and column identities, backing-index link, validation, deferrability, initially deferred state and inheritance fields. The index snapshot included the access method, key and included attributes, expressions, full predicate, opclasses, collations, sort/NULL options, uniqueness and NULLS NOT DISTINCT, storage options, attribute options, tablespace, validity, readiness and all other index flags. Exact equality here is between the already restored object and the captured definition rebound in that catalog. PostgreSQL 16.13 dump selection itself requires readiness and requires validity for ordinary-table indexes. Partitioned tables have an explicit validity exception. This gives a bounded inference from an exact matched dump entry. An independently captured source index state including all applicable flags and the partition/backing-index graph is still absent. [PG16.13 index dump selection](https://raw.githubusercontent.com/postgres/postgres/REL_16_13/src/bin/pg_dump/pg_dump.c#L6754) · [PostgreSQL index catalog](https://www.postgresql.org/docs/16/catalog-pg-index.html)

### Register keys and evidence gaps

- Each register row inherits the resolved `text[]`, `text`, `varchar`, `text = text`, `texteq` and default-collation evidence above. The raw type modifier numbers are PostgreSQL catalog fields. Boolean or bigint appears only in the enclosing CHECK tree as shown. A row is representation-only for that target binding.
- **C** is a CHECK. The smallest candidate correction compares complete resolved trees and all captured logical constraint fields, with source relation, column, inheritance/partition and validation evidence. Positive regression is the synthetic cast spelling pair in a CHECK. Negative regressions change a constant, validation or a binding.
- **I** is a partial index. The smallest candidate correction compares complete resolved predicate and key metadata, with independent source opclass, collation, validity/readiness and any applicable partition/index binding evidence. Positive regression is the same predicate through equivalent spelling. Negative regressions alter NULL order, a collation or a key property.
- **L** marks the additional `db-0026` collation blocker. The archive replay has recorded and actual target libc collation version 2.36. The earlier read-only source evidence recorded 2.31 with actual 2.36. Same-target operator OID and node equality verifies the logical replay transformation. Equivalent historical ordering and index behavior require independent locale/version evidence and the separately authorized collation work.
- **P** marks the explicit relation/backing-index evidence gap for `db-0025`. The two entries rebind independently and their target linkage fields match their reconstructed snapshots. The archival definition strings cannot establish the complete source graph.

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

## WP-04 · Trigger definitions

All three trigger definitions matched their rebound `pg_trigger` attributes and resolved WHEN trees. The archive-schema-only probe matched the captured PostgreSQL syntax fields and checked trigger enablement statements, including table-wide changes. All three archived declarations have the ordinary enabled mode `O`, which also follows from exact target equality after recreating the trigger with its archived declaration. The comparisons included the same resolved function and event mask, trigger scope and timing, enabled flag, argument bytes, column list, WHEN expression, transition relation names, parent and constraint linkage, and deferral flags. Source SQL and routine tokens were resolved privately. [PG16.13 trigger dump behavior](https://raw.githubusercontent.com/postgres/postgres/REL_16_13/src/bin/pg_dump/pg_dump.c#L16495)

| Database | Trigger token | Routine token | Verified declaration and resolved predicate | Result |
| --- | --- | --- | --- | --- |
| `db-0006` | `befbb7621bf6af5b6bae` | `acb04c7fc64a5314fc8b` | AFTER UPDATE, ROW, mode O, WHEN with matching timestamp-with-time-zone, UUID and enum equality | Representation-only |
| `db-0006` | `53c2499e56a46dca2140` | `9ffd2795d1bd81778ce1` | BEFORE UPDATE, ROW, mode O, WHEN with matching timestamp-with-time-zone, UUID and enum equality | Representation-only |
| `db-0019` | `76a36af648a69694f2a0` | `958dd0dbdd6a01e4c872` | BEFORE UPDATE, ROW, mode O, WHEN with matching integer, bigint, numeric, text and timestamp-with-time-zone equality | Representation-only |

Each trigger has zero arguments, no UPDATE column restriction, no transition tables, and no constraint-trigger or deferral settings. The evidence supports a change in text presentation with the same parsed statement and resolved target behavior. The historical capture stores definition text and the archive carries the source trigger and routine declarations. It does not provide an independent source `pg_trigger` row, historic routine OIDs, or execution observations. A future verifier can use the persisted dump trigger mode and declaration when all binding checks succeed. The synthetic INSERT and UPDATE effects match under the two equivalent SQL spellings. Changed timing, arguments and WHEN predicates produced distinct catalog evidence. No production application trigger was invoked by the diagnostic.

The first supplemental safe trigger summary attempted string splitting on the JSON representation of `pg_trigger.tgattr` and failed with `AttributeError` on both databases. The first-pass full catalog comparisons had already completed. The separate schema-only follow-up read the column restrictions directly from the archived trigger AST and completed for all three triggers without another database restore.

## WP-05 · Ownership and ACL grantors

The same 34 evidence identities differ in each of `db-0002` and legacy Mozzart `db-0009`. The archive identifies the same owner role for all 68 rows. The fresh extension installs all three affected member objects under the different bootstrap owner. PostgreSQL generates the member index, row and array types and dependent column and constraint owner evidence with their parents. The prior TOC check found no separate owner override for these members and their index. The dependency trace established the direct PostGIS membership root for every affected row. [Prior TOC and ownership evidence](DATA-BACKUP-03-REPLAY-REPORT.md#reconciliation-of-the-twelve-known-cases)

| Role token | Meaning in both databases |
| --- | --- |
| `ba280d62fd836d3ae336` | Archived object owner and the direct archived grantor. Also the grantee of seven owner ACL privileges in each affected ACL row. |
| `957f5b088667eb4a1af7` | Restored bootstrap object owner and the direct restored grantor. |
| `2a14946e48cf5b3b0eac` | Grantee of SELECT in each affected ACL row. |

In each disposable target a rollback transaction transferred `public.spatial_ref_sys` with `ALTER TABLE … OWNER TO` and the two extension views with `ALTER VIEW … OWNER TO`. Exactly the 34 expected rows changed per target. Each row, including its definition and ACL fields, then matched the full archived object evidence. PostgreSQL propagated the owner through the dependent objects. Direct extension membership and dependency evidence, the captured application object evidence and the 12 bounded application samples in each target were preserved. The post-rollback catalog matched the pretrial catalog.

The following register applies to **each** of the two databases. The listed identity token plus the database token identifies one row and carries the archived and restored roles above. Each row uses the supported ownership operation for its named member. A dependent relationship inherits the effect of that parent operation. For the three directly affected ACL rows, the privilege effects and authority are recorded below.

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

For each row, the grantor changed on SELECT to the reader token and on DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE and UPDATE to the archived owner token. All eight tuples have the grant-option bit false in the explicit ACL. The grant chain is direct from the object owner, whose inherent grant authority follows ownership. The archived and restored role and membership inventories matched, with zero incident membership edges involving the two owner tokens and the reader. There was no intervening delegated grant in the six changed ACLs. The transfer rewrote grantor identities to the archived owner and preserved all archived grantees, privileges and grant options. The trial issued only the three owner statements in each target. [PostgreSQL 16 GRANT and grant authority](https://www.postgresql.org/docs/16/sql-grant.html)

The follow-up compared 6,592 effective table, column and type privilege and grant-option decisions in each target across the restored role inventory. The 103 changed decisions in each were confined to the old and new owner authority paths. The actual object ACLs and role graph after the transfer matched archived evidence. The synthetic delegated-grant fixture extends coverage to a non-owner grantor with a real grant option and a downstream reader. It preserved that chain through the owner transfer, showed that a wrong grantor cannot revoke its grant, and demonstrated that matching effective privileges can coexist with a different grantor tuple.

## Reconciliation of the twelve databases

Every row passed strict restore, extension inventory, role and membership, tablespace, subscription and scheduler checks in the targeted probe. Prior complete evidence results are carried forward because the targeted probe evaluates specific discrepancies and the experiments rolled back.

| Case and dump | Final diagnostic finding | Expected effect of the proposed correction |
| --- | --- | --- |
| R01 `db-0001` Farma | One index predicate rebinds exactly. The prior nine relation and one database default ACL proofs still explain those rows. | Govern the index with the array and index proof gates. Legacy full spatial-reference, topology and sequence capture remains bounded. |
| R02 `db-0002` | One index predicate rebinds exactly. The transfer repaired all 34 owner rows and the three grantor rows. Prior 250 relation ACL proofs remain applicable. | Exact member repair removes the owner and grantor failures. The index historical evidence gate remains. |
| R03 `db-0006` | Two trigger representations proved, including source archive mode. | A fully checked narrow trigger comparison can remove the two trigger failures. |
| R04 `db-0016` | Eight CHECKs and one index rebind exactly. Prior database default ACL proof applies. | The nine definitions require the applicable source evidence gates. |
| R05 `db-0017` | Eight CHECKs and one index rebind exactly. | The nine definitions require the applicable source evidence gates. |
| R06 `db-0019` | Six CHECKs and two indexes rebind exactly. One trigger representation proved. Prior database default ACL proof applies. | Trigger proof can remove one failure. The eight definitions require the applicable source evidence gates. |
| R07 `db-0020` | One CHECK and both indexes rebind exactly. | All three require source relation and index field evidence. |
| R08 `db-0025` | One CHECK and one index rebind exactly. | Both require independent source constraint, index and backing/partition relationship evidence where applicable. |
| R09 `db-0026` | One index predicate rebinds exactly under target libc 2.36. | Retain historical collation failure until the locale, version and index-behavior evidence is available. |
| R10 `db-0027` | One index predicate rebinds exactly. | Require full source predicate and key metadata evidence. |
| R11 `db-0028` | One CHECK and both indexes rebind exactly. | Require proof for each definition, catalog flags and applicable index relationships. |
| R12 `db-0009` legacy Mozzart | The transfer repaired all 34 owner rows and three grantor rows. Prior 231 relation and one database default ACL proofs and all 15 historical member routine grants apply. | Candidate for complete evidence pass after reviewed repair and full independent verification of this database and cluster-wide checks. |

## Permanent correction specification

Implement only after separate authorization and independent review. The evidence supports PG16.13 on the two immutable recovery profiles. Extend to another PostgreSQL patch or major only with version-specific catalog coverage and regression testing. The existing PG18/19 procedures retain their existing scope.

| Item | Exact permanent scope, evidence and implementation | Failure conditions and regression requirements |
| --- | --- | --- |
| A · Actual owner repair | Recovery-only transaction after successful strict TOC restore. Gate on exact PostGIS core version, profile and direct extension membership of the three named parents. Identify archived role by name and validate the captured role graph, exact object types, expected old owner and complete parent dependency closure. Apply one typed owner transfer per parent, and match all affected object evidence, no other owner changes, exact dependency and definition evidence and applicable data samples before committing the isolated target transaction. Mixed ownership across these parents or an unknown dependent requires separate evidence. Permit the existing archived layout when its owner rows and role inventory agree and the target membership graph matches the reviewed map. | Missing role, ambiguous identity, unsupported catalog, changed dependency, unrelated object change, unproved namespace or any mismatch rolls back and remains FAIL. Positive exact PG16.13 PostGIS 3.4.3/3.6.2 fixtures. Negatives for wrong role, nonmember, wrong restored bootstrap owner, unexpected dependent and already-correct owner handled without DDL. Effects R02 and R12. |
| B · Actual ACL grantor repair | Treat ACL checks as the transactional postcondition of A for these six rows. Compare exact ordered or canonically sorted grantor, grantee, privilege and grant option tuples, owner defaults where applicable, all role/membership state and effective table, column and type privileges. Accept the tested owner rewrite only where the changed grantor is the old owner, the archived grantor is the archived owner, and all other expected tuple fields match. The existing layout contains these explicit grants. | Differing grantor chain or membership, extra privilege, changed grant option or any unarchived authority remains FAIL. An unexpected delegated chain requires its own historical proof. Synthetic positives preserve direct and downstream grantors. Negatives include equal effective privileges with a changed grantor and an attempted revoke by a different grantor. Effects R02 and R12. |
| C · Array representation | Limit the representation rule to the proved array-constructor conversion on PG16 and this builtin `varchar → text` binary path. Compare the source and target complete resolved expression trees with stable qualified identities and casts, exact typed constants, array dimensions and bounds, NULL placements, quantifier, typmods, operator family and function, strictness and applicable collation identity and version. The legacy layout can supply candidate text and parsed array forms, with acceptance gated on equivalent historical bindings. Future capture should persist structured resolved metadata and the provider/version contract. | Retain FAIL on an unavailable binding or any other coercion, typmod, element type, domain, enum, custom operator, dimension or collation ambiguity. Positive array-level versus per-element cast pair. Negative changed constant, NULL placement, domain, enum, typmod, quantifier and collation. Affects the ten databases with constraint or index differences. |
| D · Constraint representation | Apply C only inside a verified CHECK with exact type, resolved columns, relation identity, referenced objects, validation, deferrability, initially deferred state, local/parent inheritance and partition link. Require source capture or independently auditable archive evidence for all applicable fields. Use an allowlisted server-resolved comparison and guarded diagnostic compilation. Capture stable parent and backing-index addresses for future archives. | Reject changed validation, column, referenced object, backing index, inheritance, partition attachment, deferral or unknown history. Positive equivalent CHECK and nested Boolean CHECK. Negative change any logical field or comparison outcome. Affects R04–R08 and R11. |
| E · Index representation | Apply C only to the proved partial predicate. Compare relation, access method, ordered keys and INCLUDE, key expressions, opclasses/operator families, collations, direction and NULL ordering, uniqueness and NULLS NOT DISTINCT, predicate, options, tablespace mapping, visibility/validity/readiness and any applicable constraint or partition relationship. Consume the existing indexed definition alongside authenticated archive DDL only to the extent it carries the required source facts. Extend capture for independent source fields. | Reject changed key, expression, method, ordering, collation, uniqueness, option, readiness/validity or binding. Keep R09 failed until source collation behavior is independently validated. Positive equivalent partial predicates. Negatives change each metadata family, NULL handling and mode. Affects the ten array cases. |
| F · Trigger representation | Use the archive declaration and enable/disable statements together with the captured definition. Compare equal raw AST apart from coordinate fields and equal resolved relation, trigger routine and language identity, event/timing/level, enabled state, argument bytes, WHEN semantics, update columns, constraint linkage, deferrability and transition relations. Require parent/internal state where applicable and consistent routine capture. Legacy three triggers have the required archived declarations and source mode evidence. Capture resolved identifiers and enabled flags directly in future archives. | Ambiguous recognition, custom unresolved binding, duplicate mode statements, changed routine, event, scope, arguments, predicate, enabled mode or transition setting remains FAIL. Positives reproduce equivalent spellings and INSERT/UPDATE effects. Negatives verify changed event, timing, level, mode, predicate, argument, UPDATE list, function or constraint binding. Affects R03 and R06. |
| G · Retain substantive and unresolved failures | Any unexplained semantic, ownership or grantor change remains FAIL. Keep complete historical evidence, strict restore and cluster checks as release requirements. Preserve all supported existing tolerances and report gaps by exact identity and field. | Existing negative cases and truncated or incompatible evidence must fail. A matching row sample or target-local rebind cannot waive missing source evidence. All 12 current strict evidence results remain as recorded pending a reviewed implementation and acceptance. |

No blanket cast stripping, parenthesis removal, order-insensitive literal matching, evidence downgrade, system catalog writes, or privilege augmentation belongs in this correction. The permanent verifier must never execute historical DDL on a production database. Use archived input only after pin and manifest verification and confine any compilation or repair to a disposable network-disabled recovery target.

### Proposed regression matrix

| Area | Positives to retain or add | Required negatives |
| --- | --- | --- |
| Array and CHECK | Both explicit spellings, exact resolved nodes, nested Boolean paths, matching CHECK validation and references | Literal, NULL position, operator or quantifier change, default versus named and deterministic versus nondeterministic collation, typmod/domain/enum or dimensions change, changed validation/reference/partition |
| Index | Same partial predicate and all properties, normal and partitioned linkage under supported profiles | Access method, INCLUDE vs key, sort/NULL order, opclass, collation, uniqueness flags, storage option, readiness/validity and source field missing |
| Trigger | Three archived shapes and synthetic paired effects, ordinary/replica/always/disabled parsing, binding proof | Changed enabled state, function, arguments, WHEN, columns, timing/events/level, transition relations and constraint linkage |
| Ownership and ACL | Both PostGIS profiles, complete owner graph, direct replay of archived tuples, delegated fixture, application sample and member preservation | Wrong role, nonmember, altered graph, missing owner evidence, extra privilege, changed grantor or grant option, unsafe inherited authority, partial DDL rollback |
| Recovery constraints | All 156 existing tests, mixed compatible images, strict and unchanged failure reporting, unchanged archive layout | Wrong image, missing archive fields, corrupt manifest, nonmatching protected history, insufficient disk, failed cleanup, scheduler enabled |

## Preservation, execution and cleanup

The original pinned archive, repository ID and manifest hash were verified with Borg 1.2.0 and the repository read lock. The manifest was read and hashed before any selected dump was opened. The first successful extract verified 17 selected files, including the twelve exact dumps, globals and metadata. The supplement used the same pin and extracted only the five follow-up dumps. The third probe verified seven files and emitted schema privately for two dumps. The reader accessed only selected files after the manifest check, validated safe archive paths and matched each selected file to its manifest size and SHA-256. Each extraction was private and read-only during reuse.

| Pin | Value |
| --- | --- |
| Archive | `data-daily-20261205T180605Z` |
| Archive ID | `304c8834db892803588bfe276a33fb079f46594e170ba2b8aec4b7a0b435ff4c` |
| Repository | `ssh://storagebox/./backups/postgres/repository` |
| Repository ID | `0d89819fb0aa07c6adc1583c0f0696955391535a536b6645141b9bc10ce1b86b` |
| Manifest SHA-256 | `a0b904ba568025e443ddfc9fd22a353dbf90b714888bad529d27a2d7e1c859a7` |
| PG16-L runtime | `sha256:6a474e3ed4e30f2d9a53c5f27c39e9814a1c6ceedf73c58fcebec747b36edc3c` |
| PG16-M runtime | `sha256:b6be08aa78c0658de8a647eefb8d5f923aa80060049e4777c5df578cf0046723` |

The immutable image exports, OCI manifest blobs and config digests matched their prior reviewed fingerprints before load. Both images were Linux/amd64 and each archived database target reported server version 160013. Targets ran sequentially, with network disabled, zero published ports, unprivileged user, no production mounts, Unix socket only, no logical replication workers, inactive cron and mapped tablespaces. Every restored target ran `pg_restore --exit-on-error`. The ownership trial verified identical pre/post target evidence after rollback. [Reviewed image custody](DATA-BACKUP-03-CORRECTION-02-REPORT.md#clean-image-builds-and-provenance)

Across each locked window the before/after preservation snapshots matched container IDs, start times and restarts, Compose files, installed backup code and config, production checkout state, backup/restore receipts, the protected inventory and archive name/ID fingerprints. All 13 protected archive identities matched in each window. All four backup timers were disabled and inactive and both retention flags were disabled. Start free space was approximately 2,296 GiB with a conservative 90.70 GiB projected allocation. The 80 GiB reserve and 1 GiB reaction margin were enforced by the capacity checks during extraction and managed target operations. End free space was at least 2,295.55 GiB in the three completed windows. The initial extraction attempt also ended with preservation PASS after the analysis module import was unavailable. The checked import was moved ahead of disk and archive access for the rerun.

The first complete pass restored all twelve outstanding cases once. The five repeat restores covered `db-0002` and `db-0009` for ownership dependencies and effective privileges, `db-0006` and `db-0019` for trigger schema and representative nested array evidence, and `db-0026` for the collation case. The final schema-only pass inspected the two trigger archives without restoring another database. All targets, scratch, state and temporary image imports were cleaned up. An independent Docker check found zero recovery containers and neither imported image ID. A nonblocking lock check succeeded. The existing `data-backup-restore.service` failed state was observed without modification.

### Command and result log

| Command or operation | Result |
| --- | --- |
| `git status --short --branch`, `git rev-parse HEAD`, `git merge-base HEAD f5bfb2ae` | Clean approved starting branch, HEAD and baseline verified |
| `sha256sum` of both reviewed OCI tar exports, manifest/config hash and reference verification, `docker load` and exact ID/platform inspect | Both exports and immutable image identities matched |
| `/opt/data-backup-venv/bin/python -B -m unittest discover -s data-backup/tests` | **156 passed**, zero failures or skips |
| `/opt/data-backup-venv/bin/python -B data-backup/tests/synthetic_final_diagnostic.py <PG16-L-ID> <PG16-M-ID>` | 27 behavioral checks, one version check and two cleanup checks passed |
| `python -B run.py`, locked targeted runner | 12 strict successes, 38 constraint/index and 3 trigger catalog matches, 68 trial owner matches, six exact ACL rows |
| `python -B supplement_run.py`, locked follow-up | Five strict successes, full owner/dependency and effective privilege checks for both owner targets and detailed array evidence |
| `python -B trigger_archive_run.py`, locked schema-only follow-up | Three captured declarations and ordinary enabled modes matched the pinned archive |
| `docker ps -aq --filter name=data-backup-recovery-`, `flock -n /run/lock/data-backup.lock true`, timer `systemctl show`, image ID verification | Zero recovery containers, lock free, four disabled and inactive timers, both temporary images absent |
| `git diff --check` | Passed |

The one-off runners held private archive data only in temporary scratch or memory. Their source digests were recorded for traceability. The durable worktree contains the reusable diagnostic observer, standalone synthetic fixture and this sanitized report.

| Temporary instrumentation | SHA-256 |
| --- | --- |
| `run.py` | `7d9197edefc5ee60ed39f486d10a7f10c19f6ba674cd48eb17425f5adb85c5ee` |
| `inspect_targets.py` | `34a843fb24efafec1f3584254bdea1929b33ca889b5b0f322caa36e02416d531` |
| `supplement_run.py` | `acc838e1d932816a4d8a54305c9a6aa0aeddd498169a42b4b955cdd8d1bedfa1` |
| `supplement.py` | `c7961beac7e8d0efb1f005149987c1e95560a3ad1ac033ce64733e7ca2ad6ebc` |
| `trigger_archive_run.py` | `4a9ea71a703f74ab8f3370c7babce25b236c38eaee32964705baa908eb340404` |
| `triggers_only.py` | `05b320d31d88d5ac74a5329580aa712f8f9831ce673ad69d0a0fc804bff95bd2` |

## Remaining release gates

1. Obtain the independent historic source catalog evidence for the 38 definition cases, or retain strict FAIL for every case where the logical archive cannot supply the needed fields. In particular prove source constraint/inheritance and index relationships and the applicable flags and stable bindings. Resolve the specific `db-0026` collation version and behavioral gap through its separate maintenance approval path.
2. Independently review and authorize an implementation of the bounded owner and ACL repair and any evidence-comparison rule. Keep current image compatibility, strict restore, existing 156 implementation tests, preservation and cleanup checks in hosted CI.
3. Obtain separate authorization for recovery acceptance and prove the reviewed correction with complete evidence and cluster-wide checks. Keep the existing independent gates for `POSTGIS-01`, `POSTGRES-COLLATION-01`, monitoring, append-only protection disposition and independent recovery-key custody. [Earlier production gates](DATA-BACKUP-03-CORRECTION-02-REPORT.md#pr-metadata-and-production-gates)
4. Merge, deployment, backup and timer activation, and local or remote retention remain **HOLD** pending separately authorized release decisions.
