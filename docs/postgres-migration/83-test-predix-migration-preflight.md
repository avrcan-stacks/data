# 83 — M1: Preflight migracije `test_predix` (`postgis` → `postgres`)

Datum: 2026-11-18. Isključivo read-only (`BEGIN READ ONLY … ROLLBACK`, `docker inspect`, `grep -l`). Bez promjena konfiguracije, migracije, restarta i Git operacija.
**Preporuka: `GO` uz uvjete iz §6 (G1 = potvrda vlasnika da `test_predix` nema korisnika).**

## 1. Aktivne konekcije (izvorni `postgis`)

| Provjera | Rezultat |
|---|---|
| Sesije na `test_predix` | **0** (nijedna, ni idle) |
| Sesije uloge `predix` (bilo koja baza) | 0 u trenutku provjere |
| Zaključavanja / prepared transakcije | 0 / 0 |
| Replikacijski slotovi, publikacije | nema |
| `connlimit` / ACL baze | -1 / NULL (zadani PUBLIC CONNECT; vlasnik `predix`) |

Kumulativna statistika (`pg_stat_database`, bez `stats_reset`): `test_predix` 391 502 commitova, 8 346 insertova, 798 updatea, 133 deleteova — gotovo sve su inicijalno punjenje i Django migracije; aktualno nema aktivnosti. `log_connections=off`, `log_statement=none`, pa se povijest klijenata ne može rekonstruirati iz logova.

## 2. Što koristi `test_predix` (konfiguracije, kontejneri, skripte)

- **Kontejneri (152):** nijedan nema `test_predix` u env/cmd/entrypointu. `predix-api`, `-celery-worker`, `-celery-beat` i ostali `predix-*` koriste `POSTGRES_HOST=postgis`, `POSTGRES_DB=predix` (ne `test_predix`).
- **Datoteke (`/opt/stacks`, bez backups/node_modules/.git):** jedini izvorni pogoci su u `/opt/stacks/qubit/predix.club` — `AGENTS.md`, `docs/ARCHITECTURE.md`: „**Django auto-creates `test_predix` for `manage.py test`**” (Django ime = `test_` + `DB NAME`); ostali pogoci u `tests/*.py` su imena testnih metoda (`test_predix_wallet_…`), ne baza. Nijedan compose/.env/skripta ne navodi `test_predix` kao endpoint.
- **Zaključak:** `test_predix` je vrlo vjerojatno **zaostala Django testna baza** (probni pokretanje `manage.py test --keepdb` protiv `postgis`), a ne baza koju koristi aplikacija. To je zaključak iz konfiguracije, ne dokaz — vidi G1.
- Ostale test_* baze u `postgis`: `test_finestar_erp_db`, `test_qubit_user`, `test_stay_platform_db`, `test_stay_platform_test_db`.

## 3. Pozadinski procesi, cron, automatski zadaci

- Host crontab: uzorita (mail sync), file2ban, dalekopro, barakags, stay.hr, traefik — **nijedan ne spominje predix ni `test_predix`**. `/etc/cron.d`, cron.daily, systemd timeri: bez predix/postgis zadataka.
- `pg_cron` ne postoji u `postgis` (`cron_ext=0`), nema `cron` sheme.
- `predix-celery-worker/-beat` rade nad bazom `predix` (env); nijedna konfiguracija ne upućuje na `test_predix`. Ne postoje WAL/slot/trigger mehanizmi koji bi pisali u nju (okidači su dio usporedbe, §4).
- Backup poslovi (B1, dok. 69/70) samo čitaju (`pg_dump`).

## 4. Usporedba produkcije s `test_predix_trial` (obnovljen iz B1, 08:07)

Izvedeno 11:43 CET:

| Usporedba | Rezultat |
|---|---|
| Struktura: 568 relacija (vlasnik, ACL), 325 constrainta, 391 indeks, 79 sekvenci (`last_value`), sheme, funkcije, okidači, ekstenzije | **identično** (diff prazan, 1463 retka) |
| Broj redaka, 98 tablica (561 redak) | **identično** |
| **Sadržaj redaka:** `md5(string_agg(row::text order by row::text))` za svih 98 tablica (`REPEATABLE READ`, read-only) | **identično, 98/98** |
| Veličina | 14 MB (izvor) |

**Sadržaj se nije promijenio nakon B1 backupa.** Ograničenje: dokazano za stanje *u 11:43*; ne isključuje izmjenu pa vraćanje, i vrijedi samo dok nitko ne piše — zato G3 ponavlja provjeru neposredno prije cutovera. Svaka migracija mora ponoviti usporedbu (hash skripta je u scratchpadu: `hash.sql`, `cmp.sql`).

