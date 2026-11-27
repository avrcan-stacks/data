# 91 — PostGIS: priprema i izolirana proba nadogradnje

Datum: 2026-11-26 UTC. Produkcijski servis `postgis` ostaje na PostgreSQL 16.13. Nema promjene produkcijskog PGDATA, Composea ili aplikacija.

## Izrađeni imagei

- `Dockerfile.postgis1616`: probni `postgis-local:16.16-bookworm-postgis3.6.2-cron1.6.7-vchord1.1.1` izrađen iz postojeće lokalne produkcijske slike provjerenog ID-a `sha256:33e372cc42ccaa91156d5072e48836abb2e532063dfdc79aa30e17df333a3bf0`. U njega su instalirani PostgreSQL server i klijent 16.16; build provjerava postojeće verzije libc, PostGIS, cron i pgvector. Ovaj build ovisi o prisutnosti točnog početnog lokalnog imagea; prije ponovne izrade provjeriti njegov ID.
- `Dockerfile.postgis18-rehearsal`: probni image `postgis-local:18.7-rehearsal-postgis3.6.4-vchord1.1.1`. PostgreSQL 18.7, PostGIS 3.6.4 i Tiger, pg_cron paket 1.6.8, pgvector 0.8.7, vchord 1.1.1. Samo za izoliranu probu.

## Provjere

- Iz `farma_db`, `mozzart_db`, `qubit_user`, `immich` izrađeni su odvojeni online dumpovi i globals, SHA256 provjere prolaze: `backups/postgis1616-rehearsal-20261126T090425Z`. Nisu istodobna konzistentna kopija svih baza.
- I na PG16.16 i na PG18.7 strogi restore `qubit_user` i `immich` prošao je. Na PG18 vidi se vchord 1.1.1, vector 0.8.7, PostGIS 3.6.4, dva `vchordrq` indeksa i sedam cron definicija. Izvršavanje cron poslova tijekom probe isključeno.
- `farma_db` i `mozzart_db`: strogi restore na oba imagea nije uspio, zbog poznatih nesklada starih PostGIS SQL funkcija i dozvola. Na PG18 su dodatno uspješno obnovljene uz prethodno dokumentiranih 18 odnosno 15 izuzetaka iz dokumenta 71; sve iznimke točno mapirane na nove dumpove. Prostorni ST_Transform upiti prolaze. Ovo nije beziznimni restore niti potpuna provjera kompatibilnosti aplikacija.
- Testni kontejneri `postgis1616-rehearsal-20261126` i `postgis18-rehearsal-20261126` bili su bez mreže i zaustavljeni nakon probe. Podaci produkcije nisu mijenjani.

## Otvoreno prije produkcije

- Potpun backup svih baza, globalnih objekata i postavki; potvrda konzistentnosti i offsite pohrane. Online dumpovi imaju odvojene trenutke snapshotova i nisu finalni cutover backup.
- Za PG18 dodatni restore i funkcionalne provjere svih baza, posebno stare `farma_db` / `mozzart_db`, `postgres`, `template_postgis`, i VectorChord upita. PostGIS 3.6.4 koristi drugačiju PROJ biblioteku od postojeće; usporediti relevantne prostorne rezultate.
- Osam baza prijavljuje collation mismatch; procijeniti zahvaćene indekse i sigurno ih obnoviti prije osvježavanja verzije kolacije. Ne provoditi `REFRESH COLLATION VERSION` kao zamjenu za obnovu indeksa.
- `cron.database_name=postgres`, ali `qubit_user` sadrži sedam aktivno označenih poslova; zadnji zabilježeni run je 2026-04-04. Razjasniti stvarno željeno ponašanje, bez automatskog uključivanja.
- Plan zaustavljanja i provjere ovisnih servisa, backup/rollback i provjera svih produkcijskih klijenata. Prije početka pisanja na novom clusteru povrat je jednostavniji; nakon pisanja treba očuvati i prenijeti nove promjene.

## Pripremni backup (2026-11-26)

- `backups/postgis-preupgrade-20261126T090851Z`: online custom dumpovi svih 29 baza koje dopuštaju povezivanje (uključujući `template1` i `template_postgis`), globals, pg_restore TOC i logovi. 30/30 SHA-256 provjera prošlo; veličina oko 3,3 GiB. Svaka baza ima zasebnu vremensku točku; nije globalno usklađen finalni backup.
- Storage Box Borg arhiv `postgis-preupgrade-20261126T090851Z`, fingerprint `7aca10d1ad1dcf533bac6a2190ef67e470bbff13f473484f95a51330dd2f4d49`: `borg create` i `borg check --verify-data` prošli. Puni skup nije obnovljen ni uspoređen s izvornim aplikacijama; pojedinačne probe opisane su gore.
- Konfiguracija i postavke zasebno u `backups/postgis-preupgrade-metadata-20261126T090851Z`, Borg arhiv istog imena, fingerprint `905630a0fd1822a9bbc4c37e3f360d2e966309827b10dd19cf21a5e4d6047a1c`. Ekstrakcija, usporedba i svih 7 SHA-256 provjera prošli. Datoteke su privatne i ne smiju u git.
- Dodatna usporedba probnih baza s izuzecima između PG16.16 i PG18.7: `farma_db` 175 i `mozzart_db` 126 tablica na obje verzije; probna transformacija točke 4326 → 3857 daje jednak rezultat. Ovo ne zamjenjuje test relevantnih prostornih podataka ili aplikacijskih funkcija.
- Produkcija ostaje na PG16.13 (`healthy`). Pripremni backup i probe nisu odobrenje ni dokaz spremnosti za produkcijski cutover; potrebno je razriješiti i testirati gore navedene prepreke.

