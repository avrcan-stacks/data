# 71 — B3: izolirani restore test (B1 dumpovi)

Datum: 2026-11-18. Pokušaj 1: 08:30 UTC; pokušaj 2: 08:36–08:45; B3.1 (`qubit_user`): 08:49–09:01; B3.2 (analiza): read-only; **B3.3 (`farma_db`, `mozzart_db`): 09:10–09:13 UTC**. Status: **`B3_RESTORE_TEST_29_PASS_2_PASS_WITH_EXCEPTIONS`** — 29 baza PASS (strogi restore bez iznimki), 2 baze **PASS_WITH_EXCEPTIONS** (`farma_db`, `mozzart_db`; dokumentirane izostavljene stavke), 0 FAIL, 0 NOT TESTED. Funkcionalna kompatibilnost zastarjelih PostGIS funkcija za aplikacije **nije u potpunosti potvrđena** (vidjeti B3.3).

Izvor: `/opt/stacks/data/backups/b1-20261118T080633Z/` (SHA-256 manifest prije testa: 157/157 OK). Skripta: `/tmp/claude-0/-opt-stacks-data/620aaa91-5a04-418f-bd25-15f05daf2ede/scratchpad/b3-restore.sh` (bez tajni). Radni direktorij testa: `/opt/stacks/data/backups/b3-restore-test-20261118T083027Z/` (`0700`, 526 MB; logovi i rezultati).

## Okruženje testa (provjereno)

| Stavka | Vrijednost |
|---|---|
| Kontejner | `pgrestore-test-b3-20261118T083027Z`, iz `postgis-local:16-bookworm-postgis3-cron-vchord1.1.1` |
| Mreža | `--network none`, 0 objavljenih portova, `listen_addresses=''` (samo unix socket u kontejneru) |
| Mountovi | samo novi PGDATA `…/b3-restore-test-…/pgdata` (rw) i B1 direktorij kao `/b1` **read-only**; nema produkcijskih volumena ni Docker socketa |
| Resursi | 8 CPU, 24 GiB RAM (swap isti), `--pids-limit 2000`, `--cap-drop ALL` uz minimalne `CHOWN/SETUID/SETGID/DAC_OVERRIDE/FOWNER`, `no-new-privileges` |
| Ekstenzije u imageu | postgis/topology/tiger_geocoder **3.6.2** (jedina instalacijska verzija), vchord 1.1.1, vector 0.8.2, pg_cron 1.6, pgcrypto, pg_trgm, cube, earthdistance, unaccent, uuid-ossp, pg_stat_statements, pageinspect, fuzzystrmatch — sve potrebne prisutne |
| pg_cron | `shared_preload_libraries=vchord,pg_cron`, `cron.database_name=postgres` (u toj bazi nema ekstenzije, kao u produkciji), **`cron.launch_active_jobs=off`** (uključeno od inicijalizacije); `log_min_error_statement=panic` (da se SQL s hashevima ne zapisuje u logove) |
| Zaštite | watchdog: prag 200 GB slobodno (najmanje izmjereno 408 GB), I/O pressure; opterećenje ≤ 4,05 |
| Bootstrap superuser | `restore_admin` (da globals ne kolidira s ulogom `postgres`) i pomoćna baza `restore_boot` — nisu dio usporedbe |

## Rezultati

| Korak | Izlazni kod | Napomena |
|---|---|---|
| Globals (`psql -v ON_ERROR_STOP=1 -f globals.sql`) | **0** | 0 redaka na stderr; sadržaj nije ispisan |
| Kreiranje 31 baze (vlasnik, kodiranje, locale iz produkcije) | 0 | |
| `chatwoot` (`pg_restore --exit-on-error`) | **0** | |
| `farma_db` | **1** | **ZAUSTAVLJENO** (vidjeti niže) |
| 29 preostalih baza (uključujući `crowdsec`, `qubit_user`, `immich`) | — | **nisu pokrenute** |
| Usporedba baza/rola/ekstenzija/objekata/redaka, pg_cron provjere | — | **nisu izvršene** (test prekinut prije verifikacije) |

Test kontejner je zaustavljen (`Exited (0)`), **kontejner i PGDATA su zadržani** za pregled (brisanje samo uz tvoje odobrenje). Produkcijski `postgis` i `immich-db` rade neizmijenjeno (healthy); lokalni B1 backup i Borg arhive nisu diran; nema Git operacija.

## Pogreška: `farma_db`

```
pg_restore: error: could not execute query: ERROR:  function "st_asgeojson" already exists with same argument types
Command was: CREATE FUNCTION public.st_asgeojson(r record, geom_column text DEFAULT ''::text, maxdecimaldigits integer DEFAULT 9, pretty_bool boolean DEFAULT false, id_column text DEFAULT ''::text) ... AS '$libdir/postgis-3', 'ST_AsGeoJsonRow';
```

**Uzrok (potvrđen read-only upitima nad produkcijom):**
- U produkcijskoj `farma_db` PostGIS ekstenzija je u SQL verziji **3.4.3**, a biblioteka je **3.6.2** (`postgis_lib_version()=3.6.2`, `postgis_scripts_installed()=3.4.3`). Ekstenzija nikad nije nadograđena (`ALTER EXTENSION UPDATE`).
- U shemi `public` te baze postoji **12 „labavih" `st_*` funkcija koje nisu dio ekstenzije** (ostaci starijih nadogradnji), među njima `st_asgeojson(record, text, int, bool, text)`.
- `pg_dump` ne bilježi verziju ekstenzije, pa `CREATE EXTENSION postgis` na restoreu instalira **3.6.2** (jedina instalacijska verzija u imageu). PostGIS 3.6.2 sam kreira funkciju iste signature, a dump je zatim pokušava ponovno kreirati kao samostalnu → `already exists`.
- Isto vrijedi za svaku bazu s PostGIS SQL 3.4.3: `farma_db`, `postgres`, `mozzart_db`. Samo `farma_db` ima labave funkcije (kontrolirano: `postgres` i `mozzart_db` 0 labavih `st_asgeojson`; ostale baze nemaju labavih `st_*` funkcija), pa bi se ostale dvije trebale restaurirati, ali nije provjereno.

