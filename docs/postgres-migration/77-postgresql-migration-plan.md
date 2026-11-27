# 77 — Plan migracije PostgreSQL baza (postgis → postgres)

Datum: 2026-11-18. Status: **PLAN — ništa nije izvršeno ni odobreno.** Dokument je nastao čitanjem dokumenata 03, 04, 05, 57–60, 71, 72, 75 i Compose datoteka. Produkcija nije mijenjana, servis `postgres` nije pokrenut, nema migracije ni Git operacija. Nijedna tajna nije ispisana.

Napomena: dokument 76 ne postoji u direktoriju; plan se oslanja na 57–75.

> **Ažuriranje 2026-11-18 (dok. 85 i 86).** Odluke vlasnika nakon izrade plana:
> 1. **Legacy Uzorita aplikacija se gasi** (dok. 86). To su legacy kontejneri (`uzorita-*`, `tailscale-booking-browser`) i legacy aplikacijski objekti u bazi `postgres` na `postgis`. **Produkcijski tenant `uzorita` u Stay.hr ostaje aktivan** (živi u `stay_platform_db`) i nije predmet ove migracije.
> 2. **Predix se gasi** (dok. 85): baze `predix` i `test_predix` nisu više prisutne u `pg_database` na `postgis` (provjereno 2026-11-18). Ne računaju se kao aktivne baze; retci o njima ispod su povijesni.
> 3. **Gate D prema stvarnom inventaru (2026-11-18): 4 baze** — `finestar_erp_db`, `fiskal`, `mozzart_db`, `superclean_db` (PostGIS instaliran u sve četiri). Baza `postgres` više **nije** stavka gatea D: Uzorita se ne seli, nego se gasi; sama baza `postgres` ostaje na `postgis` kao administrativna baza.
> 4. **Stanje legacy objekata u bazi `postgres`: NIJE očišćeno.** Dump je napravljen (dok. 86, faza 1), ali legacy aplikacijske tablice, ekstenzije i rola `stay_uzorita_ro` još postoje; čišćenje je faza 5 i traži zasebno odobrenje.
>
> Brojke i tablice u nastavku su snimak od ranije u istom danu; gdje su u suprotnosti s ovom bilješkom, vrijedi ova bilješka.

## 1. Sažetak odluke

| Odredište | Broj | Baze |
|---|---|---|
| **`postgres`** (novi servis, PG 16.16, bez PostGIS-a) | **19** | vidjeti §2 |
| **`postgis`** — ostaju trajno | **5** | `farma_db`, `minidepo`, `stay_platform_test_db`, `test_finestar_erp_db`, `test_stay_platform_test_db` |
| **`postgis`** — ostaju **do zatvaranja gatea D** (PostGIS ovisnost nije opovrgnuta) | ~~6~~ **4** (ažurirano 2026-11-18) | `finestar_erp_db`, `fiskal`, `mozzart_db`, `superclean_db`. ~~`postgres` (Uzorita)~~ — legacy se gasi (dok. 86), nije za migraciju; ~~`predix`~~ — uklonjen (dok. 85) |
| **`immich-db`** (već ostvareno) | 1 | `immich` (aktivna), `immich_failed_20261115t150714z_` (arhiva) |

Zbroj izvornih baza: 19 + 5 + 6 + 1 = 31.

Razlika prema dokumentu 03 (25 → postgres): dokument 03 označava 6 baza kao „UVJETNO” zbog PostGIS-a, ali **novi image `postgres-standard-local:16.16-…` namjerno nema PostGIS** (dok. 58 §4), pa te baze ne mogu na `postgres` bez nove odluke. Ovaj plan ih zato ne uključuje u prve valove, nego ih drži na `postgis` do gatea D (§4). Posljedica: `postgis` neće u prvoj fazi biti „samo PostGIS” servis; zadržat će 11 baza, a ne 5.

## 2. Baze koje idu u `postgres` (19)

