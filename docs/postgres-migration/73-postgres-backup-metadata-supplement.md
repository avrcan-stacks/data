# 73 — B5: dodatak metapodataka uz B1 backup (lokalna priprema)

Datum: 2026-11-18, 09:24 UTC. Status: **`B5_LOCAL_SUPPLEMENT_READY`** (lokalno spremljeno i provjereno; **nije** arhivirano na Storage Box).

Odobren je samo lokalni dodatak. Produkcija je samo čitana (SELECT, `pg_dump --schema-only --create` filtriran na linije razine baze, kopije konfiguracijskih datoteka kroz `docker exec … cat`). Nisu mijenjani produkcija, PostgreSQL, Docker servisi, B1 backup, njegovi hashevi ni Borg arhiv; nije pokrenut novi PostgreSQL servis; nema migracije ni Git operacija; Borg nije korišten. Sadržaj konfiguracijskih datoteka i tajne nisu ispisivani.

## Lokacija i dozvole

- Direktorij: `/opt/stacks/data/backups/b5-meta-20261118T092458Z/` (**izvan PGDATA** `/opt/stacks/data/postgres/data`; provjereno prije pisanja; unutar gitignoriranog `backups/`).
- Dozvole: direktoriji `0700` (0 iznimaka), datoteke `0600` (0 iznimaka). Veličina: 112212 B, 59 datoteka.
- Referenca na B1: `/opt/stacks/data/backups/b1-20261118T080633Z/` (nepromijenjen: 157/157 OK, SHA-256 `SHA256SUMS` = `602ff48819f64069ba12413785c0e60d12fe404459842afefd23f6a1599703cb`, isti prije i poslije; 0 novijih datoteka).

## Što je spremljeno

| Stavka | Datoteka | Napomena |
|---|---|---|
| Svojstva svih baza | `database-properties.psv` | 31 baza + `template_postgis`: vlasnik, encoding, locale, provider, template, allow_conn, conn_limit, tablespace, ACL, collation verzija, komentar. Popis 31 baza identičan je B1 `databases.txt`. |
| SQL naredbe razine baze (izvorne) | `statements/original/<baza>.sql` | 75 naredbi za 31 baza + 4 za `template_postgis` = 79; **nepromijenjene, izvorni redoslijed** |
| Redoslijed primjene | `statements/ordered/01-create-databases.sql` (62 naredbe), `02-post-restore-database-settings.sql` (13), `03-template_postgis-optional.sql` (4) | multiskup naredbi jednak izvornom (62 + 13 + 4 = 79) |
| `search_path` (izvorni redoslijed) | `search_path-original.psv` | v. dolje |
| Atributi rola | `role-attributes.psv` | 21 uloga, **bez password hasheva** (lozinke ostaju samo u B1 `globals.sql`) |
| `template_postgis` | `template_postgis/info.txt` | samo svojstva, ekstenzije, sheme; **bez podataka** |
| Referentne konfiguracije | `reference/` | `pg_hba.conf`, `pg_ident.conf`, `postgresql.conf`, `postgresql.auto.conf`, `PG_VERSION`, naredba pokretanja kontejnera, nezadane postavke (`settings-nondefault.psv`, redigirano), sažetak HBA pravila |
| Verifikacija | `verification/queries/*.sql`, `verification/expected/*` | read-only upiti i produkcijska polazna vrijednost za usporedbu s novim clusterom |
| Opis i redoslijed | `README.md` | |
| Manifest | `SHA256SUMS` | 59 stavki, `sha256sum -c` = svi OK; SHA-256 manifesta: `b4afdc2c201cbbace840abe15e1093f4217eb15da66104c5f95aef96216b1f59` |

## Provjera sadržaja i redoslijeda 75 naredbi

- Naredbe su **ponovno generirane** iz produkcije i **identične su** (sadržaj i redoslijed) naredbama iz audita (doc 72) — razlika 0.
- Programska provjera svake baze prema živim svojstvima (79 naredbi, 32 baze): `CREATE DATABASE` je prva naredba i točno jedna (TEMPLATE template0, `ENCODING`, `LOCALE`, `LOCALE_PROVIDER = libc` jednaki produkciji); `ALTER DATABASE … OWNER TO` je druga i jednak vlasniku; ACL naredbe simulirane nad zadanim ACL-om daju **točno** produkcijski `datacl` (svih 32); komentar i `SET search_path` odgovaraju produkciji; `IS_TEMPLATE` samo za `template_postgis`. **Pogrešaka: 0.**
- Redoslijed unutar baze: CREATE, OWNER, zatim (REVOKE/GRANT, COMMENT, SET) kako ih emitira `pg_dump`; među fazama: `01` (stvaranje) prije restorea, `02` (prava/postavke) nakon restorea.
- Faza 1 komentira `CREATE DATABASE postgres` (baza postoji u svakom novom clusteru); `ALTER … OWNER` ostaje.
- Ispravak vlastitog propusta iz audita (doc 72): upit koji sam tamo koristio za komentare (`obj_description`) ne vidi komentare baza jer su to **zajednički objekti** (treba `shobj_description`); zaključak audita (1 komentar, `postgres`) ostao je točan jer je dolazio iz `pg_dump` naredbi. Dodatak koristi ispravan upit (`verification/queries/db_properties.sql`).

### Naredbe faze 2 (13)

