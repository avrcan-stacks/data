# 72 — B4: audit postavki i prava baza (`postgis`, 31 baza)

Datum: 2026-11-18. Način: **samo čitanje.** Produkcija: samo SELECT upiti i `pg_dump --schema-only --create` (izlaz filtriran na linije razine baze, bez podataka). Testno okruženje: postojeći zaustavljeni test kontejner `pgrestore-test-b3-qubit-20261118T083027Z` ponovno pokrenut samo za SELECT upite (bez mreže, `cron.launch_active_jobs=off`) i zatim zaustavljen. Nisu mijenjani produkcija, testne baze, dumpovi (B1) ni Borg arhiv; nema Docker restartova produkcije, migracije ni Git operacija. Lozinke i hashevi nisu ispisivani (uspoređeni su neispisanim MD5 sažetkom unutar upita).

Status: `AUDIT_COMPLETE_GAPS_FOUND` — **B1 ne pokriva svojstva, prava i postavke na razini baze**; potrebna je zasebna rekonstrukcija (predloženi postupak u §5). Radni materijal: `/opt/stacks/data/backups/b3-restore-test-20261118T083027Z/b4/` (`0700`; sadrži `prod_*.txt`, `test_*.txt`, `dbmeta/<baza>.sql`).

## 1. Sažetak nalaza

