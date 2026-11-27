# 78 — Validacija obnove metapodataka (B5 dodatak) na izoliranom testnom okruženju

Datum: 2026-11-18. Status: **`B5_METADATA_RESTORE_VALIDATION_PASS`** (uz dokumentirana odstupanja, §5).

Produkcija je samo čitana (`BEGIN READ ONLY … ROLLBACK`). Nije pokrenut servis `postgres`, nije mijenjana nijedna postojeća testna baza, nije bilo Git operacija ni migracije aplikacija. `pg_hba.conf`/`postgresql.conf` iz B5 **nisu primijenjeni** nigdje. Nijedna tajna nije ispisana.

## 1. Okruženje i prethodna provjera (read-only)

- Korišteno postojeće izolirano okruženje iz B3: kontejner `pgrestore-test-b3-qubit-20261118T083027Z` (PG 16.13, `--network none`, bez portova, B1 mount `ro`, testni PGDATA). Kontejner je bio zaustavljen; **pokrenut je `docker start`** (isto kao u B3.3) i nakon testa ponovno zaustavljen — isto stanje kao prije.
- Prije testa: 36 baza u clusteru (uključujući sve produkcijske nazive, `farma_db_b32`, `mozzart_db_b32`, `restore_boot`, template). Sve postojeće testne baze imaju `datacl = NULL`, a nazivi su **identični produkcijskima**, pa se `CREATE DATABASE` iz B5 ne može izvesti nad njima bez brisanja.
- Zaključak: **brisanje/izmjena postojećih testnih objekata nije bila potrebna.** Test je izveden na novim bazama sa sufiksom `_m78` (§2). Postojećih 36 baza nakon testa: broj nepromijenjen (36).
- Slobodno na disku: 370 GB.

## 2. Postupak

1. Iz `statements/ordered/01-…` i `02-…` generirane su kopije (u scratchpadu, `0600`) u kojima je promijenjen **samo token imena baze** (`DATABASE <ime>` → `DATABASE <ime>_m78`). Imena rola (`OWNER TO`, `TO`/`FROM` grantee) nisu mijenjana — provjereno `diff`-om (faza 2: razlika samo u sufiksima baza) i brojanjem.
2. Jedina logička izmjena: u fazi 1 je za `postgres` odkomentiran `CREATE DATABASE` (u testu je nova baza `postgres_m78`; u pravom clusteru `postgres` već postoji).
3. Faza 1 (62 naredbe) → 31 nova baza; ekstenzije (test redoslijeda `search_path`); faza 2 (13 naredbi); usporedba s produkcijom.
4. Uloge su već postojale u testnom clusteru (obnovljene iz `globals.sql` u B3; 21 uloga + test-only `restore_admin`). Redoslijed „globals prije faze 1” nije ponovno testiran.

## 3. Rezultati

| # | Provjera | Rezultat |
|---|---|---|
| 1 | Faza 1: `ON_ERROR_STOP`, 62 naredbe | **PASS** — rc 0, 31 baza stvorena |
| 2 | Faza 2: `ON_ERROR_STOP`, 13 naredbi (ACL, komentar, `search_path`) | **PASS** — rc 0 |
| 3 | Svojstva (vlasnik, encoding, locale provider, collate/ctype, template, allow_conn, conn_limit, tablespace, komentar) 31 baza vs. produkcijska polazna vrijednost (`verification/expected/db_properties.psv`) | **PASS** — 0 razlika osim očekivanih (§5.1–5.3) |
| 4 | Komentar `postgres` (`shobj_description`) | **PASS** — „default administrative connection database” |
| 5 | `search_path` `farma_db`: `"$user", public, tiger, topology`; `postgres`: `"$user", public, topology, tiger` (vs. `expected/database_role_settings.txt`) | **PASS** — identično |
| 6 | **Efektivni database ACL** (`aclexplode(coalesce(datacl, acldefault))`) — 152 retka, produkcija ↔ test | **IDENTIČNO** (0 razlika) |
| 7 | **Matrica prava** `has_database_privilege`: 18 ne-superuser rola × 31 baza × {CONNECT, CREATE, TEMPORARY} = 1674 ćelije (1039 „true”) | **IDENTIČNO** (0 razlika) |
| 8 | Stvarne konekcije kao aplikacijske uloge (16 slučajeva, §4) | **PASS** — 16/16 usklađeno s produkcijom |
| 9 | B5 `SHA256SUMS` prije/poslije i B1 `SHA256SUMS` | **OK** — nepromijenjeno |