Dump je **cjelovit i čitljiv** (TOC i checksumi prolaze); problem je kompatibilnost restorea s `--exit-on-error` na ovom imageu, ne oštećenje podataka.

## Dodatni nalazi

1. **Praznina B1 sigurnosne kopije:** `pg_dump` bez `--create` i `pg_dumpall --globals-only` ne bilježe **ACL-ove baza** (`datacl` postavljen na 15 od 31 baza) niti **postavke po bazi** (`pg_db_role_setting` s `setdatabase<>0`: 3 retka). Test je zato kreirao baze samo s vlasnikom/kodiranjem/locale-om. Preporuka: dodatni izvoz tih metapodataka (read-only upit u `pg_database`/`pg_db_role_setting`) u dopunu B1 prije migracije.
2. **PostGIS neusklađenost u produkciji** (3.4.3 SQL / 3.6.2 lib u `farma_db`, `postgres`, `mozzart_db`) ostaje; svaka buduća nadogradnja ili migracija ekstenzije pogodit će `farma_db` istom greškom.
3. `pg_cron` provjere (7 poslova u `qubit_user`, nema izvršavanja) **nisu izvršene** jer `qubit_user` nije dosegnut.

## Odluka vlasnika (iz pokušaja 1; vlasnik je odabrao A uz ograničenja — vidjeti pokušaj 2)

- **A (preporuka):** nastaviti restore preostalih 29 baza na istom (zadržanom) PGDATA-u. Za `farma_db` (i `postgres`/`mozzart_db` ako zatreba): prethodno `CREATE EXTENSION postgis` pa `pg_restore` **bez `--exit-on-error`** za taj jedan objekt, ili `--exclude`/popis bez 12 labavih funkcija; izvedeno i dokumentirano kao izuzetak. Ostalih 28 baza ostaje na strogom `--exit-on-error`.
- **B:** ponoviti cijeli test na čistom PGDATA-u (uklanja djelomično stanje; zahtijeva brisanje testnog PGDATA-a uz tvoje odobrenje).
- **C:** prije nastavka riješiti labave funkcije u produkcijskoj `farma_db` (izmjena produkcije — nije u opsegu).


---

## Pokušaj 2 — nastavak (opcija A s ograničenjima vlasnika)

Skripta: `/tmp/claude-0/-opt-stacks-data/620aaa91-5a04-418f-bd25-15f05daf2ede/scratchpad/b3-continue.sh` (bez tajni). Zadržani su isti izolirani kontejner (`--network none`, 8 CPU / 24 GiB) i isti testni PGDATA; kontejner je samo ponovno pokrenut (`docker start`) s istom konfiguracijom (`cron.launch_active_jobs=off`, `shared_preload_libraries=vchord,pg_cron`, `cron.database_name=postgres`). `--exit-on-error` ostao je uključen za **svaku** bazu; nijedan konflikt nije tolerirana. `farma_db` nije ponovno pokušavana i ostaje FAIL/PENDING. Produkcijske baze nisu mijenjane (samo SELECT upiti).

### Tablica svih 31 baza

| # | Baza | Status | pg_restore rc | Napomena |
|---|---|---|---|---|
| 1 | chatwoot | **PASS** | 0 | |
| 2 | crowdsec | **PASS** | 0 | `-Fd -j4`, 440 s; 38 GB baza; ekstenzije/objekti isti |
| 3 | farma_db | **FAIL (PENDING)** | 1 | PostGIS 3.4.3 SQL → 3.6.2; labava funkcija `st_asgeojson(record,…)` već postoji (pokušaj 1); nije tolerirano |
| 4 | finestar_erp_db | **PASS** | 0 | |
| 5 | fiskal | **PASS** | 0 | |
| 6 | fiskal_f1_pts_smoke | **PASS** | 0 | |
| 7 | headscale | **PASS** | 0 | |
| 8 | immich | **PASS** | 0 | vchord 1.1.1 / vector 0.8.2 / PostGIS 3.6.2 isti kao izvor |
| 9 | mailblocklist | **PASS** | 0 | |
| 10 | minidepo | **PASS** | 0 | |
| 11 | mozzart_db | **FAIL** | 1 | `GRANT ALL ON FUNCTION public._st_concavehull(geometry) TO postgis` → *function does not exist* (funkcija iz PostGIS 3.4.3 SQL skripti ne postoji u 3.6.2); ista klasa uzroka kao `farma_db` |
| 12 | nextcloud | **PASS** | 0 | |
| 13 | omnimsgio | **PASS** | 0 | |
| 14 | parkschloss | **PASS** | 0 | |
| 15 | postgres | **PASS** (s napomenom) | 0 | PostGIS family obnovljen kao **3.6.2** (izvor 3.4.3); funkcije 947 → 952, indeksi 177 → 176 — posljedica verzije ekstenzije, ne gubitka podataka |
| 16 | powerdns | **PASS** | 0 | |
| 17 | predix | **PASS** | 0 | |
| 18 | qubit_user | **PASS (B3.1)** | 0 | pokušaj 2: FAIL (`CREATE EXTENSION pg_cron` → *can only create extension in database postgres*); B3.1 s `cron.database_name=qubit_user` + `cron.launch_active_jobs=off`: PASS, strogi `--exit-on-error`; vidjeti B3.1 |
| 19 | racunai_intermediary | **PASS** | 0 | |
| 20 | roamkit | **PASS** | 0 | |
| 21 | roamkit_production | **PASS** | 0 | |
| 22 | snappymail | **PASS** | 0 | |
| 23 | stay_platform_db | **PASS** | 0 | |
| 24 | stay_platform_test_db | **PASS** | 0 | |
| 25 | superclean_db | **PASS** | 0 | |
| 26 | tablio_platform_db | **PASS** | 0 | |
| 27 | test_finestar_erp_db | **PASS** | 0 | |
| 28 | test_predix | **PASS** | 0 | |
| 29 | test_qubit_user | **PASS** | 0 | nema pg_cron |
| 30 | test_stay_platform_db | **PASS** | 0 | |
| 31 | test_stay_platform_test_db | **PASS** | 0 | |

