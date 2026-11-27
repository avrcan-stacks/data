# 79 — Spremnost za prvo pokretanje servisa `postgres` (PG 16.16)

Datum: 2026-11-18. Odluka vlasnika: **opcija B** (zadržati `cron.database_name=postgres` do restorea `qubit_user`).

## Odluka: **GO** (uz formalno odobrenje pokretanja)

Konfiguracija je spremna; servis **nije pokrenut**. Za izvršenje je potrebno zasebno izričito odobrenje vlasnika (dok. 58 §0, 77 G1) i potvrda otvorenih odluka iz doc 77 §6 koje nisu vezane uz sam start (RPO/RTO, HBA, primjena B5 metapodataka prije migracije baza).

## Jedina izmjena

Datoteka `docker-compose.postgres-new.yml`, servis `postgres`, mount `/opt/stacks/data/backups` → `/backups`:

```diff
         target: /backups
+        read_only: true
         bind:
```

- Ukupno `git diff`: 1 umetnuta linija (bez Git operacija izvršenih ovdje).
- Utjecaj: `/backups` je u kontejneru `postgres` samo za čitanje (B1, B5, Borg-povezane datoteke ne mogu se mijenjati iz njega). `immich-db` ima vlastiti, nepromijenjeni `rw` mount istog direktorija; `postgis` je u zasebnom Compose projektu (`data`) i nije dotaknut. Ostali mountovi servisa `postgres` (PGDATA, `/srv/qubit/backups`) nepromijenjeni.
- Posljedica za budućnost: backup posao koji bi iz kontejnera `postgres` pisao u `/backups` (dok. 60) zahtijevat će ponovno `rw` ili drugi mount — zasebna odluka. Pokretanje i initdb ne pišu u `/backups`.

## Zadržane postavke (potvrđeno iz `docker compose config`)

| Postavka | Vrijednost |
|---|---|
| `cron.database_name` | `postgres` (bootstrap; promjena u `qubit_user` + restart samo `postgres` neposredno prije restorea `qubit_user`) |
| `cron.launch_active_jobs` | `off` |
| `cron.timezone` | `GMT` |
| `shared_preload_libraries` | `pg_cron,pg_stat_statements` |
| `POSTGRES_INITDB_ARGS` | `--encoding=UTF8 --locale=en_US.utf8 --data-checksums` |
| Image | `postgres-standard-local:16.16-bookworm-vector0.8.2-cron1.6.7` (`sha256:2f9d2f25…`, lokalno prisutan; bez builda/pulla) |
| Portovi | nijedan objavljen; mreže `postgis`, `backend`, `hetzner_net` (external, postoje) |
| Healthcheck | `pg_isready -U postgres -d postgres`, start_period 30 s |

Zašto scheduler ne izvršava poslove: ekstenzija `pg_cron` se ne kreira pri inicijalizaciji, a `launch_active_jobs=off` ionako sprječava pokretanje aktivnih jobova; `qubit_user` jobovi dolaze tek restoreom i ostaju neaktivni do zasebnog cutovera (dok. 04 §4).

## Provjere (sve read-only)

| Provjera | Rezultat |
|---|---|
| `docker compose -f docker-compose.postgres-new.yml config --quiet` | rc 0 |
| `docker compose … up -d --no-deps --no-build --pull never --dry-run postgres` | samo `Container postgres Creating/Created/Starting/Started`; **nijedan drugi kontejner nije naveden** |
| Kontejner `postgres` | ne postoji (0) |
| PGDATA `postgres-standard/data` | prazan (0 datoteka), 0700, 999:999 |
| `immich-db` | konfiguracija i `config --hash` nepromijenjeni (`29c4c18d…`, isti kao prije izmjene); kontejner `healthy`, StartedAt 2026-11-15T13:19:51Z, restarts=0 |
| `postgis` | `healthy`, StartedAt 2026-06-26T21:46:10Z, restarts=0; zaseban projekt `data` |
| Produkcijski servisi | nema promjena (nije bilo Docker naredbi koje mijenjaju stanje) |

Napomena: hash u oznaci kontejnera `immich-db` (`ef618662…`) razlikuje se od trenutnog izračuna (`29c4c18d…`), ali ta razlika postoji i prije ove izmjene (isti hash izračunat je u prethodnoj provjeri) — vjerojatno posljedica druge verzije Composea pri stvaranju. Zato se `up` **nikad ne smije izvršiti bez imenovanja servisa `postgres`**; ciljana naredba ne dira `immich-db`.

## Naredba za prvo pokretanje (NIJE izvršena)

```bash
cd /opt/stacks/data
docker inspect immich-db postgis --format '{{.Name}} {{.Id}} {{.State.StartedAt}}' > /tmp/prestart.txt
docker compose -f docker-compose.postgres-new.yml up -d --no-deps --no-build --pull never postgres
```

Zabranjeno dodavati: `--force-recreate`, `--build`, `--remove-orphans`; ne pokretati `up` bez imena servisa.

### Provjera nakon starta (zatim stati)

```bash
docker inspect immich-db postgis --format '{{.Name}} {{.Id}} {{.State.StartedAt}}' | diff - /tmp/prestart.txt && echo "immich-db/postgis unchanged"
docker ps --filter name='^postgres$' --format '{{.Names}} {{.Status}} {{.Ports}}'      # healthy, bez portova
docker logs postgres 2>&1 | tail -40                                                   # bez FATAL/ERROR
docker exec postgres psql -U postgres -d postgres -Atc "show data_checksums; show cron.database_name; show cron.launch_active_jobs; select version();"
# očekivano: on / postgres / off / PostgreSQL 16.16
docker exec postgres sh -c 'touch /backups/.rw-test' ; echo "expect failure (read-only)"
```

Nakon toga: bez restorea, bez kreiranja baza/rola, bez promjene `cron.database_name` i bez preusmjeravanja aplikacija bez zasebnih odobrenja.

## Rollback pokretanja

Ako start nije uspješan: `docker stop postgres` (samo taj kontejner); `postgis` i `immich-db` ne diraju se. Prazan PGDATA se ne briše bez izričite upute (nakon neuspjelog initdb-a treba ručni pregled, jer `--data-checksums` mogu se promijeniti samo pri initdb-u).

## Što nije napravljeno

Servis nije pokrenut, nije bilo Docker restarta ni recreatea, migracija ni Git operacija. Svi postojeći backupovi (B1, B5, Borg) netaknuti (doc iz prethodne provjere: SHA-256 manifesti jednaki, Borg arhivi 3).

**Oznaka:** `POSTGRES_FIRST_START_READY — AWAITING_OWNER_START_APPROVAL`
