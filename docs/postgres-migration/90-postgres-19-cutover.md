# 90 — Produkcijski prijelaz PostgreSQL 16 na 19

Datum: 2026-11-26 UTC. Samo servis `postgres` u projektu `data-postgres-next`.

- Izvor: PostgreSQL 16.16, image `postgres-standard-local:16.16-bookworm-vector0.8.2-cron1.6.7`, direktorij `/opt/stacks/data/postgres-standard/data`.
- Cilj: PostgreSQL 19.0, image `postgres-standard-local:19.0-bookworm-vector0.8.7-cron1.6.8`, direktorij `/opt/stacks/data/postgres-standard/data-pg19`.
- `Dockerfile.postgres19` koristi pgvector 0.8.7 i pg_cron 1.6.8 (SQL verzija 1.6). `cron.launch_active_jobs=off`; data checksums uključeni.
- Probe 16 → 17 → 18 → 19 obnovom kopije uspjele; cilj je u produkciji obnovljen iz završnog dumpa PG16, a ne iz starije probne kopije.
- Prije završnog dumpa privremeno su odbijene TCP veze i završene postojeće TCP sesije; inventar prije toga nije pokazao vanjskih klijenata. Nakon dumpa i obnove izvor je čisto zaustavljen, a njegov `pg_hba.conf` vraćen.
- Završni dumpovi baza `postgres`, `autotramita_calc_dev`, globalne uloge, checksumovi, izvorni HBA i original Compose datoteke nalaze se u `/opt/stacks/data/backups/postgres19-cutover-20261126T082417Z/` (privatno; globals sadrži hashove lozinki). SHA-256 provjere i restore s `--exit-on-error` prošli su.
- Šest brojeva redaka u shemi `calculator` podudara se; `vehicle_catalog_entry` ima 70931 redak. Vlasnik baze i database ACL odgovaraju izvoru. Provjereni su CONNECT za app/importer i SELECT za app na `vehicle_catalog_entry`.
- `docker compose ... ps`: postgres healthy; `pg_isready` prihvaća veze; autentikacija administratorskom rolom na bazi uspješna preko mreža `postgis`, `backend`, `hetzner_net`. ANALYZE izvršen. Nije izvršen cjelovit test aplikacije ni potvrđena offsite kopija završnog dumpa.
- Izvorni PG16 direktorij zadržan je i ne smije se brisati bez izričite upute. Povrat na njega nakon početka upisa na PG19 gubi sve kasnije promjene ako se one prethodno ne prenesu: najprije zaustaviti upise, izraditi i provjeriti novi PG19 backup, utvrditi plan prijenosa promjena, pa tek onda razmatrati vraćanje originalnog Composea iz backup direktorija.

## Provjera aplikacije i offsite kopija (2026-11-26)

- Privremeni `autotramita-calculator:cp03` s aplikacijskom ulogom na produkcijskoj bazi PG19 pokrenut je samo na `127.0.0.1` i zatim uklonjen. Preglednički `scripts/calculator/e2e_smoke.mjs` prošao je **60/60** provjera na desktop i mobilnoj veličini, uključujući podatke iz baze, pretraživanje, izračune i PDF. Log: `backups/postgres19-app-smoke-20261126/browser-retry.log`. To nije test javne adrese ili Traefika: kalkulator nije bio deployan.
- Ispravak provjere prijave: prethodna tvrdnja da lozinka ne odgovara hashu bila je pogrešna; datoteka `calc-demo-password` sadrži označene retke `user` i `password`, a prvi test pogrešno je upotrijebio cijeli sadržaj kao lozinku. Izdvojena lozinka odgovara i aplikacijskom i Traefik hashu. Test s postojećom pristupnicom na privremenom kalkulatoru: anonimni zahtjev 401, autentificirani zahtjev prema datasetu 200. Lozinka i konfiguracija nisu mijenjane.
- Borg repozitorij `ssh://storagebox/./backups/postgres/repository`, ID `0d89819fb0aa07c6adc1583c0f0696955391535a536b6645141b9bc10ce1b86b`: predmigracijski arhiv `postgres19-cutover-20261126T082417Z`, fingerprint `940371ef7f11f63afa4d307d56919b88ca1a23d21c271a33439fcaa2d2dd1405`. `borg check --verify-data` i ekstrakcija s usporedbom svih datoteka prošli su.
- Svježi PG19 arhiv `postgres19-live-20261126T083046Z`, fingerprint `9b9b10e0759d353ab5941ed8c85310c682ae8182df9512d35b117b72da8dede9`: `borg check --verify-data`, izdvajanje, provjera SHA-256 i usporedba svih pet arhiviranih datoteka prošli su. Tri lokalna loga restore testa dodana su nakon izrade arhiva i zato nisu u arhivu. PG19 dump je također obnovljen u izoliranom PG19 kontejneru: 70931 redak, aplikacijska SELECT dozvola očuvana.
- Ovo su provjerene kopije u jednom offsite repozitoriju; ne potvrđuju automatski raspored budućih backupova.
