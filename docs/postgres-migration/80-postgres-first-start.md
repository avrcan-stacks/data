# 80 — Prvo pokretanje servisa `postgres` (PG 16.16)

Datum: 2026-11-18. Izvršeno prema dok. 79 (opcija B).

## Stanje prije starta

```
/postgis    429de7d1cae630d7c9c43eb4ecdb7da0d3c767e0b3620b17ddf853d8963ccbba 2026-06-26T21:46:10.776564104Z
/immich-db  ecb8d648253f6fa7fac8ea661d150467b7a605a13904b6e07d17a69fb1455da7 2026-11-15T13:19:51.520224608Z
```

## Izvršena naredba (jedina)

```bash
cd /opt/stacks/data
docker compose -f docker-compose.postgres-new.yml up -d --no-deps --no-build --pull never postgres
```

Izlaz: `Container postgres Creating / Created / Starting / Started`, rc 0. Nijedan drugi kontejner nije naveden.

## Rezultati provjera

| Provjera | Rezultat |
|---|---|
| Health | `healthy` (Up ~7 s), restarts=0 |
| Verzija | PostgreSQL 16.16 (Debian 16.16-1.pgdg12+1), x86_64 |
| `data_checksums` | `on` |
| `cron.database_name` | `postgres` |
| `cron.launch_active_jobs` | `off` |
| Portovi | nijedan objavljen (samo EXPOSE 5432/tcp; host binding `null`) |
| `/backups` | `rw=false`; `touch /backups/.rw-test` → `Read-only file system` (datoteka ne postoji na hostu) |
| Ostali mountovi | PGDATA rw, `/srv/qubit/backups` rw (kao konfigurirano) |
| `postgis` / `immich-db` | ID-ovi i StartedAt **nepromijenjeni** (diff prazan) |
| Logovi | `database system is ready to accept connections`; nema FATAL/ERROR |

## Nije napravljeno

Bez restorea/migracije, bez kreiranja baza/rola, bez promjene hostnameova aplikacija ili `cron.database_name`, bez restarta `postgis`/`immich-db`, bez Git operacija, bez brisanja podataka.

**Oznaka:** `POSTGRES_FIRST_START_OK — STOPPED`