Superuseri: produkcija `farma_app, postgres, qubit`; test isti + `restore_admin` (test-only). Superuseri su izuzeti iz matrice (zaobilaze ACL).

## 4. Nenamjerno proširenje pristupa — zaključak

**Nema proširenja pristupa.** Efektivni ACL i matrica prava na obnovljenim bazama identični su produkcijskima. Konekcijski testovi (uloga → baza):

| Test | Očekivano (= produkcija) | Rezultat |
|---|---|---|
| `chatwoot` → `nextcloud_m78` / `nextcloud` → `chatwoot_m78` | zabranjeno (PUBLIC CONNECT povučen) | zabranjeno ✔ |
| `nextcloud` → `nextcloud_m78`; `chatwoot` → `chatwoot_m78` | dopušteno | dopušteno ✔ |
| `chatwoot` → `crowdsec_m78` | zabranjeno | zabranjeno ✔; `crowdsec` → `crowdsec_m78` dopušteno ✔ |
| `fiskal` → `immich_m78` | zabranjeno | zabranjeno ✔ |
| `stay_uzorita_ro` → `postgres_m78`: `SELECT` / `CREATE SCHEMA` | dopušteno / zabranjeno | ✔ / ✔ (eksplicitni `GRANT CONNECT` radi) |
| `powerdns` → `powerdns_m78` `CREATE SCHEMA`; `chatwoot` isto | dopušteno / zabranjeno | ✔ / ✔ (`GRANT ALL` samo za `powerdns`) |
| `chatwoot` → `tablio_m78` (baza s NULL ACL) | dopušteno (zadani PUBLIC CONNECT, kao u produkciji) | ✔ |

Posebno: `GRANT TEMPORARY … TO PUBLIC` (crowdsec, immich) **ne** daje CONNECT; potvrđeno. Redoslijed `REVOKE … FROM PUBLIC` pa `GRANT` mora ostati kao u B5 (obrnuto bi poništilo REVOKE).

## 5. Odstupanja (sva očekivana ili test-specifična)

1. **Verzija collation 2.31 → 2.36** za crowdsec, headscale, mozzart_db, powerdns, qubit_user, snappymail, test_qubit_user (nova baza dobiva verziju trenutačne glibc). Poznato iz dok. 57/72; nije greška.
2. **Eksplicitni ACL jednak zadanom postaje `NULL`** u novoj bazi: `farma_db, fiskal, mozzart_db, omnimsgio, predix, roamkit, stay_platform_db, superclean_db, tablio_platform_db` (`powerdns` ima dodatnog granteea pa zadržava eksplicitni ACL). Efektivna prava su ista (potvrđeno točkom 6/7). Ne treba ih „popravljati”.
3. **Redoslijed elemenata ACL-a** razlikuje se za `crowdsec` i `immich` (`{=T/x,x=CTc/x}` ↔ `{x=CTc/x,=T/x}`); isti skup prava.
4. **`postgres`:** test je stvorio `postgres_m78` (CREATE odkomentiran). U pravom clusteru ostaje komentiran. Vlasnik `postgres`, ACL i komentar potvrđeni; ACL `{=Tc/postgres,postgres=CTc/postgres,stay_uzorita_ro=c/postgres}` identičan.
5. **`immich` ACL zaključava vlasnika:** `REVOKE ALL … FROM immich` + `GRANT CREATE,TEMPORARY` ostavlja ulozi `immich` **bez CONNECT**. To je vjerna kopija produkcije (provjereno: `psql -U immich -d immich` na produkciji → „permission denied for database”; jedna neuspjela probna konekcija, bez promjena). Moje tri početne provjere „immich smije” bile su kriva očekivanja; ispravno je „zabranjeno”. **Ne primjenjivati te 4 naredbe na živu Immich bazu** — aplikacija bi izgubila pristup. Za plan 77 nije relevantno (Immich ne ide na `postgres`), ali ACL `immich-db` baze nije ovdje uspoređivan.
6. **Ekstenzije mijenjaju `search_path` same:** skripte `postgis_topology`/`postgis_tiger_geocoder` dodaju sheme redom instalacije — `topology` pa `tiger` daje `…, topology, tiger`; `tiger` pa `topology` daje `…, tiger, topology` (provjereno na `ordertest_m78`). U testu eksplicitni `SET` **prije** ekstenzija nije bio poništen, ali se na to ne treba osloniti: naredbu primijeniti **nakon** instalacije ekstenzija (već je u fazi 2).
7. **Ograničenja testa:** PG 16.13 (cilj je 16.16); ekstenzije PostGIS 3.6.2 (cilj `postgres` ih nema); uloge su već postojale; `03-template_postgis-optional.sql` nije testiran; podaci nisu obnavljani (samo metapodaci). Za 19 baza iz plana 77 relevantne su samo naredbe za `chatwoot`, `crowdsec`, `nextcloud`, `powerdns` (REVOKE/GRANT) — sve su provjerene. `farma_db`/`postgres` (`search_path`, GRANT) vrijede za servis `postgis`.