## Dodatna provjera iznimaka i pg_cron (2026-11-26)

- Uspoređene su izolirane obnove **istih dumpova** na PG16.16/PostGIS 3.6.2 i PG18.7/PostGIS 3.6.4, uz ranije dokumentiranih 18/15 isključenja. `count(*)` je identičan za svih 139 javnih tablica `farma_db` i 126 javnih tablica `mozzart_db`. Devet stupaca tipa geometry u javnim tablicama `farma_db` ima jednak broj nepraznih vrijednosti i hash sortirane kolekcije EWKB vrijednosti. Rezultati i diff datoteke su u `backups/postgis18-rehearsal-20261126T090425Z/`.
- Prava SELECT/INSERT/UPDATE/DELETE provjerena za 144 tablice/pogleda pod `farma_app` i 128 pod `postgis` jednaka su između dviju probnih obnova. ST_AsGeoJSON, ST_HasZ i ST_HasM rade pod odgovarajućim ulogama; stari četveroargumentni poziv ST_AsGeoJSON(record,...) radi u obje probne baze na 18.
- Ta usporedba dokazuje podudaranje dviju obnova, ne potpunu podudarnost s produkcijom u trenutku provjere niti funkcionalnost svih aplikacija ili vanjskih SQL klijenata. Izostavljene ACL stavke i moguće promjene uklonjenih funkcija ostaju navedene u dokumentu 71. PostGIS 3.6.4 koristi različitu PROJ verziju; jedan test transformacije nije potpuna validacija svih transformacija.
- U produkciji pg_cron launcher se spaja na `postgres` (`cron.database_name=postgres`, iz Compose naredbe), gdje pg_cron ekstenzija i `cron.job` ne postoje. Sedam poslova pohranjeno je u `qubit_user`; ondje su svi označeni aktivnima, ali zadnji zabilježeni pojedinačni runovi su 2026-03-29 i 2026-04-04. `cron.log_run=on`. To je snažan dokaz da ih trenutačni launcher ne izvodi; provjera ne isključuje vanjske mehanizme izvršavanja. Pretraga `/opt/stacks/qubit`, dostupnih sistemskih cron/systemd datoteka i root crontaba nije našla navedene SQL funkcije.
- Poslovi su tri dnevna čišćenja logova sa zadržavanjem 60 dana, tri tjedna izvoza logova u `/srv/qubit/backups/` te satno stvaranje nginx particija. Korisnik: `qubit`; cron vremenska zona GMT. Produkcijske tablice `headscale_log`, `user_log` i `nginx_log` trenutačno su prazne; posljednja nginx particija pokriva razdoblje do 2026-04-07 02:00 CEST. Nije potvrđeno koriste li ih drugi klijenti.
- Na izoliranom PG18 svih sedam definicija vraćeno je u `qubit_user`, uz `cron.database_name=qubit_user` i `cron.launch_active_jobs=off`. Nije pokrenut nijedan zadatak. Podešavanje produkcijskog schedulera ili omogućavanje starih zadataka nije provedeno: promjena bi uključila čišćenje, eksport i DDL pa prvo treba utvrditi željenu politiku i potvrditi svrhu tih poslova.
- Probni kontejneri zaustavljeni; produkcijski `postgis` healthy, bez promjena konfiguracije ili podataka.

## Mozzart i ovisnost o PostGIS-u (2026-11-26)

- Produkcijska `mozzart_db` ima PostGIS 3.4.3, ali provjerom geometry/geography metapodataka i tipiziranih stupaca nije pronađen prostorni stupac. Izvorni kod pod `/opt/stacks/mozart/app` nema utvrđene GIS modele ni očite pozive PostGIS funkcija; konfiguracija koristi host `postgis`. Povijesni plan ju je zadržao na PostGIS-u jer je ekstenzija instalirana i nije bila potvrđena potpuna odsutnost aplikacijskih ovisnosti.
- Na izoliranoj PG18 kopiji obnovljenoj s prethodno dokumentiranih 15 iznimaka `DROP EXTENSION postgis RESTRICT` prošao je i bio vraćen pomoću ROLLBACK. Dodatno je napravljena zasebna kopija te baze, na njoj uklonjen PostGIS s RESTRICT, pa je dump obnovljen u izoliranu standardnu PG19 instancu bez PostGIS-a. Preostalih 125 `public` tablica imaju identičan broj redaka u obje izolirane kopije; `spatial_ref_sys` uklonjena je kao objekt PostGIS ekstenzije. Probni kontejneri zaustavljeni, produkcija nepromijenjena.
- Ovo je snažan dokaz da je migracija na obični PostgreSQL moguća, ali nije test produkcijske aplikacije ni dokaz da nema vanjskih SQL korisnika. Za produkciju je potrebna nova finalna kopija i odvojen plan: konzistentan dump, transformacija bez PostGIS objekata i zaostalih ACL-ova, restore u zaseban PG19 cilj, provjera poslovnih podataka, korisničkih prava i aplikacijskog bootstrapa, koordinirano prebacivanje i rollback.
