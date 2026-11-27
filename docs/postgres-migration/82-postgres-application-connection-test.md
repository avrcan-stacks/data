# 82 — Test aplikacijske konekcije `predix` → `postgres` / `test_predix_trial` (B81.1)

Datum: 2026-11-18. Rezultat: **PASS**.

## 1. Postupak

- **Lozinka:** postojeća lozinka uloge `predix` pročitana je iz okruženja pokrenutog kontejnera `predix-api` (`POSTGRES_PASSWORD`) u varijablu ljuske i predana klijentu kao `PGPASSWORD` (`-e PGPASSWORD`, bez vrijednosti u argumentima). Vrijednost nije ispisana ni zapisana; izlazi/skripte ne sadrže tajnu. `.env` aplikacije nije otvaran.
- **Klijent:** privremeni kontejner (`docker run --rm`) iz postojeće lokalne slike `postgres-standard-local:16.16-…` (`--pull never`), mreža `postgis`, **bez objavljenih portova, bez volumena**, `PGOPTIONS='-c default_transaction_read_only=on'`. Kontejner je uklonjen nakon testa (nijedan ne preostaje).
- **Veza:** `psql -h postgres -p 5432 -U predix -d test_predix_trial` preko Docker mreže (hostname `postgres` → 172.28.0.45; na mreži `postgis` zasebno postoji `postgis` 172.28.0.22 — nema kolizije). Klijent 172.28.0.46 → pravilo `host all all all scram-sha-256`.

## 2. Rezultati

| Provjera | Rezultat |
|---|---|
| Autentikacija (scram-sha-256) | **uspjela**; bez lozinke: `fe_sendauth: no password supplied` (lozinka je stvarno potrebna) |
| `SELECT current_user, current_database()` | `predix`, `test_predix_trial` |
| Server | PostgreSQL 16.16, server_ip 172.28.0.45 (servis `postgres`) |
| Sesija read-only | `default_transaction_read_only = on`; izvršeni samo SELECT/SHOW |
| Čitanje tablica | 98/98 tablica `SELECT`, sve u vlasništvu `predix`; 79/79 sekvenci `USAGE`; `django_migrations`=91, `auth_permission`=376, `django_content_type`=94, `auth_user`=0, `members_member`=0 (isto kao produkcija, dok. 81) |

### Privilegije (nema neočekivanih)

- Atributi: `NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS`, LOGIN; 0 članstava; nije član `pg_read_all_data`, `pg_write_all_data`, `pg_execute_server_program`, `pg_read_server_files`.
- Bez EXECUTE na `pg_read_file`, `pg_ls_dir`, `pg_stat_file`, `pg_reload_conf`; bez `SET` prava na `shared_preload_libraries` i `cron.*`. (`pg_terminate_backend` ima zadani PUBLIC EXECUTE, ali djeluje samo na vlastite sesije.)
- Baze: `CONNECT` na `test_predix_trial` (CREATE/TEMP kao vlasnik), te na `postgres` i `template1`. **Opažanje:** `CONNECT` na `postgres`/`template1` proizlazi iz zadanog PUBLIC CONNECT-a, jer B5 faza 2 (REVOKE za `postgres`) nije primijenjena; `predix` tamo nema `CREATE` (osim `TEMP` u `postgres`). Ništa nije mijenjano; pitanje za odluku pri stvarnoj migraciji (dok. 77/78).
- Sheme: `public` (CREATE kao vlasnik/pg_database_owner); `cron` shema i ekstenzija `pg_cron` ne postoje; u clusteru su vidljive samo 2 uloge izvan ugrađenih (`postgres`, `predix`).

## 3. Produkcija nepromijenjena

- Svih **152 kontejnera:** isti popis imena; ID-ovi i `RestartCount` nepromijenjeni, `StartedAt` nepromijenjen za sve osim `gha-tablio-runner` i `gha-tablio-docker-runner`. Ta dva GitHub runnera su u neovisnoj restart petlji (`RestartCount` ≈150 000, politika `unless-stopped`; razlika 1 restart tijekom testa) — nepovezano s ovim testom, nije dirano.
- `postgis` (start 2026-06-26T21:46:10Z), `immich-db` (2026-11-15T13:19:51Z), `predix-api` (2026-07-07), `predix-celery-worker` (2026-07-22): nepromijenjeni, restarts=0. Aplikacije i dalje koriste `POSTGRES_HOST=postgis`; hostname nije mijenjan.
- Konfiguracija aplikacije `/opt/stacks/qubit/predix.club`: SHA-256 svih `.env*` i `docker-compose*.yml` datoteka prije = poslije.
- `pg_stat_activity` na `postgres`: 0 preostalih sesija `predix`; u logu `postgres` jedina greška je moj tipfeler u upitu (`has_function_privilege` s krivim potpisom, ispravljen; bez utjecaja na stanje).
- Nije mijenjan HBA, lozinka, uloga ni prava; bez migracije, Git operacija i objavljenih portova.

## 4. Ograničenja

- Testirana je samo uloga `predix` i samo read-only SQL; aplikacija (`predix-api`) nije preusmjeravana na `postgres`, pa pisanje/migracije Djanga nisu provjeravane.
- `HOST all all all scram-sha-256` je široko pravilo (dok. 72 §4 — odluka o HBA ostaje otvorena).
- Lozinka je ista kao u produkcijskom clusteru (hash iz B1 `globals.sql`); da klijent koristi istu vrijednost potvrđeno je uspješnom prijavom.

Scratchpad (bez tajni): `/tmp/claude-0/-opt-stacks-data/1ed1edf7-3495-4234-9050-aba754ea0872/scratchpad/` (`run-client.sh`, `ro-tests.sql`, `ro2.sql`, izlazi).

**Oznaka:** `CONNECTION_VALIDATION_PASS — STOPPED`