## 6. Preporučeni redoslijed primjene metapodataka (potvrđen)

Na ciljnom servisu, kao superuser:

1. `globals.sql` (role). Ne stvarati dodatne superusere.
2. Faza 1: `CREATE DATABASE … TEMPLATE template0 …` + `ALTER DATABASE … OWNER TO` — **samo za baze koje se sele u tom valu** (po jedna baza, kao u planu 77); `postgres` ne stvarati.
3. `pg_restore --exit-on-error` (za `farma_db`/`mozzart_db` s `-L` listama, dok. 71).
4. Faza 2 za tu bazu: `REVOKE/GRANT … ON DATABASE`, `COMMENT`, `ALTER DATABASE … SET`. **Poslije** restorea i instalacije ekstenzija; unutar baze zadržati redoslijed REVOKE → GRANT.
5. Usporedba: `verification/queries/db_properties.sql` + efektivni ACL i matrica (upiti iz ovog testa; u scratchpadu).
6. Prije otvaranja prometa: `has_database_privilege` za aplikacijsku ulogu i `PUBLIC`; stvarna konekcija aplikacijskom ulogom.
7. **Ne primjenjivati** izvorne `pg_hba.conf`/`postgresql.conf` — novi servis ima vlastitu konfiguraciju (dok. 58/59); HBA se definira zasebno (odluka o `trust`, dok. 72 §4).

Predlažem da se filtriranje faza 1/2 po bazi doda u skriptu vala (jedna baza → njezine 2–4 naredbe), umjesto primjene cijelih datoteka.

## 7. Što je ostalo iza testa

- U testnom clusteru: **32 nove baze** `*_m78` (31 + `ordertest_m78`), s `ordertest_m78` samo za demonstraciju redoslijeda ekstenzija. Nisu brisane (nema odobrenja); mogu se ukloniti zasebnom odlukom. U `immich_m78`/`powerdns_m78` privremeno stvorene sheme (`s_pdns`) uklonjene su; `s1`/`s_ro`/`s_x` nisu ni nastale (zabranjeno).
- Scratchpad: `/tmp/claude-0/-opt-stacks-data/9dfb10d1-51a9-4411-bf42-a01bb1def17f/scratchpad/` (`m78-01-create-databases.sql`, `m78-02-post-restore-database-settings.sql`, `prod-*.txt`, `test-*.txt`; bez tajni).
- Kontejner testa je zaustavljen. Produkcija: `postgis` (start 2026-06-26, restarts=0) i `immich-db` (start 2026-11-15, restarts=0) nepromijenjeni; servis `postgres` ne postoji.

## 8. Zaključak

**PASS.** B5 metapodaci reproduciraju svojstva, vlasništvo, komentar, `search_path` i database-level prava produkcije bez ikakvog proširenja pristupa (efektivni ACL i matrica 1674 ćelije identični). Preostala odstupanja su očekivana (collation verzija, normalizacija zadanog ACL-a, redoslijed elemenata ACL-a) ili test-specifična. Jedan oprez: ACL za `immich` ne primjenjivati na živu bazu.
