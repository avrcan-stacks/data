# 94 — Immich: preuzimanje baze u Immich Compose

Datum: 2026-11-27 UTC. PostgreSQL **18.7**, VectorChord 1.1.1 i pgvector 0.8.2 nisu nadograđivani. Aplikacija je u vrijeme zahvata već bila **v3.4.2**; njezine postojeće lokalne izmjene očuvane su.

## Konfiguracija

- Servis `immich-db` sada je u `/opt/stacks/immich/docker-compose.yml`, projekt `immich`, uz bazni Dockerfile `/opt/stacks/immich/Dockerfile.database`. Definicija je uklonjena iz `/opt/stacks/data/docker-compose.postgres-new.yml`; ostale lokalne izmjene u toj datoteci sačuvane su.
- Image i njegov ID ostali su isti (`sha256:f03c22cfc33cb739d7f8e05b3723b5011ee6b69bf7b3243905ddd0632938e6e3`); ime kontejnera `immich-db`, mreža `postgis`, Postgres postavke, healthcheck, 4 GiB memorije i 1 GiB shared memory zadržani. Immich servis pri pokretanju čeka healthy bazu.
- Podatkovni bind mount `/opt/stacks/data/immich-postgres/data-pg18` i backup mount `/opt/stacks/data/backups` nisu premješteni. PostgreSQL system identifier prije i poslije identičan. Lozinka je pohranjena u gitignored `/opt/stacks/immich/.env.database` s pravima 0600; vrijednost odgovara prethodno pokrenutom kontejneru, nije ispisana ni dodana u Git.

## Izvedba i provjere

- Redovi su najprije bili nepauzirani i bez aktivnih poslova; pauzirani su i ispražnjeni aktivni poslovi. `backgroundTask` ne može se pauzirati. Zabilježeni su produkcijski API podaci za v3.4.2. Zaustavljeni su Immich server, bridge i media operations, dok Redis i ML nisu zaustavljani.
- Privremeno je postavljen `CONNECTION LIMIT 0` za obje Immich baze, završene postojeće veze i izrađeni dumpovi obiju baza, `postgres` baze i globals. Lokalni SHA-256 i TOC provjere prošli su. Backup i prije-zahvata Compose datoteke: `/opt/stacks/data/backups/immich-compose-transfer-20261127T114045Z/`.
- Enkriptirani Borg arhiv `immich-compose-transfer-20261127T114045Z`, fingerprint `fbe0b5a8feeece34aceba73fce9559c89362b646c1265f85bdb3546266f521b7`, nalazi se u postojećem Storage Box repozitoriju; svi dumpovi, globals i obje Compose datoteke pročitani su iz arhiva i uspoređeni SHA-256. Dumpovi obiju Immich baza bilježe privremeni connection limit 0; pri njihovoj eventualnoj obnovi treba vratiti željeni limit -1 nakon provjere.
- Stari kontejner zaustavljen je i preimenovan u `immich-db-before-compose-transfer-20261127`, a novi `immich-db` pokrenut iz Immich Composea nad istim PGDATA-om. Oba nikad nisu bila pokrenuta istodobno. Obje baze imaju ispravan limit -1 i collation 2.36/2.36; 85 javnih tablica u glavnoj i 72 u prethodno sačuvanoj bazi imaju jednake brojeve redaka i sekvence prije i poslije. Oba VectorChord indeksa prisutna.
- API provjera nakon pokretanja, uz pauzirane pa potom i uključene redove: 10/10 PASS, statistike, 8 knjižnica, albumi i 792 osobe jednaki; rezultati deset smart pretraga jednaki su u svih 20 rezultata (min/mean overlap 1,00). Poznati facialRecognition failed=1 nije se povećao. Redovi su vraćeni na početno stanje.
- `immich-db`, server, ML, Redis, Nextcloud bridge i media operations healthy. `postgres` i `postgis` healthy. Immich Compose `config --quiet` prolazi; data Compose sada navodi samo servis `postgres`. Baza sadrži 15 aktivnih/idle Immich veza u trenutku završne provjere.
- Izvorni kontejner ostao je zaustavljen kao mogućnost povratka. Njegov Docker health status može ostati `unhealthy` jer je ugašen; ne predstavlja stanje aktivne baze. Ne koristiti automatsko uklanjanje orphan kontejnera dok se čuva za povratak.

## Povrat

Prije povratka pauzirati i isprazniti redove, zaustaviti Immich i integracije, uredno zaustaviti novi `immich-db` i preimenovati ga u drugi naziv. Tek kad je zaustavljen, vratiti ime prethodnom kontejneru i pokrenuti ga nad istim PGDATA-om. Uskladiti obje Compose datoteke s prethodnom konfiguracijom iz backupa, pazeći na druge promjene nastale poslije zahvata; ne prepisivati ih naslijepo. Provjeriti bazu, API, redove i servise. Budući da oba kontejnera koriste isti sačuvani direktorij i isti image, povratom se ne vraća stariji snapshot podataka. Nikad ne pokretati oba kontejnera nad istim PGDATA-om.