**Zbroj (nakon B3.1): 29 PASS, 2 FAIL, 0 NOT TESTED** (u pokušaju 2: 28/3/0). Globals: PASS (rc 0).

### Provjere nad 28 uspjelih baza

- **Baze i role:** svih 31 baza kreirano; popis baza i 21 korisnička rola s atributima **identični produkciji** (`diff` prazan).
- **Ekstenzije:** identične izvoru u 27 od 28 baza; razlika samo `postgres` (PostGIS 3.4.3 → 3.6.2, očekivano jer `pg_dump` ne bilježi verziju ekstenzije).
- **Broj objekata** (tablice, indeksi, sekvence, viewovi, funkcije, okidači): identičan u 27/28; razlika samo `postgres` (vidjeti gore).
- **Retci (3 najveće tablice po bazi, 84 uzorka):** 74 jednaka, 10 s malom razlikom (≤ 0,3 %) — u svih 9 egzaktnih usporedbi produkcija ima **više** redaka od obnovljene kopije, što je očekivano jer je produkcija živa (dump 08:06–08:10 UTC): iana_ipwhoislookup 3 771 138 vs 3 770 711; fiskal.worker_metrics 188 454 vs 188 416; nextcloud.oc_activity/oc_filecache/oc_job_runs; predix.bets_walletbalancesnapshot; racunai_intermediary.idempotency_keys/outbox_events; roamkit_production.esims_esimlifecycleevent. `crowdsec.monitoring_attackevent` (36 GB): produkcija je samo procjena (`reltuples` 41 507 640) nasuprot egzaktnom broju obnovljene kopije 41 754 683 — nije izravno usporedivo; nema znakova gubitka.
- **Veličina i resursi:** testni PGDATA 39 GB; najmanje slobodno 371 GB (prag 200 GB); I/O pressure najviše 2; opterećenje domaćina najviše 11,8 (8 CPU ograničenje testa); test kontejner bez restartova i OOM-a.

### `qubit_user` i `pg_cron`

- Restore ne uspijeva pod konfiguracijom `cron.database_name=postgres`: `CREATE EXTENSION pg_cron` dopušten je samo u toj bazi. Produkcijska ekstenzija postoji u `qubit_user`, pa je vjerojatno kreirana dok je `cron.database_name` bio `qubit_user` (dosljedno s nalazom iz doc 68 R9 da scheduler u produkciji ne vidi te poslove). Za pun restore te baze test kontejner treba pokrenuti s `cron.database_name=qubit_user` **uz** `cron.launch_active_jobs=off`; to zahtijeva ponovno kreiranje kontejnera s drugom konfiguracijom nad istim PGDATA-om i nije izvedeno bez tvog odobrenja.
- **Nijedan pg_cron posao nije pokrenut:** `qubit_user` nije obnovljen pa u test clusteru ne postoji `cron.job`/`cron.job_run_details` (nema što pokrenuti); `cron.launch_active_jobs=off` provjeren pri svakom startu; log sadrži samo pokretanje/gašenje schedulera i pad launchera (exit 1) uz poruku da poslovi moraju biti zakazani iz baze `cron.database_name` (posljedica pokušaja `CREATE EXTENSION`). Provjera podataka `cron.job` (7 poslova, 3895 zapisa) **nije izvršena** — NOT VERIFIED.
- **Utjecaj na produkciju:** nema — `postgis` i `immich-db` prije i poslije: running, healthy, 0 restartova, isti `StartedAt` (diff prazan); testna mreža `none`.

## Preostalo

1. **Tri baze nisu obnovljive strogim `--exit-on-error`** (`farma_db`, `mozzart_db`: PostGIS 3.4.3→3.6.2; `qubit_user`: pg_cron konfiguracija). Podaci u dumpovima su cjeloviti; potrebne su dokumentirane prilagodbe restorea ili ispravak izvora (PostGIS `ALTER EXTENSION UPDATE`, čišćenje labavih funkcija u `farma_db`, usklađivanje `cron.database_name`) — nijedna nije izvedena.
2. Praznina B1: ACL-ovi baza (15) i postavke po bazi (3) nisu u dumpovima (vidjeti gore).
3. Testni kontejner (zaustavljen) i testni PGDATA (39 GB) zadržani; brisanje samo uz tvoje odobrenje.
4. Nema novih Git operacija; `71-…md` je neposnimljen u Gitu.


---

## B3.1 — `qubit_user` (pg_cron), 2026-11-18

Odobreno od vlasnika; bez promjena produkcije, Gita i migracije. Produkcija je samo čitana (SELECT).

