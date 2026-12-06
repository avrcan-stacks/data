# DATA-BACKUP-01

The daily service takes online logical backups of `postgres` (PostgreSQL 19), `postgis` (16), and `immich-db` (18). It records database, role, extension, ACL and tablespace evidence, verifies local SHA-256 checksums, and records offsite success after creating and fully reading back an encrypted Borg archive. The weekly service checks Borg data. The monthly service restores every included database into newly created, socket-only containers and compares the restored evidence. An hourly monitor reports stale results, execution failures, and capacity.

The only planned database exclusion is the built-in non-connectable `template0`. Connectable templates and archived application databases are included. Any other non-connectable database stops the backup until its handling is explicitly resolved. Each database uses its own snapshot. Logical backup excludes active PGDATA and does not provide PITR, cross-database atomicity, or a guaranteed RPO. A successful daily schedule targets an approximately 24-hour recovery point.

Local and remote retention are separately gated and disabled by default. Remote retention has no timer. See the [operator runbook](RUNBOOK.md) for configuration, release gates, and recovery procedures.

Local verification:

```bash
# Borg's distro Python module must remain visible to the test interpreter.
python3 -m venv --system-site-packages /tmp/data-backup-tests-venv
/tmp/data-backup-tests-venv/bin/pip install -r data-backup/requirements-compare.txt
source /tmp/data-backup-tests-venv/bin/activate
python3 -m unittest discover -s data-backup/tests -v
python3 data-backup/tests/synthetic_evidence_compare.py
python3 data-backup/tests/synthetic_postgres.py
python3 data-backup/tests/synthetic_recovery.py
```

The integration scripts require Docker and the version-matched fixture images listed in the scripts. They use newly created Docker containers without application network access and synthetic data only. The full recovery test uses a disposable encrypted Borg repository. Test and runtime results are recorded in the [implementation report](../docs/reports/DATA-BACKUP-01-IMPLEMENTATION-REPORT.md).

The V1 reader uses comparison policy `legacy-representation-v1` and the
pinned PostgreSQL parser in `requirements-compare.txt`. CHECK differences pass
only when their supported parse trees match, preserving all constraint attributes
and removing only parser source locations. Missing or unsupported parsers keep
changed definitions fail-closed. Other evidence definitions remain exact.

For databases, schemas and supported relations, captured explicit default ACLs may match
restored NULL evidence only when a read-only catalog query proves that the
underlying ACL is NULL and PostgreSQL's object-specific `acldefault` exactly
matches the captured ACL, including owner/grantor/grantee and grant options.
Legacy capture conflates empty ACLs with NULL. Consequently, a captured NULL
versus a restored explicit ACL remains a failure, as do unsupported ACL classes.
The V2 writer adds authenticated resolved catalog evidence from the dump's
exported snapshot. V2 verification checks both independent catalogs, including
types, casts, operators, constraint and index properties, trigger state and
collation versions. Historical archives and manifests keep their original bytes.
See the [Evidence V2 report](../docs/reports/DATA-BACKUP-03-FINAL-CORRECTION-REPORT.md).
Production installation, the first V2 backup and full recovery acceptance each
require separate approval.
