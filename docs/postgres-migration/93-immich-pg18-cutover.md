# 93 — Immich: PostgreSQL 16.16 → 18.7

Datum: 2026-11-26 UTC. Immich aplikacija ostaje v3.3.5. `immich-db` sada koristi `immich-db-local:18.7-bookworm-vector0.8.2-vchord1.1.1` iz `Dockerfile.immich-db18`; zasebni PGDATA je `/opt/stacks/data/immich-postgres/data-pg18`. Stari PG16 PGDATA `/opt/stacks/data/immich-postgres/data` sačuvan je, bez brisanja.

## Priprema i proba

- Obje izvorne baze `immich` i `immich_failed_20261115t150714z_` obnovljene su na izoliranom PG18, uz globals i `postgres` bazu. VectorChord 1.1.1, pgvector 0.8.2, indeksi `face_index` i `clip_index` prisutni. Nearest-neighbour provjere u oba indeksa prolaze, uz `vchordrq.probes=1`.
- Izolirani Immich API-only server koristio je zasebnu internu Docker mrežu, zaseban Redis/ML i zaseban `/data`; produkcijske Nextcloud datoteke bile su montirane samo za čitanje. Prvi pokušaj s produkcijskim `/data` read-only nije uspio jer Immich pri pokretanju piše `.immich` markere; ponovljeno sa zasebnim direktorijem i kopijama markera, bez pisanja u produkcijske fotografije.
- Usporedba API-ja s produkcijskim baselineom: 10/10 PASS; 55.630 fotografija, 1.306 videa, 8 knjižnica, albumi i osobe jednaki; pametno pretraživanje za 10 upita minimalno 0,95 i prosječno 0,98 podudaranja top-20.

## Završno prebacivanje

- Svi redovi inicijalno nepauzirani, aktivni poslovi 0. Pauzirani su dostupni redovi, pričekano završavanje poslova, zabilježen API baseline; `backgroundTask` se ne može pauzirati. Zatim su zaustavljeni Immich server, Nextcloud bridge i media operations. Redis i ML nisu zaustavljeni.
- Obje PG16 baze stavljene su na connection limit 0 i napravljeni dumpovi pod freezeom, globals, `postgres` dump i prije-cutover Compose u `/opt/stacks/data/backups/immich-pg18-cutover-20261126T105335Z/`. Lokalne kontrolne sume prolaze. Enkriptirani Borg arhiv `immich-pg18-cutover-20261126T105335Z`, fingerprint `cf3f9e6e532e4c3d58814ce0cc7ac8dfc39905ad7ee093bc32e716f93db466c5`; sva tri dumpa, globals i Compose pročitani su natrag i uspoređeni SHA-256.
- Obje baze obnovljene su u zaseban PG18 direktorij: `pg_restore --exit-on-error`; 72 tablice u svakoj imaju jednak broj redaka prema zamrznutom izvoru, a vrijednosti sekvenci podudaraju se. Obje baze i dalje postoje, vlasnik `immich`, connection limit -1; collation 2.36 odgovara aktivnoj 2.36. Data checksums uključeni.
- Nakon pokretanja produkcijskog Immicha prvi API verify imao je 9 PASS i 1 FAIL: aplikacija je automatski ponovno otvorila `metadataExtraction` red. U tom trenutku aktivnih poslova nije bilo, a u `library` redu bilo je 16 poslova na čekanju. Red je ponovno pauziran i provjera ponovljena: 10/10 PASS. Redovi su zatim vraćeni na početno stanje nepauziranosti, bridge i media operations pokrenuti. Ponovna provjera nakon otvaranja 10/10 PASS; svi redovi nepauzirani, poznati raniji facialRecognition failed=1 bez promjene.
- U logu su se pojavili ffprobe errori za točno 12 prethodno dokumentiranih nevaljanih Motion Photo MP4 datoteka (dok. 50/51); 0 novih neidentificiranih ID-ova. To je postojeće stanje sadržaja, ne dokaz novog oštećenja; nisu mijenjane datoteke radi popravka.
- `immich-db`, server, ML, Redis, bridge i media operations healthy. Serverov `pg_dump` i `pg_dumpall` su verzije 18.6, a test čitanja globals na PG18 prolazi. Sljedeći redovni Immich backup nije čekan niti ručno pokrenut jer može provesti retenciju postojećih kopija.

## Backup nakon prebacivanja i povrat

- PG18 postcutover online dumpovi, globals, TOC i SHA-256: `backups/immich-pg18-postcutover-20261126T105335Z/`. Enkriptirani Borg arhiv istog imena, fingerprint `4f6e78a2bfa36d4656063fa5e6155dbbf6ebb8552a82362c72aaf5b62bf30c5a`; sva tri dumpa i globals uspješno pročitani i uspoređeni po SHA-256. Izolirana obnova obiju baza pomoću `pg_restore --exit-on-error` prošla; oba vektorska indeksa prisutna.
- Stari PG16 direktorij ostaje sačuvan i obje stare Immich baze imaju connection limit 0. Superuser može zaobići limit. Nakon otvaranja PG18 mogu postojati novi upisi: prije povratka zaustaviti pisce, napraviti provjeren backup, isplanirati očuvanje/prijenos novih podataka i tek onda vratiti stari image, direktorij i connection limite. Samo prebacivanje na staru kopiju izgubilo bi kasnije upise.
- Baze su sigurnosno kopirane; navedeni Borg arhivi ne potvrđuju offsite kopiju fotografija i videozapisa.