Nijedna ne zahtijeva PostGIS ni vchord. „Ext.” su ekstenzije koje image mora imati (sve su u imageu; dok. 58 §4).

| # | Baza | MiB | Ext. | Potrošači (trenutačni host = `postgis`) | Varijabla/konfiguracija koja se mijenja |
|---|---|---|---|---|---|
| 1 | test_predix | 13 | — | vlasnik predix; klijenti nepotvrđeni | test endpoint u env/CI |
| 2 | test_qubit_user | 12 | — | klijenti nepotvrđeni | test endpoint u env/CI |
| 3 | test_stay_platform_db | 13 | — | klijenti nepotvrđeni | `TEST_DB_*` (razlučiti od ostala dva test_stay) |
| 4 | omnimsgio | 8 | — | omnimsgio-api, -gateway, -worker, -web | `DATABASE_URL` |
| 5 | parkschloss | 7 | — | parkschloss-api | `DATABASE_URL` |
| 6 | tablio_platform_db | 10 | — | tablio_django, tablio_celery_worker | `DB_HOST` |
| 7 | roamkit (staging) | 18 | — | roamkit-api/celery/beat/web-staging | `POSTGRES_HOST` |
| 8 | roamkit_production | 17 | — | roamkit-api/celery/beat/web-production | `POSTGRES_HOST` (runtime.env) |
| 9 | chatwoot | 21 | pgvector 0.8.2, pg_trgm, pgcrypto, pg_stat_statements | chatwoot-rails, -sidekiq, **chatwoot-backup** | `POSTGRES_HOST`, `PGHOST` (backup) |
| 10 | fiskal_f1_pts_smoke | 9 | pgcrypto | f1-pts-api | `DATABASE_HOST` |
| 11 | stay_platform_db | 49 | pageinspect | stay_django, stay_celery_worker/beat, stay_web_booking | `DB_HOST` (**ne** `UZORITA_DB_HOST` — vidjeti §5) |
| 12 | mailblocklist | 36 | — | mailserver-mailadmin, -mailindex-sync, -mail-mcp | `DATABASE_URL` + konfiguracija mailservera |
| 13 | snappymail | 7 | — | snappymail (+ wrapper/trajna konfiguracija) | `SNAPPYMAIL_DB_HOST` + provjera config prioriteta |
| 14 | nextcloud | 143 | — | nextcloud, nextcloud-cron | `POSTGRES_HOST` **i** `config.php` (`dbhost`) |
| 15 | headscale | 9 | uuid-ossp | headscale; qubit (`HEADSCALE_DB_*`) | `DATABASE_HOST` + `HEADSCALE_DB_HOST` |
| 16 | powerdns | 7 | — | powerdns | `gpgsql-host` u PowerDNS konfiguraciji |
| 17 | qubit_user | 22 | **pg_cron 1.6** | qubit; 7 cron jobova | `DB_HOST`/`POSTGRES_HOST`; vidjeti §6.2 |
| 18 | racunai_intermediary | 104 | — | racunai_mps, finestar_erp* (`GATEWAY_DATABASE_URL`) | samo host u `GATEWAY_DATABASE_URL`; ERP baza ostaje na postgis |
| 19 | crowdsec | 38 936 | — | crowdsec-importer, -scheduler, -django, -firewall-bouncer | `POSTGRES_HOST` na **svim** writerima |

Napomene: `headscale`, `powerdns`, `qubit_user`, `snappymail` imaju poznato neslaganje verzije kolacije (2.31 → 2.36). Restore ponovno gradi sve indekse na novom clusteru, pa nije potreban zaseban REINDEX; samo to treba potvrditi u validaciji (dok. 05).

## 3. Baze koje ostaju u `postgis`

### 3.1 Trajno (5)