| Element | Produkcija | Pokriva li ga B1? | Restore okruženje (B3) | Ocjena |
|---|---|---|---|---|
| Vlasništvo baza | 31 baza, 19 različitih vlasnika | **NE** (`databases.txt` = samo imena; dumpovi bez `--create`) | isto kao produkcija, ali samo jer je B3 skripta čitala podatke iz **žive produkcije** | **nedostaje u B1** |
| Kodiranje / locale / provider / template / `allowconn` / `connlimit` / tablespace | UTF8, `en_US.utf8` (headscale `en_US.UTF-8`), provider `libc`, `connlimit -1`, `pg_default` | **NE** | isto (rekonstruirano iz produkcije) | **nedostaje u B1** |
| ACL baze (`datacl`) | 15 baza s ne-NULL ACL-om: **6 stvarno ne-zadanih**, 9 eksplicitno = zadano | **NE** | **nema** ni jednog (15/15 razlika) | **nedostaje; sigurnosno relevantno** |
| `ALTER DATABASE … SET` | 3: `farma_db`, `postgres` (+ `template_postgis`, izvan opsega) — sve `search_path` | **NE** | `farma_db(_b32)` i `postgres` dobiveni **su automatski** skriptom ekstenzija topology/tiger; `postgres` ima drukčiji redoslijed | djelomično samo-obnovljivo |
| `ALTER ROLE … SET` / `… IN DATABASE … SET` | **0** | n/a (globals ih može sadržavati; nema ih) | 0 | nema što prenositi |
| Role (21): atributi, `connlimit`, `valid until`, lozinke | 21 uloga | **DA** (`globals.sql`) | atributi **identični**; password hash identičan 21/21 | pokriveno |
| Članstva u ulogama | 0 | DA (n/a) | 0 | nema |
| Tablespaceovi | samo `pg_default`, `pg_global` | n/a | isto | nema posebnih |
| Komentari baza | 1 (`postgres`: „default administrative connection database") | NE | nema | sitnica |
| Security labels, subscriptions, large objects, event triggers, publikacije, foreign serveri, user mappings | **0 u svim bazama** | n/a | 0 | nema |
| Default privileges (`ALTER DEFAULT PRIVILEGES`) u 6 baza, ACL-ovi shema, ACL-ovi objekata | prisutni | **DA** (u dumpovima) | isti (verificirano B3/B3.3; `racunai_intermediary.gateway`: eksplicitan „vlasnik ima sve" ↔ NULL, isto značenje) | pokriveno |
| Collation verzija baza (`datcollversion`) | 8 baza na 2.31, ostale 2.36 | NE (informativno) | restore daje 2.36 (7 baza se razlikuje) | informativno |
| Instance razina: `pg_hba.conf`, `postgresql.conf`, command-line postavke | vidjeti §4 | **NE** (nije u dumpu ni u globals) | drukčije/standardno | **nedostaje u B1** |

## 2. Inventar po bazi (produkcija ↔ restore okruženje)

| # | Baza | Vlasnik | Kodiranje / locale | ACL baze | `ALTER DATABASE SET` | Collation verzija (prod → test) | Razlika prod ↔ restore okruženje |
|---|---|---|---|---|---|---|---|
| 1 | chatwoot | chatwoot | UTF8 / en_US.utf8 | **NE-zadano** | — | 2.36 → 2.36 | ACL baze nedostaje |
| 2 | crowdsec | crowdsec | UTF8 / en_US.utf8 | **NE-zadano** | — | 2.31 → 2.36 | ACL baze nedostaje |
| 3 | farma_db | farma_app | UTF8 / en_US.utf8 | eksplicitno = zadano | search_path (tiger/topology) | 2.36 → 2.36 | search_path stvoren skriptom ekstenzije |
| 4 | finestar_erp_db | postgis | UTF8 / en_US.utf8 | zadano (NULL) | — | 2.36 → 2.36 | nema |
| 5 | fiskal | fiskal | UTF8 / en_US.utf8 | eksplicitno = zadano | — | 2.36 → 2.36 | nema |
| 6 | fiskal_f1_pts_smoke | fiskal | UTF8 / en_US.utf8 | zadano (NULL) | — | 2.36 → 2.36 | nema |
| 7 | headscale | headscale | UTF8 / en_US.UTF-8 | zadano (NULL) | — | 2.31 → 2.36 | nema |
| 8 | immich | immich | UTF8 / en_US.utf8 | **NE-zadano** | — | 2.36 → 2.36 | ACL baze nedostaje |
| 9 | mailblocklist | mailblocklist | UTF8 / en_US.utf8 | zadano (NULL) | — | 2.36 → 2.36 | nema |
| 10 | minidepo | postgres | UTF8 / en_US.utf8 | zadano (NULL) | — | 2.36 → 2.36 | nema |
| 11 | mozzart_db | postgis | UTF8 / en_US.utf8 | eksplicitno = zadano | — | 2.31 → 2.36 | nema |
| 12 | nextcloud | nextcloud | UTF8 / en_US.utf8 | **NE-zadano** | — | 2.36 → 2.36 | ACL baze nedostaje |
| 13 | omnimsgio | omnimsgio | UTF8 / en_US.utf8 | eksplicitno = zadano | — | 2.36 → 2.36 | nema |
| 14 | parkschloss | parkschloss | UTF8 / en_US.utf8 | zadano (NULL) | — | 2.36 → 2.36 | nema |
| 15 | postgres | postgres | UTF8 / en_US.utf8 | **NE-zadano** | search_path (tiger/topology) | 2.36 → 2.36 | ACL baze nedostaje; search_path stvoren skriptom ekstenzije (redoslijed drukčiji) |
| 16 | powerdns | qubit | UTF8 / en_US.utf8 | **NE-zadano** | — | 2.31 → 2.36 | ACL baze nedostaje |
| 17 | predix | predix | UTF8 / en_US.utf8 | eksplicitno = zadano | — | 2.36 → 2.36 | nema |
| 18 | qubit_user | qubit | UTF8 / en_US.utf8 | zadano (NULL) | — | 2.31 → 2.36 | nema |
| 19 | racunai_intermediary | postgis | UTF8 / en_US.utf8 | zadano (NULL) | — | 2.36 → 2.36 | nema |
| 20 | roamkit | roamkit | UTF8 / en_US.utf8 | eksplicitno = zadano | — | 2.36 → 2.36 | nema |
| 21 | roamkit_production | roamkit | UTF8 / en_US.utf8 | zadano (NULL) | — | 2.36 → 2.36 | nema |
| 22 | snappymail | snappymail | UTF8 / en_US.utf8 | zadano (NULL) | — | 2.31 → 2.36 | nema |
| 23 | stay_platform_db | stay | UTF8 / en_US.utf8 | eksplicitno = zadano | — | 2.36 → 2.36 | nema |
| 24 | stay_platform_test_db | stay | UTF8 / en_US.utf8 | zadano (NULL) | — | 2.36 → 2.36 | nema |
| 25 | superclean_db | superclean | UTF8 / en_US.utf8 | eksplicitno = zadano | — | 2.36 → 2.36 | nema |
| 26 | tablio_platform_db | tablio | UTF8 / en_US.utf8 | eksplicitno = zadano | — | 2.36 → 2.36 | nema |
| 27 | test_finestar_erp_db | postgis | UTF8 / en_US.utf8 | zadano (NULL) | — | 2.36 → 2.36 | nema |
| 28 | test_predix | predix | UTF8 / en_US.utf8 | zadano (NULL) | — | 2.36 → 2.36 | nema |
| 29 | test_qubit_user | qubit | UTF8 / en_US.utf8 | zadano (NULL) | — | 2.31 → 2.36 | nema |
| 30 | test_stay_platform_db | stay | UTF8 / en_US.utf8 | zadano (NULL) | — | 2.36 → 2.36 | nema |
| 31 | test_stay_platform_test_db | stay | UTF8 / en_US.utf8 | zadano (NULL) | — | 2.36 → 2.36 | nema |

Napomene uz tablicu: „zadano (NULL)" = bez posebnog ACL-a; „eksplicitno = zadano" = `{=Tc/vlasnik, vlasnik=CTc/vlasnik}` (isto značenje kao NULL, `pg_dump` ga ne emitira); „**NE-zadano**" znači da `pg_dump --create` emitira GRANT/REVOKE (vidjeti §3). Za `farma_db` i `mozzart_db` usporedba je s `*_b32` bazama iz B3.3. Vlasnik, kodiranje, locale, provider, template, `allowconn`, `connlimit` i tablespace **identični su** u svih 31 baza (ali samo zato što su testne baze kreirane iz podataka žive produkcije).

## 3. Što točno treba rekonstruirati (nedostaje u B1)

**3.1 Vlasništvo i svojstva baza (31 baza):** `CREATE DATABASE … TEMPLATE template0 ENCODING 'UTF8' LOCALE_PROVIDER libc LOCALE 'en_US.utf8'` + `ALTER DATABASE … OWNER TO …` (headscale koristi `en_US.UTF-8`). Vlasnici: chatwoot, crowdsec, farma_app, postgis (finestar_erp_db, mozzart_db, racunai_intermediary, test_finestar_erp_db), fiskal (2), headscale, immich, mailblocklist, postgres (minidepo, postgres), nextcloud, omnimsgio, parkschloss, qubit (powerdns, qubit_user, test_qubit_user), predix (2), roamkit (2), snappymail, stay (4), superclean, tablio.

**3.2 ACL baze koja nije zadana (6 baza)** — `pg_dump --create` emitira točno ove naredbe (generirane iz produkcije, nisu izvršene):

| Baza | Naredbe | Učinak ako se izgubi |
|---|---|---|
| chatwoot | `REVOKE CONNECT,TEMPORARY ON DATABASE chatwoot FROM PUBLIC;` | svaka uloga s lozinkom bi se mogla spojiti (za `chatwoot` HBA već odbija druge korisnike, vidjeti §4) |
| nextcloud | `REVOKE CONNECT,TEMPORARY ON DATABASE nextcloud FROM PUBLIC;` | PUBLIC dobiva CONNECT/TEMP — **proširenje prava** |
| crowdsec | `REVOKE CONNECT,TEMPORARY … FROM PUBLIC; GRANT TEMPORARY … TO PUBLIC;` | PUBLIC bi dobio CONNECT — **proširenje prava** |
| immich | `REVOKE CONNECT,TEMPORARY … FROM PUBLIC; REVOKE ALL … FROM immich; GRANT CREATE,TEMPORARY … TO immich; GRANT TEMPORARY … TO PUBLIC;` | u produkciji nitko osim superusera ne može CONNECT (stara kopija nakon cutovera, vjerojatno namjerno); bez rekonstrukcije postala bi dostupna |
| powerdns | `GRANT ALL ON DATABASE powerdns TO powerdns;` | uloga `powerdns` ne bi imala CREATE (npr. stvaranje shema) na bazi; CONNECT bi i dalje imala preko PUBLIC |
| postgres | `GRANT CONNECT ON DATABASE postgres TO stay_uzorita_ro;` + `COMMENT ON DATABASE postgres IS 'default administrative connection database';` | GRANT je trenutno redundantan (PUBLIC ima CONNECT) ali postaje presudan ako se PUBLIC prava povuku; komentar je kozmetički. **Ažurirano 2026-11-18 (dok. 86):** rola `stay_uzorita_ro` služi samo preostaloj Stay vezi `UZORITA_DB_*` prema legacy Uzoriti koja se gasi; GRANT/ACL se i dalje **ne dira** (rola još postoji, legacy objekti nisu očišćeni). Uklanjanje role i grantova je faza 5 (dok. 86), tek uz odobrenje; baza `postgres` ostaje (administrativna). Tenant `uzorita` u Stay.hr ne koristi ovu rolu u runtimeu |

Devet baza (`farma_db`, `fiskal`, `mozzart_db`, `omnimsgio`, `predix`, `roamkit`, `stay_platform_db`, `superclean_db`, `tablio_platform_db`) ima eksplicitan ACL koji je isto što i zadano — **ne treba ništa**.

**3.3 `ALTER DATABASE … SET`:**
- `farma_db`: `search_path TO '$user','public','tiger','topology'` — u restore okruženju nastaje samostalno (skripte ekstenzija `postgis_topology`/`postgis_tiger_geocoder` pozivaju `AddToSearchPath`); redoslijed jednak produkciji.
- `postgres`: produkcija `'$user','public','topology','tiger'`, restore `'$user','public','tiger','topology'` (**razlika u redoslijedu**, ovisi o redoslijedu instalacije ekstenzija); utjecaj samo ako ista imena postoje u obje sheme (nije provjereno) — preporuka: eksplicitno postaviti prema produkciji.
- `template_postgis`: isti `search_path`; **ova template baza nije dio B1** (B1 = 31 običnih baza), pa se ne može obnoviti; potvrditi treba li je itko koristi (`CREATE DATABASE … TEMPLATE template_postgis`).
- `ALTER ROLE … SET` i `… IN DATABASE … SET`: nijedan u produkciji.

**3.4 Što B1 već pokriva:** role (atributi, lozinke) kroz `globals.sql` (21/21 isti), ACL-ovi shema/objekata/default privileges kroz dumpove (potvrđeno B3/B3.3), ekstenzije kroz `CREATE EXTENSION`.

## 4. Razina instance (izvan dumpova)

| Stavka | Stanje u produkciji | Pokrivenost |
|---|---|---|
| Command-line (Compose): `shared_preload_libraries=vchord,pg_cron`, `cron.database_name=postgres` | aktivno | u Compose datoteci (Git), ne u B1 |
| `postgresql.conf`: `listen_addresses='*'`, `max_connections=100`, `shared_buffers=16384` (8 kB stranice ≈ 128 MB), `max_wal_size=1024`, `min_wal_size=80` | aktivno | **nije u B1** (datoteka u PGDATA) |
| `pg_hba.conf` (9 pravila): `local`/loopback **`trust`** (uključujući replication), `host chatwoot chatwoot all scram-sha-256`, `host all chatwoot all reject`, `host all all all scram-sha-256` | aktivno | **nije u B1**; novi servis mora imati ekvivalentan HBA (posebno redoslijed `chatwoot` pravila i odluku o `trust` na loopbacku) |

## 5. Preporuka: kako sigurno prenijeti

1. **Pohraniti metapodatke kao dopunu B1 prije migracije** (zasebna datoteka, ne mijenjati B1 ni postojeći Borg arhiv): `prod_db.txt` (svojstva), `dbmeta/*.sql` (CREATE/OWNER/GRANT/REVOKE/COMMENT/ALTER DATABASE SET po bazi; 75 naredbi, 0600), kopije `pg_hba.conf` i `postgresql.conf`/`postgresql.auto.conf`, te popis `pg_settings` koji nisu zadani. Arhivirati ih u Borg kao **novi** arhiv (npr. `postgres-b1-meta-<TS>`) uz tvoje odobrenje; ništa se ne briše. Taj izvoz je read-only i ne dira produkciju.
2. **Redoslijed na ciljnom clusteru** (kao superuser, na praznom clusteru): (a) `globals.sql` → role; (b) iz `dbmeta/*.sql` `CREATE DATABASE` + `ALTER DATABASE … OWNER`; (c) `pg_restore --exit-on-error` svake baze (s `-L` listama za `farma_db`/`mozzart_db`, doc 71); (d) **zadnje** primijeniti `REVOKE/GRANT … ON DATABASE`, `COMMENT ON DATABASE` i `ALTER DATABASE … SET` iz dopune (da ne smetaju restoreu); (e) uskladiti `postgres` `search_path` s produkcijom.
3. **Ne** izvoditi cijele `pg_dump --create` dumpove kao restore (sadrže i `CREATE DATABASE` te se mogu sukobiti s ručno stvorenim bazama); koristiti samo filtrirane naredbe razine baze.
4. **Verifikacija** nakon primjene: ponoviti upite iz ovog audita nad novim clusterom i usporediti `datacl`, vlasnike, `pg_db_role_setting` i `pg_auth_members`; očekivani izuzeci: collation verzija (restore daje 2.36), eksplicitno-zadani ACL-ovi koji postaju NULL, vlasnik objekata iz ekstenzija ako restore nije kao `postgres`.
5. **Sigurnosna provjera prije otvaranja prometa:** `has_database_privilege('<korisnik>','<baza>','CONNECT')` za sve aplikacijske uloge i za `PUBLIC` na 6 baza iz §3.2; HBA: potvrditi da nema neželjenog `trust` na mrežnim sučeljima.
6. Odluke za vlasnika: (a) čuvati li `immich` bazu zatvorenom (sada jest) ili je ukloniti iz migracije; (b) sudbina `template_postgis`; (c) zadržati `trust` na loopbacku u novom servisu; (d) redoslijed `search_path` u `postgres` bazi.

## 6. Popis nedostajućih elemenata (u B1)

1. Vlasništvo i svojstva za svih 31 baza.
2. ACL baze za 6 baza (chatwoot, crowdsec, immich, nextcloud, powerdns, postgres).
3. `ALTER DATABASE SET search_path` za `postgres` (točan redoslijed) i `farma_db` (nastaje samo ako se ekstenzije instaliraju istim redoslijedom).
4. Komentar na bazu `postgres`.
5. `template_postgis` (template baza, izvan B1).
6. `pg_hba.conf` i `postgresql.conf` (razina instance).

Sve što je opisano „pokriveno" u §1 potvrđeno je u B3/B3.3 usporedbom produkcija ↔ restore okruženje. Ništa u ovom auditu nije mijenjalo produkciju, testne baze, dumpove ni Borg arhiv. Test kontejner je zaustavljen (`exited`, exit 0); `postgis` i `immich-db` su healthy, 0 restartova.

**B4_AUDIT_COMPLETE** (nedostaju: svojstva/vlasništvo baza, 6 ACL-ova baza, `postgres` search_path/komentar, `template_postgis`, HBA/conf; predloženo: dopuna B1 i redoslijed primjene iz §5)