**Priprema i izolacija**
- Prethodni test kontejner `pgrestore-test-b3-20261118T083027Z` bio je zaustavljen (`exited`, mreža `none`; mountovi samo testni PGDATA i B1 `ro`). Njegovi argumenti ne mogu se mijenjati, pa je nad **istim testnim PGDATA-om** pokrenut **novi** kontejner `pgrestore-test-b3-qubit-20261118T083027Z` iz iste slike `postgis-local:16-bookworm-postgis3-cron-vchord1.1.1`; stari kontejner **nije obrisan** ni pokretan istodobno.
- Novi kontejner: `--network none`, 0 portova, bez Docker socketa, mountovi samo testni PGDATA (rw) i `/b1` (**ro**), 8 CPU / 24 GiB, `cap-drop ALL` uz minimalne capove; `listen_addresses=''`.
- Postavke: `shared_preload_libraries=vchord,pg_cron`, **`cron.database_name=qubit_user`**, **`cron.launch_active_jobs=off`** (potvrđeno `show` upitom prije restorea i nakon njega).
- Prije restorea provjerena testna `qubit_user`: **nema ostataka** prethodnog neuspjelog pokušaja (samo `plpgsql`, shema `public`, 0 korisničkih relacija i funkcija, nema sheme `cron`, 7 487 kB = prazna baza). Resetiranje/brisanje stoga **nije bilo potrebno** i ništa nije obrisano.

**Restore:** `pg_restore -U restore_admin -d qubit_user --exit-on-error /b1/qubit_user.dump` → **rc 0**, 1 s, bez ijedne pogreške. Ekstenzije u testu = produkcija (`pg_cron 1.6`, `plpgsql 1.0`); 123 korisničke tablice u obje baze.

**Poslovi `pg_cron`** (tekst naredbi nije čitan ni ispisan; samo duljina):

| jobid | raspored | naziv | aktivan | korisnik | baza | usporedba s produkcijom |
|---|---|---|---|---|---|---|
| 1 | `15 2 * * *` | headscale_log_prune | da | qubit | qubit_user | identično |
| 2 | `15 3 * * 0` | headscale_log_export | da | qubit | qubit_user | identično |
| 3 | `30 2 * * *` | user_log_prune | da | qubit | qubit_user | identično |
| 4 | `30 3 * * 0` | user_log_export | da | qubit | qubit_user | identično |
| 5 | `0 2 * * *` | nginx_log_prune | da | qubit | qubit_user | identično |
| 6 | `0 3 * * 0` | nginx_log_export | da | qubit | qubit_user | identično |
| 7 | `0 * * * *` | nginx_log_partition_warmup | da | qubit | qubit_user | identično |

Povijest `cron.job_run_details` (usporedba u UTC): **3 895 zapisa, isto kao u produkciji**; po poslu identično (poslovi 1/3/5: 142 izvršavanja, zadnje 2026-04-04 ≈02:xx UTC; poslovi 2/4/6: 20 izvršavanja, 13 neuspjelih, zadnje 2026-03-29; posao 7: 3 409 izvršavanja, zadnje 2026-04-04 21:00 UTC). Raniji prikaz razlike u `max(start_time)` bio je samo razlika vremenske zone sesije (+02 prema UTC).

**Nijedan posao nije izvršen:**
- Nakon restorea (≈08:50 UTC): 0 zapisa novijih od 2026-04-04; 0 zapisa započetih u zadnjih 30 min.
- Dodatna provjera nakon **09:00 UTC** (posao 7 je satni, `0 * * * *`, i bio bi izvršen u 09:00 da je scheduler aktivan): provjera u 09:01:31 UTC — `run_details_total=3895`, `max(runid)=3895`, **0 zapisa iz 2026-11-18**, posao 7 aktivan i zakazan, `cron.launch_active_jobs=off`. Log sadrži samo „pg_cron scheduler started" (1 redak), nema zapisa o pokretanju poslova.
- Poslovi su zakazani (aktivni) u testnoj kopiji, ali scheduler ih ne pokreće zbog `launch_active_jobs=off`; kontejner nema mrežu.

**Utjecaj na produkciju:** nema. `postgis` i `immich-db` prije/poslije: running, healthy, 0 restartova, nepromijenjen `StartedAt`; produkcijska `pg_cron` konfiguracija i poslovi nisu dirani. Test kontejner je na kraju zaustavljen (`exited`, exit 0); oba test kontejnera i testni PGDATA (≈39 GB) zadržani. Slobodno 371 GB.

**Zaključak B3.1: PASS.** `qubit_user` je obnovljen strogo, 7 `pg_cron` poslova i povijest identični produkciji, nijedan posao nije pokrenut.

**Ostaje FAIL:** `farma_db` (labava funkcija `st_asgeojson` + PostGIS 3.4.3→3.6.2) i `mozzart_db` (`GRANT` na `_st_concavehull`, funkcija ne postoji u PostGIS 3.6.2). Nisu mijenjane ni tolerirane.


---

## B3.2 — analiza kompatibilnosti PostGIS za `farma_db` i `mozzart_db` (samo čitanje)

Izvedeno 2026-11-18. Samo SELECT upiti nad produkcijom, čitanje `pg_restore --list` / `--schema-only` (bez konekcije na bazu i bez podataka) i čitanje datoteka slike. **Nije** mijenjana produkcija, dumpovi, Borg arhiv, Docker servisi ni testne baze; nema brisanja ni Git operacija. (Napomena: jedan moj pomoćni `cp` PostGIS skripte u `backups/` kroz produkcijski kontejner odmah je uklonjen; datoteka je bila kopija paketne skripte, ne podataka.) Radni materijal: `…/scratchpad/b32/`; pripremljene (neizvršene) liste za restore: `/opt/stacks/data/backups/b3-restore-test-20261118T083027Z/lists/`.

### 1. Verzije i putanje nadogradnje