| Baza | Razlog |
|---|---|
| farma_db | 9 geometry stupaca, GiST, funkcije/pogledi (dok. 03, 05). SQL ekstenzije 3.4.3 / lib 3.6.2 — dok. 71: restore uspijeva samo uz 18 dokumentiranih izuzetaka |
| minidepo | 5 geometry stupaca SRID 4326, 5 GiST |
| stay_platform_test_db, test_finestar_erp_db, test_stay_platform_test_db | testni workflow zahtijeva PostGIS (dok. 03: ZADRŽATI) |

### 3.2 Privremeno, do gatea D (ažurirano 2026-11-18: 4 baze)

**Uzorita (baza `postgres`) više nije u ovoj tablici.** Prethodni redak („postgres (Uzorita aplikacija): dokaz da Uzorita ne koristi PostGIS, zatim restore bez PostGIS-a”) je zamijenjen odlukom o gašenju. Razdvajanje:

| Dio | Stanje (2026-11-18) |
|---|---|
| Legacy Uzorita aplikacija i kontejneri (`/opt/stacks/uzorita/rooms/code/backend`) | rade; gase se u fazi 4 (dok. 86) |
| Legacy aplikacijski objekti u bazi `postgres` na `postgis` (33 `public` tablice, `tiger`, `topology`, ekstenzije postgis/topology/tiger_geocoder/fuzzystrmatch) | **postoje, NIJE očišćeno**; dump u `backups/` (dok. 86); čišćenje = faza 5, uz odobrenje |
| Baza `postgres` kao administrativna baza | ostaje na `postgis` (`cron.database_name`, admin konekcije); **ne brisati i ne seliti** |
| Produkcijski tenant `uzorita` u Stay.hr (`stay_platform_db`) | **ostaje aktivan**; nije legacy |
| Veza `UZORITA_DB_*` + rola `stay_uzorita_ro` | **preostala veza**: postavljene u 4 Stay kontejnera (stay_django, stay_celery_worker, stay_celery_beat, stay_web_booking); koristi je samo jednokratni `apps/legacy_import`. Uklanja se u fazi 3 (Stay), rola u fazi 5 |

| Baza | Dokaz PostGIS ovisnosti | Što treba za premještaj |
|---|---|---|
| finestar_erp_db | nema prostornih objekata, ali Django **GIS backend** (`ENGINE`) | promjena `ENGINE` na obični PostgreSQL + proba migracija |
| superclean_db | isto, Django GIS backend | isto |
| fiskal | nema prostornih objekata; bootstrap skripta kreira PostGIS | bootstrap bez PostGIS-a + proba; ili restore s PostGIS-om izuzetkom |
| ~~predix~~ | **uklonjeno iz inventara (dok. 85, projekt se gasi)** — baza više nije u `pg_database` | — |
| mozzart_db | nema app kandidata; SQL 3.4.3; dok. 71 PASS_WITH_EXCEPTIONS (15 izostavljenih stavki) | potvrda SQL bootstrapa/drivera |

Dok. 03/05: „nula app kandidata” **nije dokaz odsutnosti runtime SQL-a**. Zato nijedna od ovih 4 baze ne ide u valove 1–5; svaka traži zaseban odobreni gate i, ako se odobri, vlastiti val po §7.

## 4. Posebne ekstenzije — pregled po bazi

| Ekstenzija | Baze | Dostupno na `postgres` | Napomena |
|---|---|---|---|
| PostGIS (+topology, tiger) | farma_db, minidepo, postgres, finestar_erp_db, fiskal, mozzart_db, predix, superclean_db, 3 test PostGIS, (immich — stara kopija) | **NE** (namjerno) | sve su u §3 |
| pgvector 0.8.2 | chatwoot (3 IVFFlat indeksa); immich | DA | chatwoot: provjera indeksa valid/ready, AI lookup |
| VectorChord 1.1.1 | samo immich (2 vchordrq) | NE (ispravno) | immich je na `immich-db` |
| pg_cron 1.6 | samo qubit_user | DA (v1.6.7, preload) | `cron.database_name` mora biti `qubit_user` — §6.2 |
| pg_trgm, pgcrypto, pg_stat_statements, uuid-ossp, pageinspect, fuzzystrmatch | chatwoot; fiskal_f1_pts_smoke; headscale; stay_platform_db; postgres/farma | DA | `pg_stat_statements` je u preloadu |
| Bez dodatnih ekstenzija | crowdsec, mailblocklist, nextcloud, omnimsgio, parkschloss, powerdns, racunai_intermediary, roamkit(×2), snappymail, tablio, test_predix, test_qubit_user | — | — |

