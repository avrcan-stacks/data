# DATA-BACKUP-01

The daily service takes online logical backups of `postgres` (PostgreSQL 19), `postgis` (16), and `immich-db` (18). It records database, role, extension, ACL and tablespace evidence, verifies local SHA-256 checksums, and records offsite success after creating and fully reading back an encrypted Borg archive. The weekly service checks Borg data. The monthly service restores every included database into newly created, socket-only containers and compares the restored evidence. An hourly monitor reports stale results, execution failures, and capacity.

The only planned database exclusion is the built-in non-connectable `template0`. Connectable templates and archived application databases are included. Any other non-connectable database stops the backup until its handling is explicitly resolved. Each database uses its own snapshot. Logical backup excludes active PGDATA and does not provide PITR, cross-database atomicity, or a guaranteed RPO. A successful daily schedule targets an approximately 24-hour recovery point.

Local and remote retention are separately gated and disabled by default. Remote retention has no timer. See the [operator runbook](RUNBOOK.md) for configuration, release gates, and recovery procedures.

Local verification:

```bash
python3 -m unittest discover -s data-backup/tests -v
python3 data-backup/tests/synthetic_postgres.py
python3 data-backup/tests/synthetic_recovery.py
```

The latter two require Docker and the version-matched fixture images listed in the scripts. They use newly created Docker containers without application network access and synthetic data only. The full recovery test uses a disposable encrypted Borg repository. Test and runtime results are recorded in the [implementation report](../docs/reports/DATA-BACKUP-01-IMPLEMENTATION-REPORT.md).