| Baza | PostGIS SQL (ekstenzija) | Biblioteka | topology / tiger |
|---|---|---|---|
| farma_db | **3.4.3** | 3.6.2 | 3.4.3 / 3.4.3 |
| mozzart_db | **3.4.3** | 3.6.2 | — / — |
| postgres | 3.4.3 | 3.6.2 | 3.4.3 / 3.4.3 (restore PASS: nema ACL-ova na funkcije) |
| ostale s PostGIS (npr. finestar_erp_db, minidepo) | 3.6.2 | 3.6.2 | — |

- Slika `postgis-local:16-bookworm-postgis3-cron-vchord1.1.1`: paket `postgresql-16-postgis-3 3.6.2+dfsg-1.pgdg12+1`; **jedina instalacijska skripta je `postgis--3.6.2.sql`** (nema `postgis--3.4.3.sql`, nema izravne `3.4.3--3.6.2`). Dostupne su samo upgrade skripte `postgis--3.4.3--ANY.sql` i `postgis--ANY--3.6.2.sql`; katalog (`pg_extension_update_paths`) javlja put `3.4.3--ANY--3.6.2`, tj. `ALTER EXTENSION … UPDATE TO '3.6.2'` je tehnički moguć.
- Produkcija dakle radi s **neusklađenim stanjem** (SQL 3.4.3, lib 3.6.2). `pg_dump` ne bilježi verziju ekstenzije, pa svaki restore u ovu sliku daje PostGIS **3.6.2** SQL.

### 2. 12 „dodatnih" `st_*` funkcija u `farma_db` — porijeklo

- Nisu članovi ekstenzije (`pg_depend` deptype `e` ne postoji). Sve su `LANGUAGE c` na `$libdir/postgis-3`. Uz njih postoji i **labavi shell tip `public._geometry`** (`typtype p`, nedefiniran), zbog kojeg je pravi array tip geometrije u produkciji preimenovan u `__geometry` (u 3.6.2 bazama zove se `_geometry`).
- Podjela: **9 funkcija** s argumentom `_geometry` (`st_astwkb`, `st_clusterintersecting`, `st_clusterwithin`, `st_collect`, `st_coverageunion`, `st_makeline`, `st_makepolygon`, `st_polygonize`, `st_union`) — razlikuju se po tipu od članova (`geometry[]`) pa u produkciji koegzistiraju; **3 funkcije** (`st_asgeojson(record,text,int,boolean,text)`, `st_hasm(geometry)`, `st_hasz(geometry)`) **imaju potpuno isti potpis kao funkcije koje donosi PostGIS 3.6.2** (u 3.4.3 ne postoje kao članovi).
- Dvije dodatne labave funkcije su aplikacijske (`calculate_route_length()` i `fieldwork_make_workitem_geom(...)`, plpgsql) — nisu problem.
- Porijeklo: **nije dokazivo iz kataloga/dumpova.** Tri funkcije su novine iz 3.5/3.6, pa su nastale tek nakon prelaska slike na 3.6.2 (slika od 2026-04-04), a ne u veljačkom PG14→PG16 dumpu (`public._geometry` nije u `pg14_dump.sql.gz`/`pg16_dump.sql.gz`). Najvjerojatnije ručna/djelomična primjena PostGIS skripti ili ad-hoc restore izvan `CREATE EXTENSION`; to je hipoteza, ne nalaz.

### 3. Konflikt `st_asgeojson` u `farma_db`

`CREATE EXTENSION postgis` (3.6.2) već stvara `st_asgeojson(record, text, integer, boolean, text)`; dump zatim pokušava istu funkciju stvoriti kao samostalnu → `already exists`. **Isto vrijedi za `st_hasm(geometry)` i `st_hasz(geometry)`** (to je ukupno 3 konfliktne funkcije; `--exit-on-error` je prijavio samo prvu). Ostalih 9 funkcija (`_geometry`) ne kolidira jer `CREATE TYPE public._geometry;` iz dumpa preimenuje array tip u `__geometry` (kao u produkciji; potvrđeno time što je prva pogreška nastupila tek na funkciji 392. u TOC-u, nakon tipa na 29.).

### 4. `_st_concavehull(geometry)` i GRANT u `mozzart_db` (i `farma_db`)