## 5. Ovisnosti aplikacija i hostnameovi

Trenutačno **svi** aplikacijski kontejneri koriste DB host `postgis` (port 5432, ista Docker mreža `postgis`), osim `immich_server` i `immich_media_operations` (`immich-db`). Ciljni hostname za migrirane baze: **`postgres`** (container_name; servis je na mrežama `postgis`, `backend`, `hetzner_net`). Imena baza, korisnika i lozinki se **ne mijenjaju** (dok. 03).

Posebna pažnja:

1. **Stay** koristi dvije veze: `DB_HOST` (stay_platform_db → `postgres`) i `UZORITA_DB_HOST` (baza `postgres` kao `stay_uzorita_ro` → ostaje `postgis`). Zamjena pogrešne varijable prekida Uzorita čitanje. Rola `stay_uzorita_ro` i njezin ACL ne smiju se dirati. **Ažurirano 2026-11-18 (dok. 86):** `UZORITA_DB_*` je preostala veza prema legacy bazi i služi samo za jednokratni uvoz (`apps/legacy_import`, alias `uzorita_legacy`); Stay ne ovisi o njoj u runtimeu. Do faze 3 (uklanjanje varijabli iz 4 Stay kontejnera) i faze 5 (drop role) i dalje **ne dirati** rolu ni ACL, a pri premještaju `stay_platform_db` mijenjati samo `DB_HOST`, nikad `UZORITA_DB_HOST`. Tenant `uzorita` u Stayu nije legacy i ostaje.
2. **Legacy Uzorita** (uzorita-celery-worker/beat/booking-browser, `DB_NAME=postgres`) **se gasi** (dok. 86, faza 4) umjesto da čeka gate D; do gašenja ostaje na `postgis`.
3. **racunai_mps** i **finestar_erp\*** koriste `DATABASE_HOST` (ERP baza, ostaje na postgis) i `GATEWAY_DATABASE_URL` (racunai_intermediary, seli se). Mijenja se samo host u URL-u, `DATABASE_HOST` ostaje.
4. **chatwoot-backup** ima zaseban `PGHOST`; mora u isti prozor.
5. **nextcloud**: `POSTGRES_HOST` u env-u ne mijenja već upisani `config.php` — mijenjati oba i provjeriti učinkoviti `dbhost`.
6. **headscale ↔ qubit**: qubit ima vlastiti `HEADSCALE_DB_*`; mijenjaju se zajedno da operator ne izgubi mrežni pristup.
7. **powerdns** i **snappymail**: stvarni host je u konfiguraciji izvan env varijabli (wrapper/gpgsql); prije vala potvrditi prioritet izvora.
8. **Aplikacije izvan Dockera / udaljeni Tailscale klijenti** (endpoint `tailscale-postgis`) nisu u inventaru (dok. 01). Prije svakog vala potvrditi da za tu bazu nema vanjskih klijenata; endpoint `tailscale-postgis` prosljeđuje samo na `postgis` i **ne preusmjerava** se.
9. Promjena env-a traži **recreate klijentskog kontejnera** (ne restart). Aplikacijski compose/env izvori nalaze se u drugim stackovima (`/opt/stacks/*`), pa je popis točnih datoteka obvezan dio manifesta vala (dok. 04 §0.5), nije ovdje fiksiran.
10. **Neriješeno odstupanje (dok. 57 §6):** `nextcloud_immich_bridge` i `immich_machine_learning` i dalje imaju `DB_HOSTNAME=postgis` / `DB_DATABASE_NAME=immich`. Ne dira se u ovom planu; zasebna provjera i usklađivanje na `immich-db`. Stara `postgis/immich` ostaje netaknuta (zaštićena do najmanje 2026-11-22T17:05:12Z, dok. 56/57).

