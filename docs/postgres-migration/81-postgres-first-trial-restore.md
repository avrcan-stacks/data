# 81 — Prva probna obnova `test_predix` → `test_predix_trial` (PG 16.16)

Datum: 2026-11-18. Rezultat: **PASS**.

## 1. Preduvjeti

- Servis `postgres` (dok. 80): healthy. Baze prije testa: `postgres`, `template0`, `template1` — `test_predix_trial` i `test_predix` **nisu postojale** (provjera `count=0`).
- Izvor: B1 `test_predix.dump` (SHA-256 `a3c4f943…7c43`, jednak onome u B1 `SHA256SUMS`); TOC: 98 `TABLE DATA`, 853 zapisa, svi objekti vlasnik `predix`, **bez ekstenzija i bez ACL zapisa**.
- Jedini potrebni vlasnik: uloga `predix`. Nema ekstenzija ni drugih uloga u dumpu.

## 2. Izvedeno (redom)

1. **Uloga `predix`**: `CREATE ROLE predix;` + `ALTER ROLE predix WITH NOSUPERUSER INHERIT NOCREATEROLE NOCREATEDB LOGIN NOREPLICATION NOBYPASSRLS PASSWORD '…'` — točno dvije naredbe izdvojene iz B1 `globals.sql` (hash lozinke nije ispisan). *Ostale uloge iz `globals.sql` nisu stvarane.* **Trajna posljedica:** u clusteru `postgres` sada postoji uloga `predix` (potrebna za vlasništvo; nije brisana).
2. **B5 faza 1**, prilagođena samo imenom baze (`test_predix` → `test_predix_trial`):
   ```sql
   CREATE DATABASE test_predix_trial WITH TEMPLATE = template0 ENCODING = 'UTF8' LOCALE_PROVIDER = libc LOCALE = 'en_US.utf8';
   ALTER DATABASE test_predix_trial OWNER TO predix;
   ```
3. **Restore**: `docker exec postgres pg_restore --exit-on-error -U postgres -d test_predix_trial /backups/b1-…/test_predix.dump` → **rc 0, stderr prazan** (bez `--clean`, bez `--no-owner`).
4. **B5 faza 2**: za `test_predix` nema naredbi (nema ACL-a, komentara ni `search_path`), pa nije bilo što primijeniti.

## 3. Usporedba (produkcijski `postgis`/`test_predix`, `BEGIN READ ONLY … ROLLBACK`, ↔ `test_predix_trial`)

Isti upit nad obje baze; `diff` **prazan** (1463 retka u obje):

| Kategorija | Broj | Rezultat |
|---|---|---|
| Relacije (tablice, indeksi, sekvence) s vlasnikom i ACL-om (`pg_class`, 568) | 568 | identično, svi vlasnik `predix`, ACL `-` |
| Constraintovi (definicije) | 325 | identično |
| Indeksi (`indexdef`) | 391 | identično |
| Sekvence (`last_value`) | 79 | identično |
| Sheme (vlasnik/ACL), ekstenzije (samo `plpgsql`), funkcije, okidači, default ACL, DB-level `search_path` | — | identično |
| **Broj redaka** po tablici | 98 tablica, **561 redak** | identično; 98 = broj `TABLE DATA` u TOC-u dumpa |

Svojstva baze vs. B5 `db_properties.psv`: vlasnik `predix`, UTF8, libc `en_US.utf8`, nije template, allow_conn, conn_limit -1, `pg_default`, ACL `-` (NULL), komentar `-`, collation verzija `2.36` — **identično očekivanom** (psv koristi `false/true`, psql `f/t`).

Napomena o metodi: brojevi redaka uspoređeni su s *trenutnom* produkcijom (dump je napravljen 08:07); podudaranje pokazuje da se baza u međuvremenu nije mijenjala. Veličina obnovljene baze: 13 MB.

## 4. `pg_cron`

- `cron.launch_active_jobs=off`; `cron.database_name=postgres`.
- Ekstenzija `pg_cron` **nije kreirana** ni u `postgres` ni u `test_predix_trial`; shema `cron` i tablica `cron.job` ne postoje → nema poslova koje bi scheduler mogao izvršiti. Dump ne sadrži `pg_cron`.
- U `pg_stat_activity` postoji samo pozadinski proces `pg_cron launcher` (preload biblioteke, bez poslova); logovi pg_cron: samo poruke pokretanja/gašenja scheduler-a pri startu, bez izvršenih poslova.

## 5. Ostali kontejneri

`postgis` (429de7d1…, start 2026-06-26T21:46:10Z) i `immich-db` (ecb8d648…, start 2026-11-15T13:19:51Z): ID i StartedAt **nepromijenjeni**, `healthy`, restarts=0. `postgres` bez restarta, u logu nema FATAL/ERROR. Na produkciji su izvršeni samo read-only upiti.

## 6. Ostaje iza testa

- Baza `test_predix_trial` (13 MB) i uloga `predix` u servisu `postgres` — **nisu brisane** (zabrana brisanja); uklanjanje je zasebna odluka.
- Scratchpad (bez tajni osim `role-predix.sql`, 0600, sadrži hash lozinke): `/tmp/claude-0/-opt-stacks-data/1ed1edf7-3495-4234-9050-aba754ea0872/scratchpad/` — preporučeno ga obrisati kad više ne treba.
- Nije testirano: konekcija kao `predix` (HBA/lozinka), aplikacijski rad, veće baze s ekstenzijama (PostGIS u `postgres` ne postoji), ACL/`search_path` faza 2 (za ovu bazu prazna).
- Bez promjene hostnameova, migracije, brisanja ili Git operacija.

**Oznaka:** `FIRST_TRIAL_RESTORE_PASS — STOPPED`
