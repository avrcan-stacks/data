# 84 — M1: Izvršenje migracije `test_predix` (`postgis` → `postgres`)

Početak: 2026-11-18T10:50:05Z. Kraj: 2026-11-18T10:50:38Z (UTC). Odobrenje vlasnika: G1 i G8 (dok. 83).
Izvor: servis `postgis` (PG 16.13), baza `test_predix`. Cilj: servis `postgres` (PG 16.16), baza `test_predix`.

**Završni status: `M1_TEST_PREDIX_MIGRATION_PASS`**

## 1. Provjere prije izvođenja (sve ✔)

| Uvjet | Rezultat |
|---|---|
| `postgis`, `immich-db`, `postgres` | healthy, restarts=0 |
| Cilj `test_predix` ne postoji | ✔ (postojale: `postgres`, `test_predix_trial`) |
| `test_predix_trial` | netaknuta (98 tablica; ni prije ni poslije nije mijenjana) |
| Sesije/prepared xact na izvoru | 0 / 0 |
| Struktura + MD5 98 tablica izvora = stanje iz dok. 81/83 | ✔ identično |
| Slobodan prostor | 370 GB |
| Uloga `predix` | `NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS LOGIN` |
| `cron.launch_active_jobs` / `data_checksums` | `off` / `on` |
| B5 `SHA256SUMS` | OK |

## 2. Svježi dump

- Direktorij `/opt/stacks/data/backups/m1-20261118T105014Z/` (0700; datoteke 0600): `test_predix.dump`, `.toc`, `SHA256SUMS`, `dump_rc.txt`, `restore_rc.txt`, `*.err`.
- `docker exec postgis pg_dump -U postgres -Fc -d test_predix` (pg_dump 16.13) → **exit code 0**, stderr prazan, 365 619 B.
- **SHA-256 `test_predix.dump`: `8393e689e67d72f8c584405a46274a9978ad9f730070d86805d8b42f5c2d229e`** (`sha256sum -c` OK).
- `pg_restore --list`: rc 0, 853 TOC zapisa, 98 `TABLE DATA`.
- **Konzistentnost izvora oko dumpa:** struktura, brojevi redaka, sekvence i MD5 svih 98 tablica *prije* i *poslije* dumpa identični → dump odražava neizmijenjeno stanje. B1/B5 datoteke nisu mijenjane (B1 `test_predix.dump` i dalje prolazi `sha256sum -c`).

## 3. Ciljna baza

B5 faza 1, bez izmjena (redci 87–89 `01-create-databases.sql`):
```sql
CREATE DATABASE test_predix WITH TEMPLATE = template0 ENCODING = 'UTF8' LOCALE_PROVIDER = libc LOCALE = 'en_US.utf8';
ALTER DATABASE test_predix OWNER TO predix;
```
B5 faza 2: za `test_predix` nema naredbi (nema ACL-a, komentara ni `search_path`). Bez DROP/CREATE OR REPLACE.

## 4. Restore

`pg_restore --exit-on-error -U postgres -d test_predix /backups/m1-20261118T105014Z/test_predix.dump` → **exit code 0**, stderr prazan.

## 5. Usporedba izvor ↔ cilj (izvor ponovno čitan nakon restorea, `BEGIN READ ONLY`)

| Provjera | Rezultat |
|---|---|
| Svih **98 tablica**, ukupno **561 redak**, brojevi redaka po tablici | identično |
| **MD5 sadržaja** (`md5(string_agg(row::text order by row::text))`), 98/98 | identično |
| 568 relacija (tablice/indeksi/sekvence) s vlasnikom i ACL-om; 325 constrainta; 391 indeks; 79 sekvenci (`last_value`); sheme; funkcije; okidači; ekstenzije (`plpgsql`); default ACL; DB-level settings | identično (diff prazan, 1463 retka) |
| Cilj = `test_predix_trial` (hash) | identično |
| Svojstva baze vs B5 `db_properties.psv` | vlasnik `predix`, UTF8, libc `en_US.utf8`, nije template, allow_conn, connlimit -1, `pg_default`, ACL NULL, collation 2.36 — jednako (`f/t` = `false/true`) |
| Izvor nepromijenjen od početka do kraja (struktura + 98 hashova) | ✔ — nema odstupanja |

## 6. Autentikacija i pristup

Privremeni klijent (lokalna slika, mreža `postgis`, bez portova/volumena, `default_transaction_read_only=on`, lozinka samo kroz `PGPASSWORD` iz okruženja, ne ispisana): `-h postgres -U predix -d test_predix` → **prijava uspješna**, `current_user=predix`, `current_database=test_predix`, PG 16.16. Nije superuser, nema članstava; 98/98 tablica `SELECT`, 79/79 sekvenci `USAGE`; `django_migrations`=91, `auth_permission`=376, `django_content_type`=94. Kontejner uklonjen (`--rm`).

## 7. Stanje servisa

- `postgis` (429de7d1…, 2026-06-26T21:46:10Z), `immich-db` (ecb8d648…, 2026-11-15T13:19:51Z), `postgres` (a960edd9…, 2026-11-18T10:21:33Z): ID i StartedAt **nepromijenjeni**, healthy, restarts=0.
- `pg_cron`: `launch_active_jobs=off`, ekstenzija ne postoji, nema poslova.
- Log `postgres`: nema novih FATAL/ERROR (jedina je stara greška iz tipfelera u dok. 82).
- Aplikacije: `.env*` i compose datoteke `/opt/stacks/qubit/predix.club` — SHA-256 nepromijenjeni; hostnameovi nisu mijenjani; 0 sesija `predix` na novom servisu nakon testa.
- **Izvorna baza:** `test_predix` na `postgis` postoji, `datallowconn=t`, ACL NULL, 0 sesija; nije mijenjana (samo `SELECT`/`pg_dump`).

## 8. Odstupanja / napomene

- Pri usporedbi svih 152 kontejnera razlikuju se samo `StartedAt` za **`gha-tablio-runner`, `gha-tablio-docker-runner` i `fiskal_otel_collector`** — sva tri su u već postojećoj restart petlji (`unless-stopped`, 150 000–189 000 restarta); nepovezano s migracijom i nije dirano.
- Dump (pg_dump 16.13) vs. cilj 16.16: bez razlika u sadržaju.
- Kao ni prije, `predix` ima zadani PUBLIC CONNECT na `postgres`/`template1` (B5 faza 2 za `postgres` nije primijenjena) — nepromijenjeno, za kasniju odluku.

## 9. Zaštita podataka i rollback

- Izvor ostaje na `postgis` najmanje 7 dana (do ≥ 2026-11-25), bez automatskog brisanja; backupovi B1, B5, `m1-20261118T105014Z` netaknuti.
- Rollback nije izvršen i nije potreban. Ako zatreba: brisanje nove `test_predix` u `postgres` samo uz zasebno odobrenje vlasnika (nijedna aplikacija ne ovisi o njoj).
- Ostaju: nova `test_predix`, `test_predix_trial`, uloga `predix`.
- Scratchpad: `/tmp/claude-0/-opt-stacks-data/1ed1edf7-3495-4234-9050-aba754ea0872/scratchpad/` (bez tajni; `run-client*.sh` čitaju lozinku iz okruženja kontejnera tek pri izvođenju).

## 10. Nije napravljeno

Bez prebacivanja aplikacija, promjene hostnameova, DROP/RENAME/REVOKE/blokiranja izvora, restarta/recreatea, drugih migracija, brisanja backupova i Git operacija.

**Status:** `M1_TEST_PREDIX_MIGRATION_PASS` — STOPPED