## 6. Preduvjeti (gate 0) — nijedan nije zatvoren

| # | Preduvjet | Stanje |
|---|---|---|
| G1 | Vlasnikovo odobrenje pokretanja servisa `postgres` (dok. 58: GO nije izdan) | otvoreno |
| G2 | RPO/RTO i prozori po valu (R09/O4) | nije zadano |
| G3 | `data-checksums` — konfiguracija ih uključuje (`--data-checksums`), nepovratno nakon prvog starta | potvrditi odluku (dok. 59: START_NOT_AUTHORIZED) |
| G4 | Svježi finalni dump po bazi pod write-freezeom (B1 iz 2026-11-18 vrijedi kao restore-testirana osnova, ne kao finalni snapshot) | po valu |
| G5 | Dopuna metapodataka (dok. 73/74) **primijenjena i testirana** — DB ACL (`REVOKE CONNECT … FROM PUBLIC` za chatwoot, nextcloud, crowdsec…), `ALTER DATABASE SET`, `pg_hba` | dok. 72 §3: još nije testno primijenjena |
| G6 | HBA za `postgres`: ekvivalent produkcijskog (chatwoot-only pravilo + `reject`), odluka o `trust` na loopbacku | otvoreno |
| G7 | Manifest potrošača po bazi potpisan (§5, točka 9) | otvoreno |
| G8 | Disk: rezerva ≥ 80 GiB; za crowdsec ≈ 219,5 GiB budžet (dok. 60 BL-6) | provjeriti prije svakog vala |
| G9 | Test restore na **novom** `postgres` servisu: dump iz `postgis` → `pg_restore --exit-on-error` (dok. 71 je to dokazao samo na izoliranom kontejneru) | otvoreno |

### 6.1 Pokretanje `postgres` (jednom, zasebno odobreno)

Postupak iz dok. 58 §9: ciljani `docker compose -f docker-compose.postgres-new.yml up -d --no-deps --no-build --pull never postgres` (bez `--force-recreate`, bez necilјanog `up` koji bi recreateao `immich-db`). Prije/poslije provjeriti da su `postgis` i `immich-db` ostali s istim ID-em i `StartedAt`. Zatim **stati**.

### 6.2 Posebna odluka: `cron.database_name`

Compose trenutačno postavlja `cron.database_name=postgres`; za `qubit_user` mora biti `qubit_user` prije restorea. Najčišće: izmijeniti vrijednost u Compose datoteci **prije prvog starta** (odobrena izmjena datoteke), da nema dodatnog restarta. `cron.launch_active_jobs=off` ostaje do cutovera qubit_user.

## 7. Siguran redoslijed — jedna baza po jednu

Pravilo: **jedna baza (ili nerazdvojiva skupina writera) u jednom prozoru**; sljedeća tek nakon zatvorene validacije i stabilnog razdoblja (preporuka ≥ 24 h za produkcijske, ≥ 1 h za testne). Zaustaviti se na prvom neuspjehu.

