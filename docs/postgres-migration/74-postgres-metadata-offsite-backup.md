# 74 — B5.1: off-site arhiviranje B5 metapodataka i B3.3 restore lista

Datum pripreme: 2026-11-18. Izvršeno: 2026-11-18, 09:32:54–09:34:53 UTC. Status: **`B5_1_OFFSITE_METADATA_BACKUP_PASS`** — svi izlazni kodovi 0, oba manifesta 100 % u vraćenoj kopiji.

- Izvor: `/opt/stacks/data/backups/b5-meta-20261118T092458Z/`
- Repozitorij: `ssh://storagebox/./backups/postgres/repository` (ID `0d89819fb0aa07c6adc1583c0f0696955391535a536b6645141b9bc10ce1b86b`)
- Arhiv: `postgres-b5-meta-20261118T092458Z`, kompresija `zstd,3`

## 1. Izvršeno lokalno (bez fraze)

| Korak | Rezultat |
|---|---|
| Postojeći manifest `SHA256SUMS` (B5) | **59/59 OK**, 0 neuspjeha; SHA-256 manifesta `b4afdc2c201cbbace840abe15e1093f4217eb15da66104c5f95aef96216b1f59` (nepromijenjen) |
| Pripadnost B3.3 lista dumpovima | `farma_db.orig.list` i `mozzart_db.orig.list` **bajtovno identične** svježem `pg_restore -l` nad B1 dumpovima (zaglavlja: `dbname: farma_db` / `mozzart_db`, „Archive created at" 09:06:33 / 09:07:18 CET, PostgreSQL 16.13); SHA-256 dumpova iz B1 manifesta: `farma_db.dump` `d034e6b2dc56…0331`, `mozzart_db.dump` `c4eca28237b0…ae8f` (isti hashevi izračunati sada nad B1 datotekama) |
| `*.strict-exclusions.list` | razlikuju se od `orig.list` isključivo s `;` ispred izvornih redaka: **18** (`farma_db`, aktivno 2562/2580) i **15** (`mozzart_db`, aktivno 1995/2010) |
| Kopiranje lista | u **novi poddirektorij** `b33-restore-lists/` (0700, datoteke 0600): 4 liste + `README.txt` (sadrži SHA-256 dumpova i uputu za `pg_restore -L`); nijedna postojeća datoteka B5 paketa nije mijenjana |
| Zasebni manifest za liste | `b33-restore-lists/SHA256SUMS.b33-lists` (5 stavki), `sha256sum -c`: 5/5 OK |
| Izvorni manifest nakon dodavanja | i dalje 59/59 OK, hash nepromijenjen (`b4afdc2c…1f59`) |
| Stanje paketa | 66 datoteka (60 prije + 6 novih), 892 897 B, direktoriji 0700 / datoteke 0600 (0 iznimaka) |
| B1 backup | nedirnut (nije korišten za pisanje); Borg arhivi nedirnuti (Borg nije pokretan) |

Liste vrijede samo za navedene dumpove; u arhiv ulaze liste, **ne** dumpovi (oni su u B1 arhivu).

## 2. Izvršenje (skripta `b5-1-borg.sh`)

Vlasnik je naknadno izričito odobrio da agent koristi pristupnu frazu spremljenu u `/opt/stacks/data/.env`. Skripta je pokrenuta s `BORG_PASSCOMMAND` koji iz `.env` čita **samo** liniju `BORG_PASSPHRASE` (`sed -n 's/^BORG_PASSPHRASE=//p'`): fraza nije ispisana, nije izvezena kao varijabla okoline, nije upisana u shell naredbe, skripte, logove ni dokumente (provjereno: 0 datoteka u B5 direktoriju, vraćenoj kopiji, rezultatima, `docs/` i radnom direktoriju sadrži frazu). Ostatak `.env` nije učitavan.

Način ručnog pokretanja (alternativa, privatni terminal, root):

```bash
bash /tmp/claude-0/-opt-stacks-data/620aaa91-5a04-418f-bd25-15f05daf2ede/scratchpad/b5-1-borg.sh
```

Skripta (bez tajni) koristi `BORG_PASSPHRASE`/`BORG_PASSCOMMAND` samo ako ih vlasnik već ima u svojoj ljusci, inače traži frazu skriveno (ne ispisuje se, ne zapisuje); provjerava oba izvorna manifesta i hash glavnog manifesta; potvrđuje ID repozitorija i da arhiv ne postoji; `borg create --compression zstd,3` samo nad direktorijem B5 (relativne putanje); `borg list`; `borg check -a`; **`borg check --verify-data -a` s eksplicitno zabilježenim izlaznim kodom**; `borg extract` u **novi** direktorij `/opt/stacks/data/backups/b5-restore-20261118T092458Z/` (izvan B1, B5 izvora i PGDATA); provjera oba manifesta u vraćenoj kopiji, `diff -r` s izvorom i broj datoteka. Rezultati (bez fraze) idu u `/opt/stacks/data/backups/b5-1-results-20261118T092458Z.txt`.

Bez `prune`, `delete`, `compact`, `repair`; ne mijenja B1 ni postojeće arhive; ne dira PostgreSQL, Docker ni Git.

## 3. Rezultati Borg koraka

| Korak | Izlazni kod | Rezultat |
|---|---|---|
| `borg create` | **0** | arhiv `postgres-b5-meta-20261118T092458Z`, fingerprint `aa0ca27b4aa8f3d3fb552a158a699cd35821104c890ad32fe502588716f90ed7`; 66 datoteka; original 852,58 kB, compressed 157,46 kB, deduplicated 94,30 kB; 0,14 s |
| `borg list` | **0** | 76 unosa = 66 datoteka + 10 direktorija; samo sadržaj B5 paketa (nijedna B1 datoteka) |
| `borg check -a` | **0** | bez grešaka |
| `borg check --verify-data -a` | **0** | bez grešaka (eksplicitno zabilježen izlazni kod) |
| `borg extract` | **0** | u novi direktorij `/opt/stacks/data/backups/b5-restore-20261118T092458Z/` (0700, izvan B1, B5 izvora i PGDATA) |
| Vraćeni glavni manifest (59) | 0 | **59/59 OK**; hash manifesta jednak izvoru (`b4afdc2c…1f59`) |
| Vraćeni manifest lista (5) | 0 | **5/5 OK** |

Dodatno: `diff -rq` izvor ↔ vraćena kopija: **0 razlika** (66 ↔ 66 datoteka). Arhiv sadrži 59 datoteka iz izvornog manifesta + sam `SHA256SUMS` + 6 novih u `b33-restore-lists/`. Nakon izvršenja: B1 backup nepromijenjen (157/157 OK, hash `602ff488…99703cb`), izvorni B5 manifest nepromijenjen, `postgis` i `immich-db` healthy bez restartova; nema `prune`/`delete`/`compact`/`repair`, Docker, PostgreSQL ni Git operacija; lokalni izvor i vraćena kopija **nisu obrisani**.

## 4. Preostalo i sigurnosne napomene

1. Off-site stanje u repozitoriju: B1 arhiv (dumpovi + globals), B2 arhiv, **B5 metapodaci + B3.3 liste** (ovaj arhiv); smoke arhiv iz doc 67. Još nije off-site: `template_postgis` sadržaj (nije izvezen).
2. **Pristupna fraza je sada u `/opt/stacks/data/.env`**, a ta datoteka je `0644` (čitljiva svim lokalnim korisnicima) i **učitava se kroz `env_file` u `docker-compose.yml`**. Pokrenuti kontejneri (`postgis`, `immich-db`) nemaju `BORG_*` varijable (provjereno), ali bi **sljedeće ponovno kreiranje `postgis` kontejnera** (`docker compose up -d` nakon promjene) ubacilo frazu u okolinu baze (vidljivo kroz `docker inspect`/procese u kontejneru). Preporuka prije bilo kakvog ponovnog kreiranja: premjestiti frazu u zasebnu `0600` datoteku izvan stacka (`BORG_PASSCOMMAND`) i ukloniti liniju iz `.env`, te `chmod 600 .env`. Ništa od toga nije izvršeno bez tvog odobrenja.
3. Fraza je ranije bila izložena u razgovoru; potvrditi rotaciju i offline kopiju ključa (doc 68 R4/R5, doc 70).
4. Brisanje lokalnih kopija (`b5-restore-…`, `b3-restore-test-…`) tek uz zasebno odobrenje.

**B5_1_OFFSITE_METADATA_BACKUP_PASS**