`REVOKE/GRANT … ON DATABASE` za `chatwoot`, `crowdsec` (2), `immich` (4), `nextcloud`, `postgres` (GRANT CONNECT … TO stay_uzorita_ro), `powerdns` (GRANT ALL … TO powerdns); `COMMENT ON DATABASE postgres`; `ALTER DATABASE farma_db SET search_path …` i `ALTER DATABASE postgres SET search_path …`. Devet baza s eksplicitnim ACL-om jednakim zadanom ne treba nikakvu naredbu.

## Izvorni `search_path` redoslijed (razina baze)

| Baza | Vrijednost |
|---|---|
| farma_db | `"$user", public, tiger, topology` |
| postgres | `"$user", public, topology, tiger` |
| template_postgis | `"$user", public, topology, tiger` |

Ne postoje `ALTER ROLE … SET` ni `ALTER ROLE … IN DATABASE … SET`. Skripte ekstenzija `postgis_topology`/`postgis_tiger_geocoder` same postavljaju `search_path` pri instalaciji (u B3 testu `postgres` je dobio redoslijed `tiger, topology`), pa se **eksplicitna naredba iz faze 2 mora primijeniti nakon instalacije ekstenzija** da redoslijed odgovara produkciji.

## `template_postgis` (zasebna dokumentirana stavka)

Vlasnik `postgres`, UTF8 / `en_US.utf8`, `IS_TEMPLATE = true`, `allow_conn = true`, bez ACL-a, 19 MB, collation verzija 2.31; ekstenzije: `postgis`, `postgis_topology`, `postgis_tiger_geocoder` (sve 3.4.3), `fuzzystrmatch 1.2`; sheme: `public`, `tiger`, `tiger_data`, `topology`; `search_path` kao gore. Spremljene su samo 4 naredbe (`03-template_postgis-optional.sql`) i opis. **Sadržaj (podaci/objekti ekstenzija) nije izvezen i nije u B1** — ako se ona koristi kao predložak, treba je ponovno izgraditi `CREATE EXTENSION` naredbama (3.6.2) ili posebno izvesti uz odobrenje. Iz kataloga se ne može utvrditi koje su baze iz nje stvorene.

## Referentne konfiguracije (nisu za izravnu uporabu)

- Spremljene kao kopije za usporedbu. Provjera tajni: nijedna aktivna postavka nema ključ tipa password/secret/token/key; uzorci hasheva (`SCRAM-SHA-256$…`, `md5…`) i `rolpassword` nisu pronađeni (jedini „pogodak" je naziv stupca u upitu `role_attributes.sql`). Sadržaj nije ispisan.
- `pg_hba.conf`: 9 aktivnih pravila — 2× `local trust`, 4× `host trust` (127.0.0.1 i ::1, uključujući replication), `host chatwoot chatwoot all scram-sha-256`, `host all chatwoot all reject`, `host all all all scram-sha-256`. `pg_ident.conf`: bez aktivnih pravila. `postgresql.conf`: aktivno `listen_addresses`, `max_connections=100`, `shared_buffers`, WAL veličine, `shared_preload_libraries=vchord,pg_cron`, `cron.database_name=postgres`; `postgresql.auto.conf`: bez postavki. PostgreSQL 16 (`PG_VERSION` 16).
- **Novi servis ne smije izravno koristiti ove datoteke**: potrebno je zasebno odlučiti o `trust` na loopbacku/replication, adresama, `listen_addresses` i putanjama; `shared_preload_libraries`/`cron.database_name` dolaze iz Compose naredbe (spremljena u `reference/runtime-command.txt`).

## Što još nedostaje

1. Dodatak **nije arhiviran na Storage Box** (čeka odobrenje i unos Borg fraze).
2. `template_postgis` sadržaj (nije u B1 ni ovdje).
3. Odluke vlasnika bez kojih se konfiguracija novog servisa ne može finalizirati: `trust` na loopbacku, `immich` baza zatvorena ili izostavljena, redoslijed `search_path` u `postgres`.
4. Compose/Dockerfile datoteke nisu dio dodatka (nalaze se u Gitu).
5. Dodatak je snimka u 09:24 UTC, ≈78 min nakon B1 dumpova (08:06–08:10); popis baza jednak je B1, ali promjene prava/postavki nakon 08:06 nisu isključene (pregledom nisu uočene).
6. Praznina iz B3.2/B3.3: izostavljene stavke restore lista za `farma_db`/`mozzart_db` (liste su u `b3-restore-test-…/lists/`, **nisu** dio ovog dodatka) — preporuka je arhivirati ih zajedno s dodatkom u istom Borg arhivu ili posebnom dopunom.

## Može li se dodatak sigurno arhivirati na Storage Box?

**Da.** Nema password hasheva ni tajni (provjereno), 112 KB, dozvole 0700/0600, manifest prolazi, B1 i Borg repozitorij nisu dirani. Predloženi način (nakon tvog odobrenja, koraci kao u B2): novi arhiv `postgres-b5-meta-20261118T092458Z` u istom repozitoriju, `borg create --compression zstd,3` iz direktorija dodatka (relativne putanje), zatim `borg list`, `borg check`, `borg check --verify-data -a`, `borg extract` u izolirani direktorij i `sha256sum -c SHA256SUMS`. Borg fraza se unosi samo u tvom privatnom terminalu (ili iz `0600` datoteke/`BORG_PASSCOMMAND` koju sam kreiraš). Preporuka: u isti arhiv uključiti i `b3-restore-test-…/lists/` (liste izostavljenih stavki) kopirane u poseban poddirektorij dodatka, ako to odobriš.

**B5_LOCAL_SUPPLEMENT_READY** (spremljeno lokalno; arhiviranje na Storage Box čeka odobrenje)