| Korak | Baza | Razlog pozicije |
|---|---|---|
| 0 | Pokretanje `postgres`, prazan cluster, probni restore ≥ 1 baze (G9) | dokaz target puta |
| 1 | ~~test_predix~~ | **ukinuto (dok. 85: Predix se gasi, baza više ne postoji)**; prvi stvarni val postaje korak 2 |
| 2 | test_qubit_user | isto; **bez** uvoza produkcijskih cron jobova |
| 3 | test_stay_platform_db | isto; prvo potvrdi vlasnika |
| 4 | tablio_platform_db | mala, običan PG backend |
| 5 | parkschloss | mala, jedan writer |
| 6 | omnimsgio | 4 klijenta; zaustaviti sve writere |
| 7 | roamkit (staging) → | proba prije produkcije |
| 8 | roamkit_production | nakon uspješnog stagingа |
| 9 | fiskal_f1_pts_smoke | potvrditi vlasnika smokea |
| 10 | chatwoot | pgvector/IVFFlat + backup PGHOST |
| 11 | stay_platform_db | Uzorita veza ostaje; **ne** pokretati `migrate` kao probu |
| 12 | mailblocklist | utječe na filtriranje pošte |
| 13 | snappymail | |
| 14 | nextcloud | `config.php` |
| 15 | headscale | zajedno s `HEADSCALE_DB_HOST` u qubitu; sačuvati operatorski pristup |
| 16 | powerdns | DNS kontinuitet; stvarni gpgsql config |
| 17 | qubit_user | zadnji među malima: pg_cron, §6.2 + dok. 04 §4 |
| 18 | racunai_intermediary | samo URL host; nakon provjere da ERP radi |
| 19 | crowdsec | najveća (38,9 GiB), zasebni izmjereni prozor, disk gate, bez paralelnih restorea |

Zatim, **tek uz zasebno odobrenje gatea D**: ostale 4 (§3.2: finestar_erp_db, fiskal, mozzart_db, superclean_db), svaka kao vlastiti val. Uzorita (`postgres`) više nije zadnji val: legacy se gasi po fazama 3–5 iz dok. 86, a baza `postgres` ostaje na `postgis`.

### 7.1 Postupak za jednu bazu (predložak)

1. **Verify (read-only):** ID/`StartedAt` `postgis`, `immich-db`, `postgres`; izvor i cilj dostupni; slobodan disk; izvorni broj redaka i veza (`pg_stat_activity`) te popis writera iz manifesta.
2. **Priprema cilja:** `CREATE DATABASE … TEMPLATE template0 ENCODING 'UTF8' LOCALE_PROVIDER libc LOCALE 'en_US.utf8'`, `OWNER`, role iz `globals.sql` (nikad ne stvarati istu superuser rolu bez potrebe).
3. **Probni restore** u prazan cilj iz svježeg dumpa uz `--exit-on-error`; validacija iz dok. 05 (ekstenzije, sheme, COUNT po tablici, sekvence, indeksi valid/ready, ACL). Cilj ostaje bez klijenata. Ako prođe, probnu bazu **ne brisati** bez odobrenja — preimenovati u `<ime>_probe_<datum>` ili ponoviti restore s `--clean` samo na cilju, nikad na izvoru.
4. **Write-freeze:** pauzirati writere vala (web/API, Celery worker/beat, importeri, backup petlje, CI); drenirati transakcije; potvrditi `pg_stat_activity` bez pisanja.
5. **Fence izvora:** `REVOKE CONNECT ON DATABASE <db> FROM <app role>` + `pg_terminate_backend` za preostale sesije (ne globalno za rolu ako služi bazama koje ostaju). Zapisati točne `datacl` vrijednosti za povrat.
6. **Finalni dump** (`pg_dump -Fc`, kroz `postgis`, lozinka ne u komandnoj liniji) → hash (SHA-256) → off-host kopija (Borg, dok. 70/74; `BORG_PASSCOMMAND` iz dok. 75).
7. **Restore** na cilj istim postupkom kao u probi; zatim ACL/`ALTER DATABASE SET` iz dopune (G5) **zadnje**; `ANALYZE`.
8. **Usporedba:** COUNT/checksum po tablici pod istim freezeom, sekvence, ACL, ekstenzije. Svaka neobjašnjena razlika = **STOP + rollback** (§8.1).
9. **Preusmjeravanje:** promijeniti samo host u odobrenim env izvorima; recreate klijenata vala; potvrditi iz klijenta da stvarno gađa `postgres` (`pg_stat_activity` na cilju, 0 novih veza na izvoru).
10. **GO/NO-GO** prije prvog produkcijskog pisanja, zabilježiti `T_write`; kontrolirana write transakcija i poslovni smoke bez vanjskih nuspojava (bez stvarnih poruka, fiskalizacije, e-pošte, webhookova).
11. **Backup nove baze** (prvi dump s `postgres` servisa + hash) i ažuriranje backup politike (dok. 60).
12. **Izvor ostaje** (fenced) — bez DROP-a. Brisanje samo uz izričitu uputu i odobrenu retenciju.

