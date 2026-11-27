# 92 — Mozzart: prelazak s PostGIS-a na PostgreSQL 19

Datum: 2026-11-26 UTC. Izvor: `postgis` / PG16.13 / `mozzart_db`. Cilj: `postgres` / PG19.0 / `mozzart_db`.

## Priprema

- Nema aplikacijskih geometry/geography stupaca; postojeći PostGIS SQL 3.4.3 uklonjen je samo s izolirane međukopije pomoću `DROP EXTENSION postgis RESTRICT`. Zastarjeli ACL zapisi PostGIS funkcija u izvornom dumpu riješeni su filtriranjem točno 15 prethodno dokumentiranih stavki; nijedna poslovna tablica nije izostavljena.
- Izolirana proba: restore u standardni PG19 bez PostGIS-a, 125 javnih tablica, Django `check --database default` bez grešaka, 0 neprimijenjenih Django migracija, privremeni web na izoliranoj mreži vratio HTTP 200 na `/admin/login/`. Test nije obuhvatio sve autentificirane poslovne tokove.
- Na PG19 stvorena je uloga `postgis`, s istim SCRAM verifierom kao na izvoru, bez superuser/createdb/createrole prava. Aplikacijska lozinka testirana je prema cilju bez ispisa vrijednosti.

## Izvedba i validacija

- Zaustavljeni su Mozzart web, worker i beat. Izvorna baza zaključana je preko connection limit 0, postojeće sesije završene; ostale baze na `postgis` nisu zaustavljene.
- Svježi dump i globals pod freezeom, original Mozzart Compose i kontrolne sume: `/opt/stacks/data/backups/mozzart-pg19-cutover-20261126T100311Z/`. Enkriptirani Borg arhiv `mozzart-pg19-cutover-20261126T100311Z` nalazi se u postojećem Storage Box repozitoriju. Dump, globals i Compose verificirani su čitanjem i usporedbom SHA-256 s offsite arhivom.
- Završni dump je obnovljen u izoliranu PG16.16 međubazu; `DROP EXTENSION postgis RESTRICT` prošao je; nastali dump obnovljen je u novu produkcijsku `postgres/mozzart_db` pomoću `pg_restore --exit-on-error`.
- Prije pokretanja aplikacije: podudarni `count(*)` u 125 poslovnih tablica i sve 122 vrijednosti sekvenci. Nova baza je u vlasništvu `postgis`; collation recorded/actual 2.36/2.36. `pg_extension` ima samo `plpgsql`.
- `docker-compose.yml` promijenjen je samo u hostu DB URL-a za web/worker/beat; promijenjen je i host `DATABASE_URL` u gitignored `.env` bez promjene prava ili lozinke. Print bridge učitava `.env`, ali kod ne koristi bazu; nije ponovno pokrenut samo zbog neiskorištene varijable.
- Web, Celery worker i beat potvrđeno se spajaju na `mozzart_db` s `server_version_num=190000`, `docker compose ps` running; web `/admin/login/` HTTP 200, `manage.py check --database default` bez grešaka. Nakon pokretanja nisu pronađeni Traceback, OperationalError ili ProgrammingError u pregledanim logovima.
- `scripts/migration/create_db_dump.sh` koristi kontejner `postgres`; verificiran novim dumpom, SHA-256 i pg_restore TOC provjerom.
- Postcutover dump i PG19 globals: `backups/mozzart-pg19-postcutover-20261126T100311Z/`; Borg arhiv istog imena, datoteke offsite pročitane i uspoređene po SHA-256. Izolirana PG19 obnova identičnog dumpa uspjela (`pg_restore --exit-on-error`, 125 tablica, 262 zapisa `django_migrations`).

## Zadržavanje i povrat

Izvorni `postgis/mozzart_db` nije obrisan, ali ima `CONNECTION LIMIT 0` kako stari nesuperuserski klijenti ne bi upisivali u zastarjelu kopiju. Superuser može zaobići limit. Novi upisi nakon aktivacije postoje samo na PG19: prije bilo kakvog povratka zaustaviti sve pisce, napraviti i provjeriti svjež PG19 dump, izraditi plan očuvanja/prijenosa novih promjena i provjeriti sve klijente. Jednostavno vraćanje starog Composea i limita na -1 izgubilo bi kasnije upise.

Stari `scripts/migration/restore_db_dump.sh` i `verify_stack.sh` napisani su za prethodni PostGIS stack, a restore skripta mijenja ulogu i koristi `--clean`; nisu prikladni za aktualni PG19 i ne smiju se koristiti kao aktualni restore postupak. Potreban je zaseban testiran postupak obnove na izoliranoj bazi prije povratka u produkciju.

## Zadržavanje stare kopije

Odluka vlasnika 2026-11-26: staru bazu `postgis/mozzart_db` zadržati najmanje mjesec dana, do **2026-12-26 UTC**. Ostaje s `CONNECTION LIMIT 0`. Nakon toga, prije bilo kakvog uklanjanja, provjeriti da aplikacija i dalje koristi PG19, da nema aktivnih ili konfiguriranih klijenata stare baze te da postoje nedavni provjereni backupi. Uklanjanje nije izvršeno ni automatski zakazano; zatražiti izričitu uputu prije brisanja produkcijskih podataka.