## 5. Predloženi način migracije (izvornik se čuva, rollback moguć)

`test_predix` je 14 MB, bez ekstenzija, bez klijenata → postupak je jednostavan; svrha je i **uvježbati opći postupak** (dok. 77 val 1).

1. **Nova dump kopija** (nije obavezno ponovno koristiti B1): `pg_dump -Fc` s izvora, u `/opt/stacks/data/backups/m1-<ts>/`, uz SHA-256. Alternativa: B1 dump ako G3 pokaže jednakost (već dokazano, §4).
2. **Cilj:** `test_predix` u servisu `postgres` pod pravim imenom (B5 faza 1 bez izmjene imena + `predix` rola, koja već postoji). Postojeći `test_predix_trial` ostaje do kraja kao referentna kopija.
3. `pg_restore --exit-on-error`, B5 faza 2 (prazna za ovu bazu), usporedba kao u §4 (hashevi + struktura).
4. **Izvornik se NE dira:** `test_predix` u `postgis` ostaje netaknut i nepromijenjen (bez DROP, bez RENAME, bez REVOKE CONNECT) tijekom promatranog razdoblja; razmotriti samo `ALTER DATABASE … ALLOW_CONNECTIONS false` u zasebnoj odluci *nakon* validacije (reverzibilno).
5. **Aplikacije:** nema što preusmjeravati (nema klijenata). Ako G1 otkrije klijenta, njegov `HOST` mijenja se tek uz zasebno odobrenje i nakon pokusnog spoja (kao dok. 82).
6. **Rollback:** (a) nova baza `test_predix` u `postgres` → `DROP DATABASE` (uz izričito odobrenje; ništa ne ovisi o njoj); (b) izvornik je netaknut pa povrat nije potreban; (c) ako je privremeno blokiran CONNECT, vratiti `ALLOW_CONNECTIONS true`. Vrijeme rollbacka: sekunde.
7. Razdoblje promatranja (preporuka 7 dana) prije bilo kakvog brisanja izvornika — brisanje je izvan ovog plana.

Napomena o kapacitetu: disk 371 GB slobodno, potrebno < 100 MB.

## 6. GO / NO-GO uvjeti

**GO ako je ispunjeno sve:**

| # | Uvjet | Stanje |
|---|---|---|
| G1 | Vlasnik potvrđuje da `test_predix` nema aktivne korisnike (Django testna zaostavština; „test_*” ime nije dokaz, dok. 04) | **otvoreno** — traži izričitu potvrdu |
| G2 | 0 sesija na `test_predix` u trenutku starta (`pg_stat_activity`) i 0 u zadnjih ≥ 24 h (po mogućnosti uz privremeno `log_connections` — zahtijeva zasebno odobrenje, nije mijenjano) | 0 sesija sada ✔; povijest nepoznata |
| G3 | Neposredno prije: usporedba izvor ↔ dump/trial (struktura + hashevi 98 tablica) identična | ✔ u 11:43; ponoviti |
| G4 | `postgres` servis healthy, `data_checksums=on`, `cron.launch_active_jobs=off`, bez objavljenih portova | ✔ (dok. 80/82) |
| G5 | `postgis` i `immich-db` neizmijenjeni prije/poslije; nijedan restart | ✔ trenutno |
| G6 | Slobodan prostor ≥ 5× veličine baze; novi SHA-256 dump ili B1 manifest ispravan | ✔ (371 GB) |
| G7 | Cilj `test_predix` ne postoji u `postgres` (potvrda prije `CREATE`) | ✔ (postoji samo `test_predix_trial`) |
| G8 | Odobren redoslijed i rollback (§5), izričit GO vlasnika za izvršenje | otvoreno |

**NO-GO ako:** pronađena aktivna sesija/klijent ili cron/worker koji piše; razlika u hash/struktura usporedbi; `postgres` nije healthy; potrebno promijeniti HBA/hostname/restartati `postgis` ili `immich-db`; ili uvjet G1 nije potvrđen.

## 7. Što nije napravljeno

Bez migracije, bez promjene konfiguracije/hostnameova/HBA, bez restarta, bez brisanja i Git operacija. Izvor korišten samo čitanjem. Nijedna tajna nije ispisana.

**Oznaka:** `M1_PREFLIGHT_COMPLETE — CONDITIONAL_GO (G1, G8 OPEN) — STOPPED`