- `_st_concavehull(geometry)` bio je član 3.4.3; u 3.6.2 ga nema (upgrade skripta ga u produkciji preimenuje/uklanja „if needed"). Dump sadrži `GRANT ALL ON FUNCTION … TO postgis`, što pada.
- Sustavna usporedba svih ACL stavki za funkcije (tipovi argumenata, ne imena): **`mozzart_db` 777 ACL-ova, 761 OK, 15 problematičnih; `farma_db` 802, 761 OK, 15 problematičnih** — isti skup: `_st_concavehull(geometry)`, `addauth`, `checkauth` (2), `checkauthtrigger`, `disablelongtransactions`, `enablelongtransactions`, `gettransactionid`, `lockrow` (4), `longtransactionsenabled`, `unlockrows`, `st_asgeojson(record,text,integer,boolean)` (stari 4-arg potpis). To su funkcije uklonjene/zamijenjene u 3.6.2 (long-transaction paket, `_st_concavehull`, 4-arg `st_asgeojson`, koji je zamijenjen 5-arg s `DEFAULT` pa pozivi s 4 argumenta i dalje rade).
- Lažni pozitivi uklonjeni: `st_union(geometry, double precision)` postoji u 3.6.2 (samo se razlikuje ime argumenta), a `fuzzystrmatch` funkcije (11 u `farma_db`) postoje u 3.6.2 okruženju.
- Ostale ACL stavke `topology`/`tiger` u `farma_db` provjerene su samo **po imenu** funkcije prema skriptama 3.6.2 (142 imena; nijedna nedostaje); **provjera po potpisu nije moguća bez izvođenja** — preostali rizik.
- U shema-only SQL-u obje baze **nema nikakvog neprihvatljivog korištenja uklonjenih funkcija** (view-ovi, defaulti, indeksi, okidači): 0 referenci izvan GRANT-ova. Aplikacije izvan baze koje bi pozivale `lockrow`/`addauth`/… nisu provjerene.

### 5. Usporedba opcija

| Opcija | Opis | Rizik / napomena | Ocjena |
|---|---|---|---|
| **A. Okolina s PostGIS 3.4.3 za restore** | slika s paketom 3.4.3 (instalacijska skripta `postgis--3.4.3.sql`) | zahtijeva novu sliku (Docker build, paket 3.4.3 iz pgdg arhive — dostupnost nije provjerena); to **nije produkcijsko stanje** (produkcija = SQL 3.4.3 + lib 3.6.2); odgađa problem — ciljna okolina mora završiti na 3.6.2 pa uklanjanje zastarjelih funkcija ionako dolazi | nije preporučeno |
| **B. Korekcija samo za izolirani test (TOC lista `pg_restore -L`)** | dump i Borg arhiv ostaju nepromijenjeni; zasebna lista preskače 3 konfliktne labave funkcije (samo `farma_db`) i 15 nevažećih ACL stavki (obje baze) | nema izmjene produkcije ni dumpa; odluka za svaku preskočenu stavku dokumentirana; funkcionalnost sačuvana jer 3.6.2 pruža iste potpise (`st_asgeojson`/`st_hasm`/`st_hasz`) i 4-arg pozive pokriva 5-arg; uklonjene su samo zastarjele funkcije (nema referenci u bazi); prava (ACL) na 3 funkcije ostaju i vrijede za člana ekstenzije | **preporučeno** |
| **C. `ALTER EXTENSION UPDATE` na produkciji** (teorijski) | nadogradnja SQL 3.4.3 → 3.6.2 u `farma_db`/`mozzart_db`/`postgres` | mijenja produkciju; u `farma_db` upgrade skripta radi `CREATE OR REPLACE FUNCTION` nad labavim kopijama istog potpisa (`st_hasz`, …) — ishod (greška ili „usvajanje" u ekstenziju) nije provjeren; potrebna zasebna proba na kopiji, prozor održavanja i rollback plan | ne sada; tek nakon probe, kao zasebna odluka |

### 6. Preporučeni postupak (traži odobrenje; ništa od ovoga nije izvršeno)

1. Pokrenuti testni kontejner na istom testnom PGDATA-u (konfiguracija kao u B3.1: `--network none`, `cron.launch_active_jobs=off`, bez produkcijskih mountova).
2. **Ne brisati postojeće djelomične testne baze.** Kreirati **nove prazne** testne baze `farma_db_b32` i `mozzart_db_b32` (isti vlasnik, kodiranje i locale kao produkcija).
3. Za svaku: `pg_restore --exit-on-error -L <lista> -d <nova_baza> /b1/<baza>.dump` uz pripremljene liste (`farma_db.strict-exclusions.list`: 18 preskočenih stavki; `mozzart_db.strict-exclusions.list`: 15). Dump i B1 ostaju nepromijenjeni (`/b1` je `ro`).
4. Strogi način ostaje. Ako se pojavi **nova** pogreška, evidentirati je, dodati u dokumentirani popis izuzetaka i ponoviti u **novoj** testnoj bazi (`_b32b`, …) — svaka iteracija ostavlja trag, bez brisanja.
5. Verifikacija (kao B3): ekstenzije (PostGIS = 3.6.2, očekivano za 3.4.3 baze), broj tablica/indeksa/sekvenci/viewova, retci 3 najveće tablice, očekivana razlika funkcija: −15 uklonjenih članova ekstenzije u obje baze; `farma_db` još −3 labave kopije; `__geometry`/`_geometry` shell tip prisutan kao u produkciji. Provjera da nijedna aplikacijska funkcija/view ne koristi uklonjene funkcije (već 0 referenci u shema-only SQL-u).
6. Ishod: PASS samo ako `pg_restore` završi s rc 0 uz navedene preskočene stavke; **nikad** bez popisa preskočenih stavki. Taj popis postaje dio buduće migracijske procedure (isti `-L` pristup, odnosno nadogradnja na 3.6.2 pri restoreu).
7. Neovisno o ishodu, odlučiti zasebno o trajnom rješenju u izvoru (opcija C) i o očuvanju metapodataka baza (ACL-ovi baza i postavke po bazi, B3 nalaz 1).

**Preostali rizici postupka:** (a) `--exit-on-error` prijavljuje samo prvu pogrešku, pa mogu postojati dodatne nepredviđene stavke (osobito `topology`/`tiger` potpisi u `farma_db`) — pokriva ih iterativni korak 4; (b) vanjske aplikacije koje koriste uklonjene funkcije nisu provjerene; (c) restore s popisom nije identičan izvoru (3.6.2 umjesto 3.4.3) — to je stanje kakvo će ionako imati ciljni servis.


---

## B3.3 — `farma_db` i `mozzart_db`: strogi restore s izostavljenim stavkama (opcija B)

Izvedeno 2026-11-18, 09:10:40–09:13 UTC. Skripte: `…/scratchpad/` (bez tajni); rezultati: `/opt/stacks/data/backups/b3-restore-test-20261118T083027Z/v4/` i `…/lists/`.

**Izolacija i ograničenja (provjereno):** postojeći testni kontejner `pgrestore-test-b3-qubit-20261118T083027Z` (isti PGDATA, ista slika `postgis-local:16-bookworm-postgis3-cron-vchord1.1.1`) samo ponovno pokrenut: `--network none`, 0 portova, bez Docker socketa, mountovi samo testni PGDATA (rw) i `/b1` (**ro**); `cron.launch_active_jobs=off`, `cron.database_name=qubit_user`. Stare djelomične testne baze `farma_db` i `mozzart_db` **nisu dirane**; stvorene su **nove** `farma_db_b32` i `mozzart_db_b32` (isti vlasnik/kodiranje/locale kao produkcija). Produkcija je samo čitana (SELECT), dumpovi i Borg arhiv nepromijenjeni, bez brisanja, bez Gita. Slobodno 372 GB.

**Provjera popisa izostavljenih stavki (prije restorea):** programski potvrđeno da je svaka izostavljena stavka isključivo `FUNCTION` (kreiranje labave funkcije) ili `ACL … FUNCTION` (GRANT na funkciju); **nijedna nije tablica, podatak, sekvenca, indeks, ograničenje, view, okidač ni ekstenzija**. Svi `TABLE DATA` unosi ostali su aktivni (farma 145/145, mozzart 126/126). Ukupno unosa: farma 2580 → 2562 aktivnih (−18), mozzart 2010 → 1995 (−15).

### Izlazni kodovi

| Baza | Naredba | Izlazni kod | Trajanje |
|---|---|---|---|
| farma_db_b32 | `pg_restore --exit-on-error -L farma_db.strict-exclusions.list /b1/farma_db.dump` | **0** | 1 s |
| mozzart_db_b32 | `pg_restore --exit-on-error -L mozzart_db.strict-exclusions.list /b1/mozzart_db.dump` | **0** | 3 s |

Bez ijedne pogreške; nijedan dodatni pokušaj nije bio potreban.

### Izostavljene stavke (točan popis)

**Obje baze — 15 ACL stavki (GRANT na funkcije koje PostGIS 3.6.2 više nema):** `_st_concavehull(geometry)`, `addauth(text)`, `checkauth(text,text)`, `checkauth(text,text,text)`, `checkauthtrigger()`, `disablelongtransactions()`, `enablelongtransactions()`, `gettransactionid()`, `lockrow(text,text,text)`, `lockrow(text,text,text,text)`, `lockrow(text,text,text,timestamp)`, `lockrow(text,text,text,text,timestamp)`, `longtransactionsenabled()`, `unlockrows(text)`, `st_asgeojson(record,text,integer,boolean)` (stari 4-arg potpis).

**Samo `farma_db` — dodatne 3 stavke (kreiranje labavih funkcija koje 3.6.2 već donosi kao članove ekstenzije s istim potpisom):** `st_asgeojson(record,text,integer,boolean,text)`, `st_hasm(geometry)`, `st_hasz(geometry)`. U testnoj bazi postoje kao članovi ekstenzije (provjereno: 4 člana `st_asgeojson`, 0 labavih); ACL zapisi za njih ostali su aktivni i primijenjeni.

Ukupno: **`farma_db` 18, `mozzart_db` 15.**

### Rezultati provjera (produkcija ↔ `*_b32`)

| Provjera | `farma_db` | `mozzart_db` |
|---|---|---|
| Ekstenzije | PostGIS/topology/tiger **3.4.3 → 3.6.2** (očekivano), fuzzystrmatch 1.2 isti | PostGIS **3.4.3 → 3.6.2**; isto |
| Tablice / sekvence / viewovi / okidači / sheme | 175 / 213 / 5 / 2 / 4 — **identično** | 126 / 122 / 2 / 0 / 1 — **identično** |
| Indeksi | 570 → 569: razlika samo `tiger.uidx_tiger_zcta5_gid` (tiger tablica iz ekstenzije 3.6.2); `public` indeksi **svi isti** (jedan se samo drukčije ispisuje: `ANY ((ARRAY[…])::text[])` ↔ `ANY (ARRAY[(…)::text,…])`, ista semantika) | 494 — **identično** |
| Ograničenja | 510 → 485: razlika isključivo u shemi `tiger` (75 → 50, sadržaj ekstenzije 3.6.2); `public` isti | 507 — **identično** |
| Retci (sve poslovne tablice) | **138/138 tablica identično**, 14 424 retka | **124/125 identično**; `auditlog_logentry`: produkcija 528 325, test 528 260 (−65; živi audit log nakon dumpa); ukupno 654 111 ↔ 654 046; nijedna tablica nema više redaka u testu |
| Prostorni podaci | 12/12 geometrijskih stupaca identično (broj redaka, broj točaka, MD5 nad EWKB) | nema geometrijskih stupaca |
| Dozvole (tablice/sekvence/viewovi) | 337 poslovnih relacija: sve iste; 9 se razlikuje samo oblikom (produkcija ima eksplicitan „vlasnik ima sve", test NULL = isto značenje); 56 relacija iz ekstenzije ima drukčijeg vlasnika (**test artefakt**: `CREATE EXTENSION` izvodi `restore_admin`, a ne `postgres`) | 247 poslovnih: sve iste (231 samo oblik NULL/eksplicitno); 3 iz ekstenzije (`geometry_columns`, `geography_columns`, `spatial_ref_sys`) drukčiji vlasnik (isti artefakt) |
| Dozvole na funkcije | 787 zajedničkih funkcija: identične (uz normalizaciju uloge koja je kreirala ekstenziju) | 762 zajedničke: identične |
| Funkcije | prod 961, test 963: −15 uklonjenih (ekstenzija), −3 labave kopije (sada članovi), +14 novih u 3.6.2, topology funkcije s `bigint` umjesto `integer` potpisa | prod 777, test 776: −15 uklonjenih, +14 novih |
| Labavi tip `public._geometry` + array `__geometry` | prisutan kao u produkciji | `_geometry` je pravi array tip (kao u produkciji) |
| Shema/default ACL-ovi | identični | identični |
| View `geometry_columns` | definicija se razlikuje (ekstenzija 3.6.2, očekivano) | isto |

**Funkcionalne provjere u testu:** poziv `st_asgeojson(r.*, 'geom', 6, false)` (4 argumenta) radi preko novog 5-arg potpisa s `DEFAULT`; `st_hasz`/`st_hasm` rade; `st_concavehull` radi (zamjena za interni `_st_concavehull`); nijedna od 10 uklonjenih imena funkcija ne postoji u testu; `postgis_lib_version()=3.6.2`, `postgis_scripts_installed()=3.6.2`. Biblioteka je u produkciji već 3.6.2, pa su prostorni izračuni isti; mijenja se samo SQL sloj ekstenzije.

### Jesu li izostavljene funkcije potrebne aplikacijama?

- U oba sheme-only dumpa **0 referenci** uklonjenih funkcija izvan GRANT-ova (viewovi, defaulti, indeksi, okidači, plpgsql funkcije).
- Pretraga izvornog koda aplikacija na hostu (`/opt/stacks/dalekopro`, `/opt/stacks/mozart`; Python/SQL/JS/TS/…): **0 pogodaka** za `lockrow`, `addauth`, `checkauth*`, `enable/disablelongtransactions`, `longtransactionsenabled`, `gettransactionid`, `unlockrows`, `_st_concavehull`, `st_asgeojson`, `st_hasz`, `st_hasm`.
- Statistika poziva u bazi nije dostupna (`track_functions=none`, `pg_stat_statements` nije instaliran u ovim bazama).
- **Zaključak: funkcionalna kompatibilnost NIJE u potpunosti potvrđena.** Nema dokaza upotrebe u bazi ni u izvornom kodu na hostu, ali vanjski klijenti/ručni SQL/alati ne mogu se isključiti. Rizik je nizak (uklonjene su funkcije zastarjelog long-transaction paketa i interna `_st_concavehull`; stari 4-arg `st_asgeojson` pokriven je 5-arg s `DEFAULT`).

### Promjene ponašanja PostGIS-a (restore = efektivna nadogradnja SQL 3.4.3 → 3.6.2)

1. Uklonjene funkcije (15, gore); 4-arg `st_asgeojson` zamijenjen 5-arg (`id_column DEFAULT ''`).
2. Nove funkcije u 3.6.2: `st_hasz`, `st_hasm`, `st_numcurves`, `st_curven`, `st_removesmallparts`, `st_coverageclean`, `st_removeirrelevantpointsforview`, `geometry_neq`, `postgis_proj_compiled_version`, brin `*_inclusion_merge` i dr.
3. `topology` funkcije prelaze s `integer` na `bigint` potpise; `tiger` shema ima drukčija ograničenja/indekse (sadržaj ekstenzije, ne poslovni podaci).
4. Vlasnici objekata iz ekstenzije u testu su `restore_admin` (u stvarnom restoreu kao `postgres` isto kao u produkciji).
5. Podaci, poslovne tablice, indeksi (osim jedne `tiger` tablice) i dozvole na poslovnim objektima nisu promijenjeni.

### Ishod

| Baza | Ishod |
|---|---|
| farma_db (kao `farma_db_b32`) | **PASS_WITH_EXCEPTIONS** (strogi restore rc 0; 18 izostavljenih stavki) |
| mozzart_db (kao `mozzart_db_b32`) | **PASS_WITH_EXCEPTIONS** (strogi restore rc 0; 15 izostavljenih stavki) |

Testni kontejner zaustavljen (`exited`, exit 0, 0 restartova, bez OOM); **zadržani** su svi testni kontejneri, PGDATA (≈39 GB) te baze `farma_db`, `mozzart_db` (djelomične, nedirane), `farma_db_b32`, `mozzart_db_b32`. Produkcija (`postgis`, `immich-db`): running, healthy, 0 restartova, nepromijenjen `StartedAt`. `pg_cron` u `qubit_user` (test): 3 895 zapisa, 0 novijih od 2026-04-04 (nijedan posao nije izvršen), `launch_active_jobs=off`.

## Konačno stanje svih 31 baza

**Potpuni PASS (strogi restore bez izostavljenih stavki): 29** — chatwoot, crowdsec, finestar_erp_db, fiskal, fiskal_f1_pts_smoke, headscale, immich, mailblocklist, minidepo, nextcloud, omnimsgio, parkschloss, postgres (PostGIS 3.4.3 → 3.6.2), powerdns, predix, qubit_user (uz `cron.database_name=qubit_user`, `launch_active_jobs=off`), racunai_intermediary, roamkit, roamkit_production, snappymail, stay_platform_db, stay_platform_test_db, superclean_db, tablio_platform_db, test_finestar_erp_db, test_predix, test_qubit_user, test_stay_platform_db, test_stay_platform_test_db.

**PASS_WITH_EXCEPTIONS: 2** — farma_db (18 izostavljenih stavki), mozzart_db (15).

**FAIL: 0. NOT TESTED: 0.**

## Preostalo

1. Izuzeci vrijede samo za restore u PostGIS 3.6.2; isti `-L` popis (ili nadogradnja ekstenzije u izvoru nakon probe) treba ući u migracijsku proceduru. Izvor (produkcija) ostaje u stanju SQL 3.4.3 / lib 3.6.2.
2. Funkcionalna kompatibilnost zastarjelih funkcija za vanjske klijente nije potvrđena (vidjeti gore).
3. Praznina B1: ACL-ovi baza (15) i postavke po bazi (3) nisu u dumpovima — nije dio ovog testa.
4. Nema Git operacija u B3.3 (dokument izmijenjen lokalno).

**B3_RESTORE_TEST_29_PASS_2_PASS_WITH_EXCEPTIONS**