## 8. Rollback

### 8.1 Prije `T_write` (cilj još nije primio nijedan upis) — bez gubitka podataka

1. Zaustaviti klijente vala.
2. Vratiti stare vrijednosti host varijabli (zapisane u koraku 1 manifesta); recreate klijenata.
3. Vratiti `datacl` izvora na zabilježeno stanje (ukloniti fence).
4. Pokrenuti writere na izvoru; smoke test.
5. Cilj ostaviti za analizu (preimenovati), ne brisati.

Izvor je tijekom cijelog vremena nepromijenjen, pa je ovo potpuni povrat.

### 8.2 Nakon `T_write` (cilj primio upise)

Povrat bez gubitka zahtijeva obrnuti prijenos: zaustaviti writere → `pg_dump` cilja → restore u **novu** bazu na `postgis` (`<db>_rb_<datum>`; stara izvorna ostaje kao rezerva, ne prepisuje se) → zamjena imena u zasebnom odobrenom koraku → vratiti host varijable. Alternativa uz prihvaćen gubitak: povrat 8.1 i odbacivanje upisa nakon `T_write`. Odluku donosi vlasnik; zato `T_write` i trajanje promatranja moraju biti zabilježeni.

### 8.3 Rollback na razini servisa

Ako se `postgres` servis pokaže nestabilnim: zaustaviti **samo** njega (`docker stop postgres`) i vratiti klijente na `postgis` po 8.1/8.2. `postgis`, `immich-db` i njihov PGDATA se nikad ne dotiču. Ne brisati `/opt/stacks/data/postgres-standard/data` bez izričite uputa.

### 8.4 Posebno

- **qubit_user:** pri rollbacku ostaju source jobovi deaktivirani dok se target ne zaustavi; samo jedan scheduler smije biti aktivan (inače dupli exportovi/prune).
- **crowdsec:** rollback = povratak hosta (izvor nepromijenjen); dump 38,9 GiB ne ponavljati bez razloga.
- **chatwoot:** nakon rollbacka ponovno provjeriti backup `PGHOST`.

## 9. Zabrane i ograničenja

- Nema dodira nad `postgres/data` i `immich-postgres/data`; nema restarta `postgis`/`immich-db`; stara `postgis/immich` i `immich_failed_…` ostaju.
- Nema brisanja izvornih baza, `DROP`, ni uklanjanja ekstenzija na izvoru.
- Nema promjene imena baza/rola/lozinki usput.
- `postgis` zadržava `vchord` i `pg_cron` u preloadu dok se razdioba ne dovrši; restart tog servisa je zaseban zahvat nakon svih valova (dok. 04 val J).
- Neriješene odluke vlasnika: G1–G9, gate D (4 baze; ažurirano 2026-11-18), testna politika (3 baze), vlasnici test_* baza, nesklad `nextcloud_immich_bridge`/`immich_machine_learning`.

## 10. Što ovaj dokument ne tvrdi

- Popis potrošača i hostova temelji se na runtime/env inventaru iz dok. 01/57; **vanjski klijenti i konfiguracije izvan Dockera nisu provjereni** (NOT VERIFIED).
- Bazama bez aktivnih veza u trenutku mjerenja (npr. nextcloud, predix, headscale) veza je utvrđena samo iz env-a.
- Funkcionalna kompatibilnost zastarjelih PostGIS funkcija za `farma_db`/`mozzart_db` nije potvrđena (dok. 71 B3.3) — ne utječe na 19 baza u ovom planu.

**Oznaka:** `POSTGRES_MIGRATION_PLAN_READY_FOR_OWNER_REVIEW`
