# 86 — Uzorita legacy decommission

Datum: 2026-11-18. Odluka vlasnika: stara (legacy) Uzorita aplikacija i njezina baza `postgres` na servisu `postgis` više se ne koriste i uklanjaju se. **Stay.hr ostaje**; hotel Uzorita nastavlja kao tenant `uzorita` u Stayu (domene `booking.uzorita.hr`, `uzorita-sibenik.stay.hr`, Channex, WhatsApp).

Plan: `docs/postgres-migration` faze 0–5. Ovaj dokument bilježi fazu 0 (verifikacija) i fazu 1 (backup). Faze 2–5 nisu izvršene.

## Faza 0 — verifikacija (read-only)

| Provjera | Rezultat |
|---|---|
| Stay neovisan o legacy | PASS: alias `uzorita_legacy` koristi samo `apps/legacy_import`; `UZORITA_DB_*` postavljen u stay_django, stay_celery_worker/beat, stay_web_booking; nijedna Stay konekcija na bazu `postgres` u trenutku provjere |
| `validate_uzorita_migration` | FAIL (zastario): Uzorita 485 vs Stay 923 rezervacija, 503 vs 1855 gostiju; Stay je nakon uvoza nastavio živjeti. Ne dokazuje gubitak podataka |
| Legacy rezervacije u Stayu | Po `external_id` 72 "nedostaje", ali po `legacy_id`/`booking_code` **svih 72 postoji** (Channex sync koristi `channex:<uuid>` kao `external_id`). Jedina buduća (legacy 121, Booking 6850534470, 2026-12-28 → 2027-01-09) = Stay rezervacija 91, isti datumi i iznos 684,96 EUR |
| Konekcije na `postgres` | samo pg_cron launcher, admin `psql` i 192.168.16.6 (`tailscale-booking-browser`, idle) |
| `pg_cron` | `cron.database_name=postgres`, ali ekstenzija je instalirana samo u `qubit_user`; u `postgres` nema `cron.job`. Bazu `postgres` **ne brisati** (admin baza) |
| Legacy promet | `rooms.uzorita.hr` bez prometa od 2026-08-11; zadnja promjena legacy rezervacije 2026-07-19; zadnji dolazni e-mail 2026-10-26 |
| Legacy kontejneri | uzorita-celery-worker/beat/booking-browser, uzorita-frontend, uzorita-media, tailscale-booking-browser (rade); uzorita-django (ugašen). Host cron `*/2 * * * *` `fetch_booking_emails` (log pokazuje grešku paddle-ocr-fastapi) |

Zaključak faze 0: **SAFE TO STOP LEGACY — YES.**

## Faza 1 — završni backup legacy baze

Izvor: servis `postgis`, baza `postgres` (PostgreSQL 16.13). Legacy aplikacija: `/opt/stacks/uzorita/rooms/code/backend`.

Naredba (zapisano s hosta, bez promjena u bazi):

```bash
umask 077
docker exec postgis pg_dump -U postgres -d postgres -Fc > backups/postgres_uzorita_legacy_20261118T161237Z.dump
```

| Stavka | Vrijednost |
|---|---|
| Datoteka | `/opt/stacks/data/backups/postgres_uzorita_legacy_20261118T161237Z.dump` |
| Veličina | 26 096 029 B (≈ 24,9 MiB) |
| Dozvole | `0600 root:root` |
| SHA-256 | `b04e43e7d7a8e4cb34d0b0fc4188862d548ad6c567ba9ce74ce9ab516c102044` |
| Checksum datoteka | `postgres_uzorita_legacy_20261118T161237Z.dump.sha256` (`0600`) |
| `sha256sum -c` | **OK** |
| `pg_restore --list` | izlazni kod 0; format CUSTOM, gzip, dump version 1.15-0, TOC entries 332; stvoren 2026-11-18 17:12:37 CET |

Napomena o direktoriju `backups/`: ostao je `0755 root:root` (nije mijenjan, jer ga koriste drugi postupci/mountovi). Sadržaj dumpa zaštićen je dozvolom `0600` datoteke. Ako se želi stroža zaštita, zasebna odluka: `chmod 0700` ili podkatalog.

### Referentno stanje za obnovu (izvor u trenutku dumpa)

| Metrika | Vrijednost |
|---|---|
| Tablice u shemi `public` | 33 |
| Sve korisničke tablice | 69 (`public` 33, `tiger` 34, `topology` 2) |
| Aplikacijske tablice po prefiksu (public) | reception 10, communications 6, auth 6, django 4 |
| `reception_reservation` | 485 redaka (zadnji `updated_at` 2026-07-19 19:50 +02) |
| `reception_reservationunit` | 548 redaka |
| Ekstenzije u arhivi | fuzzystrmatch, postgis, postgis_tiger_geocoder, postgis_topology (+ plpgsql i sl.; ukupno 8 EXTENSION unosa u TOC-u) |
| TOC | TABLE 106, TABLE DATA 39, SEQUENCE 63, INDEX 52 |

Napomena: dump uključuje i `tiger`/`topology` sheme te `spatial_ref_sys`, pa vraćanje zahtijeva PostGIS image (`postgis-local:16-bookworm-postgis3-…`). Rola `stay_uzorita_ro` nije dio dumpa (role su globalne); za nju vrijedi `pg_dumpall --globals-only` iz B1 arhive.

### Obnova (referenca, nije izvršena)

Obnoviti u novu, praznu bazu na PostGIS imageu (ne u `postgres` standardnog clustera):

```bash
docker exec -i <test-postgis> pg_restore -U postgres -d <nova_baza> --no-owner < postgres_uzorita_legacy_20261118T161237Z.dump
```

## Offsite (Borg) — samo plan, NIJE izvršeno

Postojeća konfiguracija (doc 74/75): repozitorij `ssh://storagebox/./backups/postgres/repository`, arhivi se stvaraju skriptom po uzoru na `b5-1-borg.sh`.

Prijedlog koraka (zahtijeva zasebno odobrenje vlasnika):
1. Pripremiti direktorij s dumpom i `.sha256` datotekom (relativne putanje), `0700`.
2. `borg create --compression zstd,3 ::postgres-uzorita-legacy-20261118T161237Z <dir>`; zatim `borg list`, `borg check -a` i `borg check --verify-data -a`.
3. `borg extract` u novi direktorij izvan `backups/` ugrađenih putanja, `sha256sum -c`, `pg_restore --list`.
4. Prije toga razriješiti otvoreni nalaz iz doc 74/75: pristupna fraza je u `.env` (`0644`, uključen kroz `env_file`); preporuka je premjestiti u zasebnu `0600` datoteku (`BORG_PASSCOMMAND`) i `chmod 600 .env`.
5. Ne brisati lokalni dump dok offsite verifikacija ne prođe.

## Faza 2 — dokumentacija (izvršeno 2026-11-18)

Odobreno samo ažuriranje dokumentacije; nije mijenjan kod, `.env`, baza, Docker ni Git. Dodane su dated bilješke „Ažuriranje 2026-11-18” (povijesni sadržaj nije prepisivan) u:

| Dokument | Što je ažurirano |
|---|---|
| 77 | zaglavna bilješka; sažetak odluke (gate D 6 → 4); §3.2 (Uzorita razdvojena u 4 sloja, predix prekrižen); §5 točke 1–2; valovi (korak 1 `test_predix` ukinut, gate D 4 baze); neriješene odluke |
| 03 | bilješka na vrhu (postgres/Uzorita, predix, gate D = 4); zastarjela napomena o prijenosu `postgres` baze |
| 06 | R08 preoblikovan (nije zatvoren; 4 preostale stavke) |
| 04 | bilješka na vrhu; val D (bez `predix`); val E (bez `postgres`/Uzorita); napomena o Uzorita targetu |
| 57 | bilješka na vrhu: legacy objekti postoje, nije očišćeno; popis gatea D |
| 58 | zaključak §4 i otvorena stavka 4 (gate D = 4 baze) |
| 72 | red `postgres` (rola `stay_uzorita_ro`, GRANT/ACL ostaje do faze 5) |

`01-inventory.md` nije mijenjan (povijesni snimak). Dokumenti 77/03/57 u tijelu još sadrže stare retke o `predix`/`test_predix`/Uzoriti kao povijesni zapis; vrijedi bilješka na vrhu.

### Razdvajanje pojmova (vrijedi u svim dokumentima)

1. **Legacy Uzorita aplikacija i kontejneri**: `/opt/stacks/uzorita/rooms/code/backend`, `uzorita-celery-*`, `uzorita-frontend`, `uzorita-media`, `tailscale-booking-browser`, host cron `fetch_booking_emails`. Rade; gase se u fazi 4.
2. **Legacy aplikacijski objekti u bazi `postgres` na `postgis`**: 33 `public` tablice, `tiger`, `topology`, ekstenzije. **Postoje, NIJE očišćeno**; dump postoji (faza 1). Čiste se u fazi 5. Sama baza `postgres` ostaje (administrativna).
3. **Produkcijski tenant `uzorita` u Stay.hr** (`stay_platform_db`, domene `booking.uzorita.hr` i `uzorita-sibenik.stay.hr`, Channex, WhatsApp): **ostaje aktivan**, nije legacy.
4. **Preostala veza `UZORITA_DB_*`**: postavljena u stay_django, stay_celery_worker, stay_celery_beat i stay_web_booking (host `postgis`, baza `postgres`, rola `stay_uzorita_ro`); koristi je samo alias `uzorita_legacy` za jednokratni uvoz. Uklanja se u fazi 3; rola u fazi 5.

### Gate D prema stvarnom inventaru (2026-11-18)

Provjereno `pg_extension` po bazama na `postgis`. PostGIS imaju: farma_db, finestar_erp_db, fiskal, immich (stara zaštićena kopija), minidepo, mozzart_db, postgres, stay_platform_test_db, superclean_db, test_finestar_erp_db, test_stay_platform_test_db (+ `template_postgis`). Gate D (baze koje čekaju odluku o PostGIS-u prije selidbe): **finestar_erp_db, fiskal, mozzart_db, superclean_db = 4 baze**. `predix`/`test_predix` ne postoje u `pg_database` (dok. 85). `postgres` nije u gateu D jer se Uzorita gasi, a ne seli. Ispravak: raniji plan u ovom dokumentu navodio je 5 baza s `predix`; ispravno je 4.

## Faza 3 — Stay.hr: uklonjena veza `UZORITA_DB_*` (izvršeno 2026-11-18, PASS)

Projekt `/opt/stacks/stay.hr`. Varijable nisu bile u `docker-compose.yml`, nego samo u produkcijskom `.env` (ulaze preko `env_file`).

| Korak | Rezultat |
|---|---|
| Backup `.env` | `/root/stay-env-backups/stay.hr.env.20261118T162353Z.bak`, `0600`, direktorij `0700`, izvan Git repozitorija; SHA-256 jednak izvornom `.env` |
| Izmjena `.env` | uklonjeno točno 5 redaka: `UZORITA_DB_NAME`, `_USER`, `_PASSWORD`, `_HOST`, `_PORT` (`sed` po imenu, ne prepisivanje datoteke); sve ostale vrijednosti identične (`diff`), prava `0644 root:root` nepromijenjena |
| Ostale `UZORITA_*` varijable | nedirnute (10 u svakom kontejneru: `UZORITA_CONNECTOR_ENABLED`, `_SOURCE_MODE`, `_DEFAULT_TENANT_SLUG`, `_DRY_RUN_DEFAULT`, `UZORITA_EVISITOR_*`) |
| `.env.example` | uklonjeni samo `UZORITA_DB_*` primjeri (naslov bloka preformuliran u „eVisitor import (inactive)”) |
| `docker compose config -q` | OK |
| Recreate | `up -d --no-deps --no-build --force-recreate` redom `celery-worker`, `celery-beat`, `web-booking`, `django`. `web-reception`, `web-quede`, `postgis` i legacy Uzorita kontejneri nisu dirani (isti uptime) |
| Stanje servisa | stay_django healthy; stay_celery_worker, stay_celery_beat, stay_web_booking Up |
| `UZORITA_DB_*` u kontejnerima | 0 u sva 4 (`printenv`) |
| Django | `manage.py check`: no issues; `DATABASES = ['default']` (`stay_platform_db` @ `postgis`); `migrate --check`: nema neprimijenjenih migracija |
| Konekcije na `postgis` | Stay ima samo `stay_platform_db` (6 veza); nijedna prema bazi `postgres` |
| HTTP | `booking.uzorita.hr/` 200, `/admin/login/` 200, `/admin/` 302; `uzorita-sibenik.stay.hr/` 200 (isto kao prije promjene) |
| Logovi (3 min nakon starta) | 0 error-like redaka u sva 4 servisa; celery worker „ready”, beat šalje zadatke |
| Konfiguracija tenanta `uzorita` | `IntegrationConfig` channex (aktivan), evisitor (aktivan), whatsapp (neaktivan, kao prije) i domene `booking.uzorita.hr`, `uzorita-sibenik.stay.hr`: **identično prije i poslije** (ID, aktivnost, `updated_at`) |

Napomene:
- `stay_django` ima u entrypointu `migrate --noinput` (jedini servis koji migrira). Uz prazan plan migracija to je bio no-op; nijedna migracija nije izvršena.
- `booking.uzorita.hr` se ne razrješuje s ovog hosta; HTTP provjere rađene su s `--resolve booking.uzorita.hr:443:127.0.0.1` prema lokalnom Traefiku (isti način prije i poslije).
- `apps/legacy_import` i management naredbe nisu mijenjane ni izvršavane; `settings/base.py` nije mijenjan (alias `uzorita_legacy` ne nastaje bez `UZORITA_DB_NAME`).
- **Povrat** (nije bio potreban): `cp -p` backupa preko `.env` pa isti recreate četiri servisa.

## Faza 4 — kontrolirano zaustavljanje legacy Uzorite (izvršeno 2026-11-18, PASS)

Samo `docker stop` i deaktivacija jednog cron zadatka. Ništa nije obrisano (kontejneri, slike, mreže i volumeni ostaju), nije korišten `docker compose down`; baze, uloge, Stay kod/konfiguracija, Traefik i Cloudflare nisu dirani; bez Git operacija.

### Cron
- Zadatak: `*/2 * * * * cd /opt/stacks/uzorita/rooms/code/backend && docker compose run --rm django sh -lc "… manage.py fetch_booking_emails --limit 50 --mark-seen" >> /var/log/uzorita-mail-sync.log 2>&1` (root crontab).
- Backup crontaba: `/root/crontab-backups/root-crontab.20261118T162713Z.bak` (`0600`, direktorij `0700`).
- Deaktivirano **zakomentiranjem** jedne linije (prefiks `#DISABLED-2026-11-18 (Uzorita legacy decommission, docs/postgres-migration/86)`). Preostalih 5 cron zadataka (file2ban, dalekopro, barakags, stay.hr SSE observe, traefik parkschloss) identični i aktivni. Aktivnih `fetch_booking_emails` linija: 0; nema `*-django-run-*` kontejnera u tijeku. Usputni učinak: cron je svake 2 min dizao ovisnost `paddle-ocr-fastapi` (padala s izlazom 132); to je prestalo.

### Zaustavljeno (redom, `docker stop -t 30`)
| Kontejner | Compose projekt | Izlaz |
|---|---|---|
| uzorita-celery-beat | backend | 137 (SIGKILL nakon 30 s grace, uobičajeno za celery) |
| uzorita-celery-worker | backend | 137 (isto) |
| uzorita-celery-booking-browser | backend | 0 |
| uzorita-frontend | frontend | 0 |
| uzorita-media | frontend | 0 |
| tailscale-booking-browser | backend | 0 (zadnji: `uzorita-celery-booking-browser` dijeli njegov network namespace) |

Restart policy je `unless-stopped`, pa se ručno zaustavljeni kontejneri ne dižu sami (ni nakon restarta Dockera). Ostali kontejneri istog legacy Compose projekta `backend` (nisu u popisu za stop, evidentirano): `uzorita-django` (već `Exited (137)` 5 mj.) i `paddle-ocr-fastapi` (`Exited (132)`, zadnji pokušaj od crona). Zaseban kontejner `paddleocr` (Up) nije dio projekta `backend` i nije dirnut.

### Provjere nakon zaustavljanja
| Provjera | Rezultat |
|---|---|
| Legacy kontejneri | svih 6 `Exited`; broj pokrenutih kontejnera 131 → 125 (točno 6 manje) |
| Stay servisi | django (healthy), celery-worker, celery-beat, web-booking, web-reception, quede Up; 0 error-like redaka u logovima Stay servisa |
| `booking.uzorita.hr` (`--resolve` → lokalni Traefik) | `/` 200, `/admin/login/` 200 |
| `uzorita-sibenik.stay.hr/` | 200 |
| `rooms.uzorita.hr/` (legacy host) | 404 (više nema backenda; ranije bez prometa od 2026-08-11) |
| Sesije prema bazi `postgres` na `postgis` | 0 udaljenih (prije: 1, 192.168.16.6 = tailscale-booking-browser); ostaju samo lokalne (pg_cron launcher i admin) |
| Ostali projekti | nepromijenjeni (razlika samo gore navedenih 6 kontejnera) |

### Plan povratka (ako zatreba)
1. Vratiti cron: `cp /root/crontab-backups/root-crontab.20261118T162713Z.bak` → `crontab <datoteka>` (ili ukloniti prefiks `#DISABLED-…` s jedne linije).
2. Pokrenuti kontejnere obrnutim redom, bez recreatea: `docker start tailscale-booking-browser` (pričekati healthy), zatim `uzorita-celery-booking-browser`, `uzorita-celery-worker`, `uzorita-celery-beat`, `uzorita-media`, `uzorita-frontend`.
3. Provjeriti `docker ps`, `https://rooms.uzorita.hr/` i da se sesija 192.168.16.6 vratila na bazu `postgres`.
4. Stay se ne vraća: `UZORITA_DB_*` nije potreban za rad Staya; vraća se samo ako se izričito želi ponovno pokrenuti `migrate_uzorita_legacy` (backup `.env`: `/root/stay-env-backups/…`).
5. Podaci: legacy baza `postgres` nije dirana; dump iz faze 1 je rezerva.

Preporučeno razdoblje promatranja prije faze 5: nekoliko dana (npr. 7), uz kontrolu `docker ps -a`, Stay logova i pg_stat_activity.

## Javni DNS/HTTPS `booking.uzorita.hr` (read-only provjera, 2026-11-18)

Provjera nakon faze 4; ništa nije mijenjano.

| Provjera | Rezultat |
|---|---|
| Javni DNS (1.1.1.1, 8.8.8.8) `booking.uzorita.hr` | **NXDOMAIN** (nema A/AAAA/CNAME) |
| Cijela domena `uzorita.hr` (`uzorita.hr`, `rooms.uzorita.hr`, `www.uzorita.hr`) | **NXDOMAIN**; `.hr` registar (NSEC3 dokaz iz `dig +trace`) nema delegaciju → domena nije delegirana (istekla/uklonjena/suspendirana; uzrok se iz DNS-a ne vidi) |
| `uzorita-sibenik.stay.hr` | razrješuje se preko Cloudflarea (A 104.21.12.227, 172.67.196.136; AAAA); HTTPS 200; certifikat Google Trust Services, vrijedi do 2027-01-31 |
| Traefik cert za `booking.uzorita.hr` | Let's Encrypt R12, **istekao 2026-05-16** (nije obnovljen) |
| Promet Traefik routera `stay-booking-uzorita`/`stay-uzorita-admin` | svibanj 1 556, lipanj 5 351, srpanj 11 878, **kolovoz 187, rujan 0, listopad 0**; 8 u studenom = vlastite provjere 2026-11-18 (`--resolve` na lokalni Traefik) |
| Promet `stay-booking-uzorita-sibenik` | kolovoz 10 705, rujan 8 287, listopad 10 140, studeni 6 355 (nastavlja normalno) |

Zaključci:
1. HTTP 200 za `booking.uzorita.hr` iz faza 3/4 vrijedi **samo** za lokalni Traefik (`--resolve`); javno ta adresa ne postoji barem od početka kolovoza 2026., neovisno o ovom gašenju (promet je stao prije faza 3–4).
2. Stvarni javni kanal Uzorita tenanta u Stayu je `uzorita-sibenik.stay.hr`, i on radi.
3. Isti uzrok (domena `uzorita.hr` bez delegacije) objašnjava da legacy `rooms.uzorita.hr` nije imao promet od 2026-08-11 — dodatni dokaz da je legacy aplikacija već bila nedostupna korisnicima.
4. Odluka za vlasnika, izvan ovog gašenja: je li `uzorita.hr` namjerno pušten (tada ukloniti tenant domenu `booking.uzorita.hr` i Traefik pravila u zasebnom odobrenom koraku) ili ga treba obnoviti kod registra (tada i certifikat). Ništa od toga nije izvršeno.
5. Faza 5 ne ovisi o ovom nalazu.

## Čišćenje domene `uzorita.hr` — PLAN (pripremljeno 2026-11-18, **NIJE primijenjeno**)

Odluka vlasnika: `uzorita.hr` je namjerno napuštena. **Zadržati:** tenant `uzorita` u Stay.hr, `uzorita-sibenik.stay.hr`, sve rezervacije, goste i integracije. **Ukloniti reference na:** `booking.uzorita.hr` i `rooms.uzorita.hr`. Ništa nije primijenjeno: nema izmjena na produkciji, u bazama, Dockeru, Cloudflareu, Traefiku ni Gitu. Pripremljene datoteke i diffovi su u scratchpadu `/tmp/claude-0/-opt-stacks-data/a9eb1949-0250-4ef0-961c-348c7bee9d9c/scratchpad/domain-cleanup/` (`a/` izvornik, `b/` predloženo, `*.diff`, `tenantdomain-delete.sql.NOT_EXECUTED`).

### Pronađene reference

| Gdje | Što | Predložena radnja |
|---|---|---|
| `stay.hr/docker-compose.yml` | router `stay-uzorita-admin` (Host `booking.uzorita.hr`, admin/static/media → `stay-django`, linije 60–66 s komentarom) i `stay-booking-uzorita` (linije 160–165) | ukloniti (diff `stay-docker-compose.yml.diff`; −13 linija) |
| `stay.hr/.env` (linije 5–6) | `DJANGO_ALLOWED_HOSTS` sadrži `booking.uzorita.hr`; `DJANGO_CSRF_TRUSTED_ORIGINS` sadrži `https://booking.uzorita.hr` | ukloniti samo ta dva zapisa (diff `stay-env-lines5-6.txt.diff`; ostali dijelovi `.env` ne diraju se; kao u fazi 3: backup 0600, `sed` samo ciljanih redaka) |
| Stay DB `tenants_tenantdomain` | id 7, `booking.uzorita.hr`, `custom_domain`, `is_primary=false`, `is_verified=true`, tenant 2, property 4 (nema FK ovisnika) | obrisati samo taj redak (`tenantdomain-delete.sql.NOT_EXECUTED`, u transakciji; ili Django admin) |
| `stay.hr/backend/apps/tenants/management/commands/rollout_uzorita_domains.py` | jednokratna naredba koja bi ponovno stvorila `booking.uzorita.hr` | ukloniti blok `legacy_domain` (diff `rollout_uzorita_domains.py.diff`; `py_compile` OK); kod ide kroz zasebni Stay commit/deploy |
| Legacy `uzorita/rooms/code/backend/docker-compose.yml` | labeli `rooms-backend`, `rooms-booking-vnc`, `rooms-booking-vnc-ws` + middlewarei/servis (linije 44–49, 128–145) | **opcionalno**: ukloniti (diff). Kontejneri su zaustavljeni, a labeli žive u već kreiranim kontejnerima, pa izmjena compose datoteke ne mijenja stanje dok se ne kreira novi kontejner |
| Legacy `uzorita/rooms/code/frontend/docker-compose.yml` | `rooms-frontend`, `rooms-media` (linije 11–16, 25, 30–35) | **opcionalno**: kao gore (diff) |
| `traefik/dynamic/rooms-uzorita-hr.yml` | samo 2 komentara, bez pravila | može se obrisati (nema učinka; diff = prazna datoteka); **ne dirati** `acme.json` |
| Cloudflare | nije dirano; zapisi za `uzorita.hr` ne postoje (domena nije delegirana) | bez radnje |

Napomena: Traefik čita labele samo pokrenutih kontejnera, pa su `rooms-*` routeri već neaktivni (kontejneri zaustavljeni u fazi 4). Izmjena legacy compose datoteka je kozmetika i dobro je ostaviti ih nepromijenjenima dok traje razdoblje za povrat (docs faza 4); `stay-*` routeri za `booking.uzorita.hr` su aktivni i svaki pokušaj ACME DNS-01 za domenu bez delegacije ne može uspjeti (certifikat istekao 2026-05-16; `acme.json` još ima 2 reference).

### Ostale ovisnosti o domeni `uzorita.hr` (NE mijenjaju se ovim planom; za odluku vlasnika)

| Ovisnost | Stanje | Utjecaj |
|---|---|---|
| E-mail sandučići `room_reservations@uzorita.hr` i `booking@uzorita.hr` (DMS `mailserver`, DKIM ključ `uzorita.hr`) | postoje; zadnja pošta u `room_reservations` 2026-10-26, u `booking` 2026-07-31; `mailserver/docs/domains.md`: `mail.uzorita.hr` „temporarily disabled” od 2026-08-02 (LE DNS-01 NXDOMAIN) | bez MX zapisa novi vanjski e-mail ne stiže; odlazna pošta s adrese @uzorita.hr pada na SPF/DKIM/DMARC |
| Stay `tenants_tenantreceptionsettings` (tenant 2): `guest_contact_email = room_reservations@uzorita.hr`, `guest_imap_enabled = true` | aktivno | odluka: preseliti kontakt/IMAP na adresu na aktivnoj domeni (npr. `mail.finestar.hr` sandučić) — **izvan ovog plana** |
| Stay `auth_user` (1 korisnik s e-mailom @uzorita.hr) | postoji | provjeriti ručno prije eventualne promjene |
| Stay kod/test/fixture: `backend/apps/tenants/smtp.py` (komentar), `integrations/channex/demo_property.py` (`room_reservations@uzorita.hr`, `www.uzorita.hr`), `communications/guest_compose.py:845` (docstring), više testova | samo primjeri/komentari/demo | bez funkcionalnog utjecaja; ne mijenjati u ovom koraku |
| Povijesni sadržaj u Stay bazi (poruke gostiju, Channex poruke, WhatsApp, nacrti) koji spominje `uzorita.hr` | 135/105/79/40/37 redaka itd.; zadnji linkovi `booking.uzorita.hr` poslani u 07–08/2026, ne i kasnije | povijesni zapis, ne mijenjati |
| Dokumentacija u `stay.hr/docs`, `.cursor/`, `uzorita/rooms/code/docs`, `uzorita_flutter/AGENTS.md` | opisna | ne mijenjati u ovom koraku |
| `uzorita/rooms/.env` (`DJANGO_CSRF_TRUSTED_ORIGINS`, `MAILBOX_EMAIL`, `SMTP_USER`) | legacy, kontejneri zaustavljeni | bez radnje |

### Utjecaj na `uzorita-sibenik.stay.hr` — potvrda
1. Labeli `stay-booking-uzorita-sibenik` (6 linija) su **identični** prije/poslije (`diff`).
2. Pravilo `Host(`uzorita-sibenik.stay.hr`)` ne sadrži ništa od uklonjenog; `stay-booking-tenant` (`*.stay.hr`) i `stay-booking-apex` nisu dirani.
3. `DJANGO_ALLOWED_HOSTS` ima `.stay.hr`; `DJANGO_CSRF_TRUSTED_ORIGINS` zadržava `https://uzorita-sibenik.stay.hr`.
4. `tenants_tenantdomain`: briše se samo id 7 (`is_primary=false`); primarna domena id 10 (`uzorita-sibenik.stay.hr`, `stay_subdomain`) ostaje; nema FK ovisnika.
5. `docker compose config -q` na predloženoj Stay compose datoteci: OK; preostali routeri: `django` → stay-admin, stay-api; `web-booking` → stay-booking-apex, stay-booking-tenant, stay-booking-uzorita-sibenik; `web-reception` → stay-reception.
6. Učinak na dostupnost pri primjeni: promjena labela traži recreate `django` i `web-booking` (kratki prekid i za sibenik); isti postupak kao u fazi 3 (`--no-deps --no-build --force-recreate`, redom `celery-worker`, `celery-beat`, `web-booking`, `django`, uz provjeru nakon svakog).

### Predloženi redoslijed primjene (nakon odobrenja)
1. Backup: `docker-compose.yml` i `.env` (0600, izvan Gita) + zapis retka `tenants_tenantdomain` id 7 (vrijednosti ispod).
2. Primijeniti compose + `.env` izmjene → `docker compose config -q` → recreate `web-booking`, pa `django` (`--no-deps --no-build`).
3. Provjera: `uzorita-sibenik.stay.hr` 200, `manage.py check`, logovi, `docker compose ps`; da routeri `stay-uzorita-admin`/`stay-booking-uzorita` više ne postoje u Traefik API-ju/logu.
4. Obrisati redak `tenants_tenantdomain` id 7 (u transakciji, provjera da je id 10 i dalje primarna).
5. Zasebno: Stay kod (`rollout_uzorita_domains.py`) kroz commit/deploy; po želji legacy compose labeli i prazna Traefik dynamic datoteka.
6. Dopuniti ovaj dokument rezultatom.

### Plan povratka
- Compose/`.env`: vratiti iz backupa i ponoviti recreate `web-booking`, `django`.
- Redak domene: `INSERT INTO tenants_tenantdomain (id, domain, domain_type, is_primary, is_verified, created_at, updated_at, tenant_id, property_id) VALUES (7, 'booking.uzorita.hr', 'custom_domain', false, true, '2026-05-23 12:06:09.878458+02', '2026-05-24 10:09:02.884042+02', 2, 4);`
- Povrat nije koristan dok domena `uzorita.hr` nije ponovno delegirana (javni DNS = NXDOMAIN).

## E-mail hotela Uzorita — odluka i PLAN (pripremljeno 2026-11-18, **NIJE primijenjeno**)

**Prije uklanjanja `booking.uzorita.hr` iz Stay-a treba preseliti e-mail tenanta.** Odluka vlasnika: nova adresa **`rezervacije@uzorita-sibenik.stay.hr`** (poddomena umjesto `room_reservations@uzorita.hr`).

### Činjenice (read-only provjere)
| Stavka | Stanje |
|---|---|
| Tenant 2 (`uzorita`), `tenants_tenantreceptionsettings` | `guest_contact_email=room_reservations@uzorita.hr`, `guest_imap_enabled=true`, `guest_imap_last_uid=1128`, `guest_imap_uidvalidity=1775254578`, SMTP lozinka postavljena (šifrirano) |
| Tenant 8 (`channex`) | `channex@stay.hr` (precedent: adresa na `stay.hr`) |
| Odlazna pošta | SMTP preko `mail.stay.hr:587` (`STAY_TENANT_SMTP_HOST` default); zadnjih 60 dana 45 poslano, 8 `send_failed` (bez razloga u zapisu); cert mailservera pokriva `mail.stay.hr` |
| IMAP poll | procesno isključen (`GUEST_IMAP_CELERY_POLL_ENABLED` nije postavljen, default False); nijedna dolazna poruka kanala `email` u zadnja 4 mjeseca; odgovori gostiju s Bookinga dolaze preko Channexa (kanal `booking`) |
| Javni DNS | `stay.hr`: DKIM `mail._domainkey` i DMARC `p=quarantine; adkim=s; aspf=s` postoje, **MX i SPF ne postoje**; `uzorita-sibenik.stay.hr`: nema MX, SPF ni DKIM (A/AAAA preko Cloudflarea) |
| DMS | `SPOOF_PROTECTION=1`, `ENABLE_OPENDKIM=1`, `ENABLE_SRS=1`; DKIM `SigningTable` ima samo `*@stay.hr` → poddomena treba vlastiti ključ jer je poravnanje strogo (`adkim=s`) |
| Stari sandučići `room_reservations@uzorita.hr`, `booking@uzorita.hr` | postoje u DMS-u, pošta sačuvana; **ne brisati** |

### Koraci (svaki uz zasebno odobrenje; DNS = Cloudflare, mailserver = produkcija)
1. **DMS sandučić:** `cd /opt/stacks/mailserver && ./scripts/mail.sh email add rezervacije@uzorita-sibenik.stay.hr '<jaka lozinka>'` (lozinku generirati, ne ispisivati u logove); provjeriti da je domena u `/etc/postfix/vhost` (`docs/domain-onboarding.md` §3).
2. **DKIM:** `./scripts/mail.sh config dkim domain 'uzorita-sibenik.stay.hr'` → ključ u `docker-data/dms/config/opendkim/keys/uzorita-sibenik.stay.hr/mail.txt`, unosi u `KeyTable`/`SigningTable`. Prema docs/domain-onboarding.md primjena traži `docker compose up -d --force-recreate mailserver` (**kratak prekid cijelog mailservera za sve domene**): prethodno backup `docker-data/dms/config`, termin izvan špice, ili probati samo restart `opendkim`.
3. **Cloudflare DNS (zona `stay.hr`)** — novi zapisi, postojeći A/AAAA za poddomenu se ne diraju:
   - `TXT mail._domainkey.uzorita-sibenik.stay.hr` = vrijednost iz `mail.txt`;
   - `TXT uzorita-sibenik.stay.hr` = `v=spf1 mx a:mail.stay.hr ~all` (kasnije `-all`);
   - `MX uzorita-sibenik.stay.hr → mail.stay.hr` prio 10 (samo ako se želi primati pošta; sam MX ne mijenja A zapise web stranice);
   - DMARC nasljeđuje `_dmarc.stay.hr`; po želji eksplicitan `_dmarc.uzorita-sibenik.stay.hr`.
4. **Provjera slanja prije prebacivanja:** testna poruka s novog sandučića na vanjsku adresu pod nadzorom vlasnika; u zaglavljima `dkim=pass`, `spf=pass`, `dmarc=pass`.
5. **Stay postavke tenanta** (Django admin `TenantReceptionSettings` ili ORM, jedna transakcija; lozinka ide kroz `set_guest_smtp_password`, šifrirano): `guest_contact_email=rezervacije@uzorita-sibenik.stay.hr` + nova SMTP lozinka. IMAP kursor: stari sandučić nema veze s novim, pa za novi (prazan) sandučić postaviti `guest_imap_last_uid=0` i `guest_imap_uidvalidity=NULL` **ili** `guest_imap_enabled=false` dok se poll ne uključi. Stare vrijednosti za povrat: `1128` / `1775254578`. Poll se ne uključuje u ovom koraku (checklist u `stay.hr/docs/operations/guest-messages-channels.md`).
6. **Izvan Stay-a (ručno, vlasnik):** promijeniti kontakt e-mail objekta u Booking.com extranetu i u Channex svojstvu (stara adresa više ne prima poštu; vrlo vjerojatno je to razlog da dolazne e-mail poruke gostiju ne stižu od kolovoza — **nije potvrđeno**).
7. **Provjera nakon prebacivanja:** novi odlazni gostinjski e-mail (From = nova adresa) stiže i prolazi SPF/DKIM/DMARC; `communications_guestoutboundmessage.status='sent'`; `manage.py check`; bez novih `send_failed`.
8. Tek nakon toga: primijeniti čišćenje domene (prethodni odjeljak „Čišćenje domene `uzorita.hr`”).

### Povrat
- Stay postavke: vratiti `guest_contact_email=room_reservations@uzorita.hr`, kursor `1128` / uidvalidity `1775254578` i staru SMTP lozinku (iz backupa/admina; **bez ispisa**). Napomena: stara adresa ne radi vanjski bez delegirane domene.
- DNS: ukloniti dodane TXT/MX zapise; DMS: `./scripts/mail.sh email del …` samo uz izričitu naredbu (sandučić i ključ ne brisati bez potrebe).

### Korak 1 izvršen: sandučić `rezervacije@uzorita-sibenik.stay.hr` (2026-11-18, PASS)

Odobreno samo stvaranje jednog sandučića. **Nisu** mijenjani: Cloudflare DNS, DKIM/SPF/DMARC/MX, Stay.hr konfiguracija i baza, Booking.com/Channex, niti je mailserver restartan/recreate-an (`StartedAt` 2026-11-18T15:31:31Z, `healthy`, isti kao prije koraka). Bez Git operacija.

| Stavka | Rezultat |
|---|---|
| Prije provjere | sandučić ni alias nisu postojali (`postfix-accounts.cf`, `postfix-virtual.cf`, `setup email list`, `setup alias list`) |
| Backup | `postfix-accounts.cf` kopiran u `/root/mailserver-backups/postfix-accounts.cf.20261118T165150Z.bak` (`0600`, direktorij `0700`; sadrži hasheve) |
| Način stvaranja | DMS admin naredba `setup email add` unutar kontejnera `mailserver` (ista koju zove `scripts/mail.sh`), lozinka predana **preko stdin-a**, ne kroz argumente. Napomena: `scripts/mail.sh` pri ne-interaktivnom pozivu koristi `docker exec -t` bez `-i`, pa ne prosljeđuje stdin; zato je pozvan `docker exec -i mailserver setup email add …` |
| Lozinka | generirana (`openssl rand`, 32 znaka); pohranjena u **`/root/mailbox-secrets/rezervacije_uzorita-sibenik.stay.hr.pass`** (`0600 root:root`, direktorij `0700`, izvan Gita i izvan Stay `.env`/baze). Vrijednost nije ispisana ni zapisana u dokumentaciju |
| Broj računa | prije **39** → poslije **40** (domena `uzorita-sibenik.stay.hr`: 0 → 1; broj domena 15 → 16) |
| Ostali računi | ostatak `postfix-accounts.cf` **bajt-po-bajt identičan** kopiji prije promjene; `postfix-virtual.cf` (aliasi) nepromijenjen; stari sandučići `room_reservations@`/`booking@uzorita.hr` postoje kao prije |
| Format hasha | `SHA512-CRYPT` |
| Provjera autentifikacije | IMAP (`imaps://mail.stay.hr:993`) prijava OK; SMTP submission (`mail.stay.hr:587` STARTTLS) `AUTH` → **235**; negativna kontrola s pogrešnom lozinkom odbijena (curl izlaz 67). Lozinka se čitala iz datoteke, nije bila u argumentima naredbi niti ispisana |
| Prazan sandučić | IMAP `STATUS INBOX`: `MESSAGES 0 UNSEEN 0 UIDNEXT 1 UIDVALIDITY 1795020730`; poruke nisu slane ni primane |
| Postfix | domena `uzorita-sibenik.stay.hr` je u `/etc/postfix/vhost` (DMS FILE provisioner) |

Za Stay korak (kasnije): IMAP kursor za novi sandučić je `UID 0`, `UIDVALIDITY 1795020730`. Lozinku u Stay treba unijeti kroz Django admin (`guest_smtp_password`, šifrira se) uz izričito odobrenje, nikako preko `.env`.

**Povrat** (samo uz izričitu naredbu): vratiti `postfix-accounts.cf` iz gornjeg backupa ili `./scripts/mail.sh email del rezervacije@uzorita-sibenik.stay.hr`; Maildir `/var/mail/uzorita-sibenik.stay.hr/rezervacije` je prazan.

Sljedeći korak (nije izvršen): DKIM za `uzorita-sibenik.stay.hr` i priprema Cloudflare zapisa (vidi gore „Koraci”). Do tada sandučić **još ne može valjano slati** (nema DKIM za poddomenu → DMARC `adkim=s` pada) niti primati vanjsku poštu (nema MX).

### Korak 2 izvršen: DKIM ključ za `uzorita-sibenik.stay.hr` (2026-11-18, PASS za generiranje; **nije aktivan do restarta**)

Odobreno samo generiranje. **Nisu** mijenjani: Cloudflare DNS, SPF/MX/DMARC, Stay.hr, nije slana pošta, mailserver **nije** restartan/recreate-an (`StartedAt` 2026-11-18T15:31:31Z, `healthy`). Bez Git operacija. Privatni ključ nije ispisan.

| Stavka | Rezultat |
|---|---|
| Prije | za domenu nije postojao ključ (`opendkim/keys/`), ni unos u `KeyTable`/`SigningTable` |
| Backup | cijeli `opendkim` direktorij (36 datoteka): `/root/mailserver-backups/opendkim.20261118T165415Z` (`0700`, datoteke zadržale prava, `cp -a`; sadrži privatne ključeve) |
| Postupak (DMS 17.0.0) | `docker exec mailserver setup config dkim domain 'uzorita-sibenik.stay.hr'` (samo ta domena; zadani `keysize 2048`, selector `mail`, kao ostale domene). Naredba preskače postojeće ključeve i samo **dodaje** nedostajuće retke u tablice; ne mijenja ništa u pokrenutom OpenDKIM-u (piše u `/tmp/docker-mailserver/opendkim`; interna kopija `/etc/opendkim` nastaje pri startu kontejnera; change-detection ne prati taj direktorij) |
| Ključ | RSA 2048 bita; `mail.private` (`0600 root:root`, na hostu u `docker-data/dms/config/opendkim/keys/uzorita-sibenik.stay.hr/`), `mail.txt` (`0600`). U kontejneru ključevi pripadaju korisniku `opendkim` (`keys` `0700`), pa je privatni ključ dostupan samo OpenDKIM-u |
| `KeyTable` | +1 redak: `mail._domainkey.uzorita-sibenik.stay.hr uzorita-sibenik.stay.hr:mail:/etc/opendkim/keys/uzorita-sibenik.stay.hr/mail.private` (16 → 17) |
| `SigningTable` | +1 redak: `*@uzorita-sibenik.stay.hr mail._domainkey.uzorita-sibenik.stay.hr` (16 → 17) |
| Identitet potpisa | KeyTable domena je `uzorita-sibenik.stay.hr`, pa će potpis imati `d=uzorita-sibenik.stay.hr`, `s=mail`. Postojeći redak `*@stay.hr` ne pokriva poddomenu (OpenDKIM `*@domena` odgovara točnoj domeni), pa se ne koristi `stay.hr` ključ → strogo DMARC poravnanje (`adkim=s`) će proći |
| Ostale domene | sve ostale datoteke u `opendkim` (ključevi ostalih 15 domena, `TrustedHosts`) **bajt-po-bajt identične** (sha256 prije/poslije); `stay.hr` unos netaknut |
| Provjera para ključeva | javni ključ iz TXT-a odgovara privatnom ključu (`True`) |
| Pokrenuti OpenDKIM | još učitava stare tablice (`/etc/opendkim/KeyTable` = 16 redaka) → **novi ključ još ne potpisuje** |

**DNS zapis za Cloudflare (zona `stay.hr`) — NIJE dodan, samo pripremljen:**

| Polje | Vrijednost |
|---|---|
| Tip | `TXT` |
| Naziv | `mail._domainkey.uzorita-sibenik.stay.hr` (u Cloudflareu: `mail._domainkey.uzorita-sibenik`) |
| Sadržaj | `v=DKIM1; h=sha256; k=rsa; p=MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAuF7eW3Kb+YMwZuzw6xGAiyh9DSjkeksBYzKmZQpLqNylRU+C7PNn9dMY3cYuS3EutrTs5QQrvab4vVxnSQcoGS3yzUcYXFZI6jfqxgRETDUopBQL0YmUCpOT/JWKMb9s0ODFEhTLkzRhPDTbgs9HHencDe1QPfgenSmOQ+IpIOaapNpwdOFuKOYdFGH4btTD0rWvyndfw+9ZEjeMFDqGAl1+nFxdIZB+8J/c9XncxGAKIN0lLVN0mViP36sdwmGRKbJrloDjPA5Ojx1zWdKaMxwuMv+QM98bMmXVzsuIqUf235Clf6ujaBFjLxXqJYUvWkO3jsj7dTWGQHsIsBECKwIDAQAB` (420 znakova; Cloudflare sam dijeli na stringove ≤255). Izvor: `mail.txt` |
| Proxy | n/a (TXT) |
| Provjera nakon dodavanja | `dig +short TXT mail._domainkey.uzorita-sibenik.stay.hr @1.1.1.1` mora vratiti isti `p=` |

Trenutno javni DNS za taj naziv vraća prazno.

**Treba li restart?** **DA** — da bi OpenDKIM počeo potpisivati novim ključem, mora učitati nove tablice. Opcije (nijedna nije izvršena, svaka traži odobrenje):
1. **Službeno (preporučeno u docs/domain-onboarding.md):** `docker compose up -d --force-recreate mailserver` — kratak prekid SMTP/IMAP-a za **sve** domene; termin izvan špice, backup je napravljen, nakon starta provjeriti `docker logs mailserver`, `setup email list`, IMAP/SMTP prijavu i da potpis `d=stay.hr` ostaje za stare domene.
2. **Bez recreatea kontejnera (nije službeno podržano):** ručno kopirati novi ključ i tablice u `/etc/opendkim` s vlasnikom `opendkim` pa `supervisorctl restart opendkim` — izbjegava prekid IMAP/SMTP-a, ali mijenja stanje pokrenutog kontejnera mimo DMS procedure.
Redoslijed: prvo DNS TXT i provjera propagacije, zatim restart/aktivacija, zatim testno slanje i provjera `dkim=pass` s `header.d=uzorita-sibenik.stay.hr`.

**Povrat:** vratiti `opendkim` iz backupa (`cp -a`, uz zadržavanje prava) ili samo ukloniti dodana dva retka i direktorij `keys/uzorita-sibenik.stay.hr`; budući da OpenDKIM još nije učitao ključ, nema aktivnog učinka.

### Korak 3A izvršen: DKIM TXT zapis u Cloudflareu (2026-11-18, PASS)

Dodan je **točno jedan** DNS zapis. **Nisu** mijenjani: ostali DNS zapisi, SPF/MX/DMARC, Stay.hr, baza; nije slana pošta; mailserver nije restartan (`StartedAt` 2026-11-18T15:31:31Z, `healthy`); bez Git operacija. Token (`CF_DNS_API_TOKEN` iz `/opt/stacks/traefik/.env`) čitan je u memoriju skripte i nije ispisan ni zapisan; privatni ključ nije ispisan.

| Stavka | Vrijednost |
|---|---|
| Zona | `stay.hr`, Zone ID `b6c8ca56bc623a9fa36452babb9f4e3d` (status `active`) |
| **Cloudflare DNS Record ID** | **`19289a7d739d0a36db77a8787fb63f27`** |
| Tip / naziv | `TXT` / `mail._domainkey.uzorita-sibenik.stay.hr` |
| Postavke | TTL `auto` (1), `proxied=false`, komentar `DKIM selector mail for uzorita-sibenik.stay.hr (DMS)…` |
| Prije | zapis nije postojao (nijedan zapis tog naziva, bilo kojeg tipa) |
| Provjera para ključeva | javni ključ iz `mail.txt` odgovara privatnom ključu (`True`, lokalno, bez ispisa) |
| Cloudflare API | `POST` success, odgovor potvrđuje sadržaj jednak lokalnom javnom ključu; naknadno čitanje API-jem: zapis postoji, `created 2026-11-18T16:58:04Z` |
| Opseg promjene | u zoni (31 zapis) u zadnjih 30 min stvoren i izmijenjen **samo** taj TXT; A zapis `uzorita-sibenik.stay.hr` (proxied) i `mail._domainkey.stay.hr` netaknuti |
| Javni DNS | `1.1.1.1` i `8.8.8.8` vraćaju zapis (417 znakova), `p=` identičan lokalnom; autoritativni NS `darl`/`elinore.ns.cloudflare.com` isto → **javno dostupan** |
| Još nedostaje | SPF i MX za `uzorita-sibenik.stay.hr` (javni DNS i dalje prazan, kako je planirano) |

Stanje DKIM-a: ključ je u DNS-u, ali **OpenDKIM u mailserveru još ne potpisuje** njime (tablice se učitavaju tek pri startu; vidi „Treba li restart?” gore). Sljedeći koraci (svaki uz odobrenje): SPF (i po želji MX) u Cloudflareu → aktivacija ključa (recreate ili ručni restart `opendkim`) → testno slanje s provjerom `dkim=pass; header.d=uzorita-sibenik.stay.hr`.

**Povrat:** obrisati zapis `19289a7d739d0a36db77a8787fb63f27` (Cloudflare API/UI); nema utjecaja jer OpenDKIM ključ još ne koristi.

### Korak 3B izvršen: SPF i MX za `uzorita-sibenik.stay.hr` (2026-11-18, PASS)

Dodana su **točno dva** DNS zapisa u zoni `stay.hr`. **Nisu** mijenjani: DKIM, DMARC, ostali zapisi; mailserver nije restartan (`StartedAt` 2026-11-18T15:31:31Z, `healthy`); nije slana pošta (samo SMTP `RCPT` probe bez `DATA`); bez promjena Stay.hr/Booking.com/Channexa; bez Git operacija. Token nije ispisan.

**Utvrđeni odlazni identitet (prije postavljanja SPF-a)**
- Egress IPv4 iz kontejnera `mailserver` (izvana viđen): **`65.108.196.92`** (= `A mail.stay.hr` = `A mail.finestar.hr`; PTR `mail.finestar.hr`; HELO `mail.finestar.hr`).
- **IPv6 egress ne postoji** iz kontejnera (mreže `hetzner_net`, `mailserver_default` bez globalne IPv6); `mail.stay.hr` nema AAAA; u logu nema slanja preko IPv6. Host ima `2a01:4f9:1a:9840::2/64`, ali ga mailserver ne koristi za slanje.
- Nema relay hosta, `smtp_bind_address*` ni `sender_dependent_relayhost` (`relayhost` prazan, `inet_protocols=all`).

**Zapisi**

| Tip | Naziv | Vrijednost | Record ID |
|---|---|---|---|
| TXT (SPF) | `uzorita-sibenik.stay.hr` | `v=spf1 ip4:65.108.196.92 a:mail.stay.hr ~all` | **`74ccba875686e6589b74e807ebd87b7f`** |
| MX | `uzorita-sibenik.stay.hr` | `10 mail.stay.hr` | **`e3f15666dd75f5e3a83517bc3df26522`** |

TTL auto, `proxied=false`. SPF namjerno nije kopiran iz drugih domena; `~all` (softfail) kao u docs/domain-onboarding.md za razdoblje uhodavanja, kasnije se može pooštriti na `-all`.

**Provjera MX odredišta (bez slanja pošte)**: port 25 sluša na `0.0.0.0` i `[::]`; `mail.stay.hr` → `65.108.196.92`; banner `mail.finestar.hr ESMTP`, STARTTLS s certifikatom koji pokriva `mail.stay.hr` (do 2027-02-05). SMTP `RCPT TO` (bez `DATA`): `rezervacije@uzorita-sibenik.stay.hr` → `250 Ok`; nepostojeći korisnik te domene → `550 User unknown`; strana domena → `554 Relay access denied`. Prije dodavanja: na nazivu nije bilo SPF/MX (ni drugih TXT), samo proxied A zapis.

**Rezultati provjere**
- Cloudflare API (`GET` po ID-u) potvrđuje oba zapisa s točnim vrijednostima.
- Javni DNS: `1.1.1.1`, `8.8.8.8` i autoritativni `darl`/`elinore.ns.cloudflare.com` vraćaju `MX 10 mail.stay.hr.` i SPF vrijednost → **javno dostupno**.
- Zona: 31 → 33 zapisa; usporedba snimke prije/poslije: **svih 31 postojećih zapisa identično** (tip, naziv, sadržaj, prioritet, proxied, TTL, `modified_on`); dodana su samo ta dva; ništa uklonjeno ni izmijenjeno. DKIM TXT (417 znakova), proxied A (`172.67.196.136`, `104.21.12.227`) i `_dmarc.stay.hr` nepromijenjeni.

**Važan nalaz (SRS):** DMS ima `ENABLE_SRS=1`, a `uzorita-sibenik.stay.hr` nije u `SRS_EXCLUDE_DOMAINS` (nalazi se samo `stay.hr`, ne poddomene). Provjera forward mape postsrsd-a: `rezervacije@uzorita-sibenik.stay.hr` → `SRS0=…=uzorita-sibenik.stay.hr=rezervacije@finestar.hr`, dok su `stay.hr` i `uzorita.hr` isključeni. Posljedica: **envelope sender (MAIL FROM) odlaznih poruka bit će prepisan na `@finestar.hr`**, pa će se SPF ocjenjivati za `finestar.hr` (prolazi, ali nije poravnat s `From: …@uzorita-sibenik.stay.hr`); novi SPF zapis tada gotovo ne dolazi do izražaja za normalno slanje (korisniji je za provjere HELO/bounce i druge primatelje). **DMARC će proći zahvaljujući DKIM-u** (`d=uzorita-sibenik.stay.hr`, strogo poravnanje), što zahtijeva aktivaciju ključa (restart/ručno učitavanje OpenDKIM-a). Za poravnati SPF dodatno bi trebalo dodati `uzorita-sibenik.stay.hr` u `SRS_EXCLUDE_DOMAINS` (izmjena `mailserver.env` + recreate); **nije izvršeno**, odluka vlasnika.

**Povrat:** obrisati zapise `74ccba875686e6589b74e807ebd87b7f` i `e3f15666dd75f5e3a83517bc3df26522` (Cloudflare API/UI). Bez MX-a nova adresa ponovno ne prima vanjsku poštu; bez SPF-a prestaje samo opisana (sporedna) zaštita.

**Što je još preostalo za potpunu isporuku s nove adrese:** (1) aktivacija DKIM ključa u OpenDKIM-u (recreate ili ručni restart `opendkim`), (2) odluka o `SRS_EXCLUDE_DOMAINS`, (3) testno slanje s provjerom `dkim=pass; header.d=uzorita-sibenik.stay.hr` i `dmarc=pass`, (4) tek zatim prebacivanje Stay postavki tenanta.

### Korak 4 izvršen: aktivacija DKIM-a — recreate mailservera (2026-11-18, PASS)

Odobren kontrolirani recreate **samo** kontejnera `mailserver`. Nije mijenjano: `SRS_EXCLUDE_DOMAINS`, DNS zapisi (SPF/MX/DKIM/DMARC), Stay.hr i baza, Booking.com/Channex; nije slana testna pošta; bez Git operacija.

| Stavka | Rezultat |
|---|---|
| Preduvjeti | ključ `opendkim/keys/uzorita-sibenik.stay.hr/mail.{private,txt}` (`0600`), po 1 redak u `KeyTable` i `SigningTable`, javni DKIM TXT (417 znakova) u DNS-u; mailserver `healthy`, red čekanja **prazan** |
| Backup | cijeli DMS config (46 datoteka, 260 KB): `/root/mailserver-backups/dms-config.20261118T170302Z` (`0700`); sha256 svih 46 datoteka prije |
| `docker compose config -q` | OK (`/opt/stacks/mailserver`; slika `ghcr.io/docker-mailserver/docker-mailserver:17.0.0` lokalno prisutna, bez build sekcije) |
| Naredba | `docker compose up -d --no-deps --no-build --force-recreate mailserver` (17:03:07Z → `StartedAt` 2026-11-18T17:03:31Z; `healthy` unutar ~16 s; `RestartCount` 0; „mail.finestar.hr is up and running”) |
| Usluge | opendkim, opendmarc, postfix, dovecot, postsrsd, amavis, fail2ban, cron: RUNNING |
| OpenDKIM učitao | `/etc/opendkim/KeyTable` i `SigningTable` = **17 redaka** (bilo 16); `*@uzorita-sibenik.stay.hr mail._domainkey.uzorita-sibenik.stay.hr`; ključ u kontejneru `opendkim:opendkim`, direktorij `0700` |
| Potpisna domena | KeyTable `uzorita-sibenik.stay.hr:mail:…` → potpis će imati `d=uzorita-sibenik.stay.hr`, `s=mail` (ne `stay.hr`). Napomena: stvarni potpis nije testiran jer je slanje zabranjeno |
| `opendkim-testkey` | privatni ključ se učitava (izlaz 0); zapis u DNS-u odgovara ključu (izlaz 0); kontrola `stay.hr` izlaz 0. Poruka „key not secure” znači samo da zona nije DNSSEC-potpisana (isto za `stay.hr`), nije greška |
| IMAP | `rezervacije@uzorita-sibenik.stay.hr` prijava OK, sandučić prazan (`MESSAGES 0`, `UIDVALIDITY 1795020730`, isti kao prije) |
| SMTP | `mail.stay.hr:587` STARTTLS `AUTH` → **235** (bez slanja) |
| Računi/domene | računa 40 (nepromijenjeno); `doveadm user "*"` 105 (isto kao prije); `/etc/postfix/vhost` 16 domena; svih 46 config datoteka **bajt-po-bajt identično** snimci prije recreatea |
| Ostali servisi | broj kontejnera 125 → 125; jedini koji se promijenio svjesno je `mailserver`. Uz njega su se u istom razdoblju promijenili `StartedAt` za `fiskal_otel_collector`, `gha-tablio-docker-runner`, `gha-tablio-runner`: to su **već postojeće petlje rušenja** (RestartCount 189 311 / 151 119 / 149 984, izlaz 1, restart ~svake minute), nepovezano s ovim korakom. `mailserver-mailindex-sync`, `mailadmin`, `mail-mcp` nisu restartani i nastavljaju (sync cycle `failed=0`); IMAP klijenti iz svih domena (sibenik1983.hr, dalekopro.hr, finestar.hr, uzorita.hr, stay.hr, …) ponovno se prijavljuju |
| Logovi nakon starta | `mail.log` od 18:03:33: opendkim/opendmarc/postfix/dovecot/postsrsd/amavis — **0 redaka s greškom/upozorenjem**, 0 neuspjelih SASL prijava; `docker logs` bez grešaka |

Nusefekt: mailserver je pri recreateu dobio novu IP na `hetzner_net`: **192.168.16.9 → 192.168.16.6** (adresa koju je ranije imao zaustavljeni `tailscale-booking-browser`; mailserver na `mailserver_default` i dalje 192.168.48.2). Provjereno: nigdje u konfiguracijama u `/opt/stacks` nema upisanih 192.168.16.9 ni 192.168.16.6, a legacy compose ne koristi statičke IP-ove, pa povrat legacy kontejnera (docker start) jednostavno dobiva drugu slobodnu adresu.

**Povrat** (nije bio potreban): vratiti `docker-data/dms/config` iz backupa i `docker compose up -d --no-deps --no-build --force-recreate mailserver`; ili samo ukloniti redak iz `KeyTable`/`SigningTable` i direktorij ključa te ponoviti recreate.

**Stanje:** DKIM za `uzorita-sibenik.stay.hr` je **aktivan** u OpenDKIM-u; DNS (DKIM, SPF, MX) je objavljen; poruke s `rezervacije@uzorita-sibenik.stay.hr` bit će potpisane `d=uzorita-sibenik.stay.hr`. Preostalo: (1) odluka o `SRS_EXCLUDE_DOMAINS` (SPF poravnanje; ne treba ako je dovoljan DKIM), (2) testno slanje s provjerom `dkim=pass`, `dmarc=pass`, (3) prebacivanje Stay postavki tenanta, (4) čišćenje domene `uzorita.hr`.

### Korak 5: testno slanje/primanje (2026-11-18, **PARTIAL**)

Poslana je **jedna** bezopasna testna poruka s `rezervacije@uzorita-sibenik.stay.hr` na adresu koju je vlasnik naveo (`avrcan@finestar.hr`). Nisu mijenjani: `SRS_EXCLUDE_DOMAINS`, DNS, Stay.hr; mailserver nije restartan; bez Git operacija. Lozinka je čitana iz `/root/mailbox-secrets/…pass` i nije ispisana; sadržaj tuđih poruka nije čitan (provjera samo iz mail loga).

**Ograničenje testa:** `finestar.hr` je lokalna domena **istog** mailservera (jedna od 16), pa je isporuka bila **lokalna (LMTP)**, a ne vanjska. Takva isporuka ne prolazi kroz vanjsku provjeru SPF-a/DKIM-a/DMARC-a, pa ti rezultati ovim testom **nisu mogli biti potvrđeni**.

| Provjera | Rezultat |
|---|---|
| SMTP prihvat (`mail.stay.hr:587`, STARTTLS, AUTH) | **OK** — poruka prihvaćena, nijedan primatelj odbijen |
| OpenDKIM potpis | **OK** — log: `DKIM-Signature field added (s=mail, d=uzorita-sibenik.stay.hr)` → potpisna domena je `uzorita-sibenik.stay.hr` (ne `stay.hr`) |
| Envelope sender | `SRS0=76i5=JH=uzorita-sibenik.stay.hr=rezervacije@finestar.hr` — SRS ga je prepisao na `@finestar.hr`, kako je i predviđeno (poddomena nije u `SRS_EXCLUDE_DOMAINS`); `From:` zaglavlje ostaje `rezervacije@uzorita-sibenik.stay.hr` |
| Isporuka | `postfix/lmtp … to=<avrcan@finestar.hr> relay=mail.finestar.hr[/var/run/dovecot/lmtp] status=sent (Saved)`; amavis `Passed CLEAN`; red čekanja je prazan. Lokalna, ne vanjska |
| `dkim=pass` / `header.d` kod primatelja | **NOT VERIFIED** (nije vanjski primatelj; zaglavlje `Authentication-Results` nije čitano) |
| `dmarc=pass` | **NOT VERIFIED** |
| SPF rezultat | **NOT VERIFIED** za novu domenu; očekivano: ocjenjuje se envelope domena `finestar.hr` (SRS), čiji SPF (`v=spf1 mx a:mail.finestar.hr -all`) odobrava `mail.finestar.hr`/`65.108.196.92` → pass, ali **neporavnat** s `From` (strogi `aspf=s`), pa DMARC treba proći **preko DKIM-a** (`d=uzorita-sibenik.stay.hr` = `From` domena, strogo poravnanje) |
| Primanje (korak 4) | **NIJE IZVRŠENO** — traži da vlasnik s vanjske adrese pošalje poruku na `rezervacije@uzorita-sibenik.stay.hr` (agent ne može slati iz tuđeg računa; slanje s `finestar.hr` bi također bilo lokalno). Sandučić je u trenutku testa još prazan |

**Dopuna (2026-11-18): analiza isporučene poruke.** Vlasnik je dostavio `.eml` kopiju poruke iz sandučića `avrcan@finestar.hr` (`/opt/stacks/data/.temp/Test slanja_ rezervacije@uzorita-sibenik.stay.hr (DKIM_SMTP).eml`, 1600 B). Čitana su **samo zaglavlja** (sadržaj poruke nije ispisan), datoteka nije mijenjana.

| Nalaz iz zaglavlja | Vrijednost |
|---|---|
| `DKIM-Signature` | `v=1; a=rsa-sha256; c=relaxed/simple; d=uzorita-sibenik.stay.hr; s=mail; h=From:To:Subject` → **potpisna domena `uzorita-sibenik.stay.hr`**, selektor `mail` |
| `From` | `rezervacije@uzorita-sibenik.stay.hr` |
| `Return-Path` (envelope) | `<SRS0=76i5=JH=uzorita-sibenik.stay.hr=rezervacije@finestar.hr>` — domena envelope sendera **`finestar.hr`** (SRS) |
| `Authentication-Results` / `Received-SPF` | **nema** — lokalna LMTP isporuka (`Received: … with LMTP`) ne prolazi vanjsku provjeru; zato se ti rezultati iz zaglavlja ne mogu pročitati |

Neovisna provjera (bez slanja pošte, unutar kontejnera `mailserver`):
- **DKIM potpis kriptografski valjan:** `opendkim-testmsg` nad dostavljenom `.eml` datotekom → izlaz **0**, javni ključ preuzet iz javnog DNS-a; negativna kontrola (izmijenjeno `To:` zaglavlje) → izlaz 70 `Bad signature`. Dakle objavljeni DKIM zapis odgovara ključu kojim se potpisuje.
- **DMARC (izračun, ne zapis primatelja):** `From` domena `uzorita-sibenik.stay.hr`; DKIM `d=uzorita-sibenik.stay.hr` = **poravnato (strogo, `adkim=s`) → DKIM pass** ⇒ DMARC **pass** preko DKIM-a (politika naslijeđena s `_dmarc.stay.hr`, `p=quarantine`).
- **SPF (izračun):** envelope domena je `finestar.hr`; njezin SPF `v=spf1 mx a:mail.finestar.hr -all`; `mail.finestar.hr` → `65.108.196.92` (javni DNS) = izlazna IP ⇒ **SPF pass, ali neporavnat** s `From` domenom (`aspf=s`), pa SPF ne doprinosi DMARC-u. Za SPF nove domene: kad bi envelope bio `…@uzorita-sibenik.stay.hr`, `policyd-spf` daje **Pass** (`ip4:65.108.196.92`), ali SRS taj slučaj trenutno preusmjerava na `finestar.hr`.
- Napomena o testu: `policyd-spf` unutar kontejnera daje lažni „fail” za `finestar.hr` jer se tamo `mail.finestar.hr` razrješava na unutarnju adresu kontejnera (192.168.16.6), a ne na javnu 65.108.196.92; to je artefakt okoline, ne stvarno stanje javnog DNS-a.

Ocjena koraka 5 ostaje **PARTIAL**: potvrđeno je slanje, potpis i valjanost DKIM-a (i DMARC izračunom), ali **rezultat koji je zabilježio vanjski primatelj (`Authentication-Results`) i primanje poruke na novi sandučić nisu potvrđeni**.

**Vanjski test (2026-11-18, 17:11 UTC):** vlasnik je potvrdio vanjsku adresu pod svojom kontrolom (Gmail). Poslana je jedna bezopasna poruka s `rezervacije@uzorita-sibenik.stay.hr`. Log: OpenDKIM `DKIM-Signature field added (s=mail, d=uzorita-sibenik.stay.hr)`; envelope `SRS0=76i5=JH=uzorita-sibenik.stay.hr=rezervacije@finestar.hr`; `postfix/smtp … relay=gmail-smtp-in.l.google.com[…]:25 status=sent (250 2.0.0 OK … gsmtp)`; red čekanja prazan. **Gmail je poruku prihvatio** (stvarna vanjska isporuka potvrđena s naše strane). Rezultate `dkim=`, `spf=`, `dmarc=` bilježi Gmail u zaglavlju `Authentication-Results` (u Gmailu: „Show original”); **čekaju se od vlasnika** (bez sadržaja poruke). **Vlasnik je potvrdio (snimka zaslona): poruka je stigla u „Pristigla pošta” Gmaila (ne u Spam), pošiljatelj `rezervacije@uzorita-sibenik.stay.hr`** — dobar neizravni pokazatelj da Gmail nije označio poruku kao sumnjivu; eksplicitni `Authentication-Results` još nije dostavljen. Primanje na novi sandučić (vanjska adresa → `rezervacije@uzorita-sibenik.stay.hr`) još nije testirano.

**Gmail `Authentication-Results` (dostavio vlasnik; 2026-11-18 09:11 PST, poruka `…dkimtest5ext@uzorita-sibenik.stay.hr`) — ODLAZNA POŠTA: PASS**

| Provjera | Rezultat u Gmailu |
|---|---|
| DKIM | **`dkim=pass header.i=@uzorita-sibenik.stay.hr header.s=mail`** → potpisna domena `uzorita-sibenik.stay.hr` |
| SPF | **`spf=pass`**, `smtp.mailfrom=SRS0=76i5=JH=uzorita-sibenik.stay.hr=rezervacije@finestar.hr` → domena envelope sendera **`finestar.hr`** (SRS), „designates 65.108.196.92 as permitted sender”; `Received-SPF: pass`, `client-ip=65.108.196.92` |
| DMARC | **`dmarc=pass (p=QUARANTINE sp=QUARANTINE dis=NONE) header.from=stay.hr`** (Gmail ocjenjuje po organizacijskoj domeni `stay.hr`; pass dolazi od DKIM-a, SPF je neporavnat zbog SRS-a, kako je predviđeno) |
| Prijenos | `Received: from mail.finestar.hr [65.108.196.92] … ESMTPS … TLS1_3 TLS_AES_256_GCM_SHA384`; smješteno u „Pristigla pošta”, ne u Spam |

Time je potvrđeno: DKIM aktivan i valjan na vanjskom primatelju, DMARC prolazi, SPF prolazi (za `finestar.hr`). **`SRS_EXCLUDE_DOMAINS` nije potrebno mijenjati** za DMARC; to bi samo poravnalo SPF s `From` domenom (opcionalno, zasebna odluka s recreateom mailservera).

**Primanje na novi sandučić — PASS (2026-11-18 ~17:17 UTC, vlasnik je poslao poruku s Gmaila):**

| Provjera | Rezultat |
|---|---|
| Prihvat na portu 25 | klijent `mail-pj2-f0.google.com [74.125.227.128]`, postscreen `PASS NEW`; amavis `Passed CLEAN {RelayedInbound}` |
| SPF | `Received-SPF: Pass (mailfrom) … envelope-from=…@gmail.com; receiver=uzorita-sibenik.stay.hr` |
| DKIM | `dkim=pass (2048-bit key) header.d=gmail.com header.s=20260707` (OpenDKIM: „DKIM verification successful”) |
| DMARC | `dmarc=pass (p=none) header.from=gmail.com` (opendmarc: `gmail.com pass`) |
| Isporuka | `postfix/lmtp … to=<rezervacije@uzorita-sibenik.stay.hr> relay=mail.finestar.hr[/var/run/dovecot/lmtp] status=sent (Saved)`; IMAP `STATUS INBOX`: `MESSAGES 1`, `UNSEEN 1` (prije 0); čitana samo zaglavlja (`BODY.PEEK`), poruka ostaje neprocitana, sadržaj nije čitan |
| Napomena | `Return-Path` dolazne poruke je SRS-prepisan (`SRS0=…=gmail.com=…@finestar.hr`) pri reinjekciji iz amavisa; bez utjecaja na isporuku ni na `From`/`Reply-To` |

**Ocjena koraka 5: PASS** (odlazna pošta: DKIM/SPF/DMARC pass kod Gmaila; dolazna pošta: SPF/DKIM/DMARC pass i isporuka u IMAP sandučić). Poruka vlasnika ostaje u sandučiću kao neprocitana; nije brisana.

Za potpuni PASS potrebno je (stavke 1 ispunjena): (1) **vanjska adresa** (npr. Gmail ili drugi sandučić izvan našeg mailservera) kao primatelj jedne testne poruke i njezino zaglavlje `Authentication-Results` (`dkim=pass header.d=uzorita-sibenik.stay.hr`, `spf=…`, `dmarc=pass`) — bez sadržaja poruke; (2) da vlasnik s te adrese pošalje poruku na novi sandučić, nakon čega se primitak provjerava IMAP-om (samo `STATUS`/zaglavlja). Do tada ne mijenjati Stay postavke tenanta.

### Stay mail cutover — PLAN primjene (pripremljeno 2026-11-18, **NIJE primijenjeno**)

Priprema bez produkcijskih izmjena: nije mijenjana Stay baza, `.env`, kod; nisu slane poruke; IMAP poll nije aktiviran; kontejneri nisu restartani; bez DNS/mailserver/Booking.com/Channex izmjena; bez Git operacija. Čitano: kod i model, Stay DB (SELECT), IMAP **bez tijela poruka** (`STATUS`, `UID SEARCH`, `INTERNALDATE`), `doveadm` (samo UID-ovi/datumi/brojevi).

**Nalazi**

| Pitanje | Nalaz |
|---|---|
| Kredencijali | **Jedan isti kredencijal za SMTP i IMAP**: korisničko ime = `guest_contact_email`, lozinka = `guest_smtp_password_encrypted` (`set_/get_guest_smtp_password`, `encrypt_api_token`). **Nema** zasebnih IMAP polja. Host = `STAY_TENANT_SMTP_HOST` (default `mail.stay.hr`), neovisno o domeni adrese → **host se ne mijenja** (SMTP 587 STARTTLS, IMAP 993 SSL) |
| Polja tenanta 2 (`tenants_tenantreceptionsettings`, id 3) | `guest_contact_email=room_reservations@uzorita.hr`, `guest_contact_name=Uzorita Luxury b&b` (ostaje), lozinka postavljena (šifrirani zapis, 100 znakova), `guest_imap_last_uid=1128`, `guest_imap_uidvalidity=1775254578`, `guest_imap_enabled=true`, `channel_manager=channex` |
| Službeno ažuriranje | admin inline (`TenantReceptionSettingsInlineForm`): samo `guest_contact_email`, `guest_contact_name`, `guest_smtp_password` (vrijednost se šifrira kroz `set_guest_smtp_password`). **Kursor i UIDVALIDITY nisu u adminu.** `init_guest_imap_uidvalidity` samo upisuje UIDVALIDITY uz postojeći kursor i traži `--replace-from` za promjenu, ali **ne postavlja kursor**; kursor pomiču samo poll/replay. Dokumentacija: pri zamjeni sandučića „kursor treba namjerno odlučiti”, što zahtijeva izravan, transakcijski ORM upis operatera (model: „Never reset *automatically*”) |
| Stari sandučić | `room_reservations@uzorita.hr`: `UIDVALIDITY 1775254578` (= pohranjeno), `UIDNEXT 1129` → najviši UID 1128 = kursor → **nema neobrađenih poruka** iznad kursora (0 poruka od `guest.booking.com` iznad 1128); 1116 poruka, 285 od Bookinga ukupno (već obrađene). Stay je ingestirao 197 e-mail poruka (2026-04-24 do 2026-07-31); `GuestImapIssue` za tenant 2: **0 zapisa** |
| Novi sandučić | `rezervacije@uzorita-sibenik.stay.hr`: **`UIDVALIDITY 1795020730`**, `UIDNEXT 2`, `MESSAGES 1`; jedini **UID 1** = Gmail test vlasnika (`INTERNALDATE 18-Nov-2026 18:17:40 +0100`, nepročitano); mape INBOX/Sent/Drafts/Junk/Trash |
| Poll | `GUEST_IMAP_CELERY_POLL_ENABLED` nije postavljen (prazno u `stay_django`, `stay_celery_worker`, `stay_celery_beat`) → beat zadatak `guest-email-imap-poll` (120 s) ne radi ništa. Plan ga **ne uključuje** |
| Ponašanje polla | UID > kursor, ograničeno `UID kursor+1:UIDNEXT-1`; poruke koje nisu od `@guest.booking.com` ili su vlastita kopija (`From` sadrži `guest_contact_email`) **preskače bez pohrane** i pomiče kursor; neusklađeni UIDVALIDITY ⇒ odbija bez ikakve promjene; kursor > 0 uz NULL UIDVALIDITY ⇒ odbija; kursor 0 ⇒ preuzima UIDVALIDITY pri prvom pollu |

**Predložena inicijalizacija kursora:** `guest_imap_last_uid = 1` i `guest_imap_uidvalidity = 1795020730`.
- Ne preskače buduće poruke: sve s UID ≥ 2 se obrađuju (UID 1 je jedina postojeća poruka i poznati je test).
- Testna poruka se ne obrađuje ponovno: kursor je već iza nje. (Čak i da je kursor 0, ne-Booking poruka bi se samo preskočila bez pohrane; zato je rizik mali.)
- Eksplicitan identitet sandučića (UIDVALIDITY) zadovoljava checklist prije uključivanja pollnga; alternativa (kursor 0, NULL) oslanja se na automatsko preuzimanje pri prvom pollu — slabije provjerljivo.
- **Pravilo pri primjeni:** neposredno prije upisa ponovno pročitati `STATUS`; ako je `UIDNEXT > 2` ili `UIDVALIDITY ≠ 1795020730`, **stati** i procijeniti nove UID-ove (kursor je najviši UID za koji je zaglavljima potvrđeno da je test/ne-Booking poruka, nikad slijepo `UIDNEXT-1`).

**Utjecaj na ostale funkcije**
- **Channex:** `channel_manager=channex` i `IntegrationConfig` (channex) ne čitaju `guest_contact_email`; Channex poruke gostiju (kanal `booking`) idu zasebno → **bez utjecaja**. Kod koji čita ta polja: `guest_email.py`, `guest_email_ingest.py`, `guest_email_replay.py`, `guest_imap_init.py`, `guest_imap_issue_retry.py`, `email_ingest_tasks.py`, `poll_guest_email`, admin/model — ništa iz `integrations/`.
- **eVisitor:** vlastiti `IntegrationConfig` (evisitor) s vlastitim vjerodajnicama → **bez utjecaja**. WhatsApp (neaktivan) → bez utjecaja. `offer_email`/`invoice_email` ne koriste ova polja (šalju s `DEFAULT_FROM_EMAIL`, `reports@stay.hr`).
- **Odlazna pošta gostima** (potvrde/odbijanja rezervacija, `From`/`Reply-To`) prelazi na novu adresu; provjereno da prolazi DKIM/SPF/DMARC (Gmail). `_is_own_outbound_copy` prepoznaje novu adresu (kao „vlastitu kopiju”, preskače je).
- **Booking.com extranet / Channex svojstvo** i dalje imaju staru kontaktnu adresu dok vlasnik **ručno** ne promijeni (izvan Staya); do tada odgovori gostiju e-mailom ne dolaze na novu adresu.
- Povijesne poruke u bazi (197 ingestiranih) ostaju netaknute.

**Postupak primjene (nakon odobrenja; skripte u scratchpadu, nisu pokrenute)** — `/tmp/claude-0/-opt-stacks-data/a9eb1949-0250-4ef0-961c-348c7bee9d9c/scratchpad/stay-mail-cutover/`: `cutover_apply.py`, `cutover_backup_and_rollback.py`
1. **Preduvjeti (read-only):** novi sandučić `healthy`; `STATUS` = `UIDVALIDITY 1795020730`, `UIDNEXT 2`; poll flag i dalje prazan; nema otvorenih `GuestImapIssue`.
2. **Backup trenutnih vrijednosti** (zaštita tajni): `umask 077; mkdir -p /root/stay-mail-cutover-backup` (0700, izvan Gita) → `docker exec -i -e CUTOVER_MODE=backup stay_django python manage.py shell -c "$(cat cutover_backup_and_rollback.py)" > /root/stay-mail-cutover-backup/tenant-uzorita-mail.<ts>.json` (0600). Sadrži **šifrirani zapis** lozinke (nikad dešifriran, ne ispisuje se) i staru adresu/kursor/UIDVALIDITY; provjeriti `sha256`.
3. **Dry-run upisa** (transakcija se vraća): `docker exec -i stay_django python manage.py shell -c "$(cat cutover_apply.py)" < /root/mailbox-secrets/rezervacije_uzorita-sibenik.stay.hr.pass` — lozinka stiže samo preko stdin-a; skripta provjerava preduvjete (stare vrijednosti), round-trip šifriranja i ispisuje samo `mode/cursor/uidvalidity/ciphertext-hash(16)`.
4. **Primjena:** isto s `-e CUTOVER_APPLY=1`. Jedna transakcija (`select_for_update`): `guest_contact_email=rezervacije@uzorita-sibenik.stay.hr`, nova lozinka (`set_guest_smtp_password`), `guest_imap_last_uid=1`, `guest_imap_uidvalidity=1795020730`. **`guest_imap_enabled`, `guest_contact_name` i `.env` se ne mijenjaju.** Restart kontejnera nije potreban (postavke se čitaju iz baze pri svakoj uporabi; nema in-process cachea).
5. **Provjera (bez slanja):** (a) `init_guest_imap_uidvalidity --tenant uzorita --expect-uidvalidity 1795020730 --expect-cursor 1` (dry-run) → mora prijaviti „already initialised”, `cursor UID present: True`, INTERNALDATE 18-Nov-2026; (b) SMTP `AUTH` bez slanja (Django `get_connection(...).open()` s pohranjenom lozinkom) → 235; (c) dešifrirana lozinka radi na IMAP-u (korak 5a to pokriva); (d) `manage.py check`, logovi bez grešaka; (e) poll flag i dalje isključen. Po želji **uz posebno odobrenje**: jedna testna gostinjska poruka kroz Stay (`From` = nova adresa).
6. **Dokumentirati** u ovom dokumentu (bez lozinki/šifriranog zapisa).

**Rollback (zaštita tajni)**
- `cutover_backup_and_rollback.py` s `CUTOVER_MODE=rollback` i JSON-om iz koraka 2 na stdin: atomarno vraća `guest_contact_email`, `guest_contact_name`, `guest_smtp_password_encrypted` (isti šifrirani zapis, bez dešifriranja), `guest_imap_last_uid=1128`, `guest_imap_uidvalidity=1775254578`, `guest_imap_enabled`; odbija ako redak nije u „novom” stanju. Ključ šifriranja se ne mijenja, pa je dovoljan zapis iz backupa.
- Stara adresa `room_reservations@uzorita.hr` i njezin sandučić ostaju u DMS-u (nisu brisani); međutim domena `uzorita.hr` nema DNS, pa povrat vraća **poznato neispravno stanje** (odlazna pošta pada na SPF/DKIM/DMARC) — smisleno samo kao privremeni korak.
- Backup datoteka: `0600`, direktorij `0700`; brisati tek nakon stabilnog razdoblja i izričite naredbe. Lozinka novog sandučića ostaje samo u `/root/mailbox-secrets/…pass` i, šifrirana, u bazi.

**Redoslijed s ostalim koracima:** (1) ovaj cutover, (2) ručna promjena kontakt e-maila u Booking.com extranetu/Channexu (vlasnik), (3) tek zatim čišćenje domene `uzorita.hr` (compose/`.env`/`TenantDomain`/kod), (4) kasnije posebna odluka o uključivanju IMAP polla (checklist u `guest-messages-channels.md`).

### Stay mail cutover — PRIMIJENJENO (2026-11-18, ~17:23–17:24 UTC, **PASS**)

Odobrena ciljana promjena samo za tenant `uzorita` (`tenants_tenantreceptionsettings` id 3, tenant 2) i četiri polja. Nije bilo: restarta/recreatea kontejnera, promjena `.env` ili koda, uključivanja IMAP polla, slanja poruka, promjena DNS-a/mailservera/Booking.com/Channexa; bez Git operacija. Nijedna tajna nije ispisana ni zapisana (dolje su samo ne-tajne vrijednosti i duljine).

| Korak | Rezultat |
|---|---|
| Preduvjeti | poll flag prazan u `stay_django`, `stay_celery_worker`, `stay_celery_beat`; 0 `GuestImapIssue` za tenant 2; novi sandučić `UIDVALIDITY 1795020730`, `UIDNEXT 2`, jedini UID 1 (isti kao u planu) → kursor `1`; stanje provjereno i **neposredno prije upisa** („pre-apply gate: OK”) |
| Backup | `/root/stay-mail-cutover-backup/tenant-uzorita-mail.20261118T172335Z.json` (`0600 root:root`, direktorij `0700`, izvan Gita): stara adresa, ime, **šifrirani zapis lozinke (100 znakova, sha256[:16] `891a75602f50735f`; nikad dešifriran/ispisan)**, kursor 1128, UIDVALIDITY 1775254578, `imap_enabled=true`, `updated_at` |
| Pregled skripte | `cutover_apply.py`: lozinka samo iz stdin-a; nijedna naredba je ne ispisuje/zapisuje (statički pregled); ispisuje samo mode/adresu/kursor/UIDVALIDITY/hash šifrata; provjere preduvjeta (stare vrijednosti) i round-trip šifriranja |
| Dry-run | transakcija vraćena; baza nepromijenjena (adresa 1128/1775254578, šifrat 100 znakova, isti `updated_at`) |
| Primjena | jedna transakcija (`select_for_update`): `guest_contact_email` → `rezervacije@uzorita-sibenik.stay.hr`; `guest_smtp_password_encrypted` → nova lozinka iz `/root/mailbox-secrets/rezervacije_uzorita-sibenik.stay.hr.pass`, šifrirana postojećim `set_guest_smtp_password` (šifrat 140 znakova); `guest_imap_last_uid` → **1**; `guest_imap_uidvalidity` → **1795020730**. Uz njih se automatski osvježio `updated_at` (auto_now). `guest_contact_name` (`Uzorita Luxury b&b`), `guest_imap_enabled` (`true`), `channel_manager` (`channex`) nisu mijenjani |

**Provjere nakon primjene**

| Provjera | Rezultat |
|---|---|
| Nova adresa na tenantu | `rezervacije@uzorita-sibenik.stay.hr` |
| SMTP (pohranjena šifrirana lozinka) | `mail.stay.hr:587` STARTTLS, **login OK** (samo prijava, ništa nije poslano) |
| IMAP kursor/UIDVALIDITY | službeni `init_guest_imap_uidvalidity --expect-uidvalidity 1795020730 --expect-cursor 1` (dry-run): `server_uidvalidity=1795020730 server_uidnext=2 stored_uidvalidity=1795020730 cursor=1`, „cursor UID present on server: True”, INTERNALDATE 2026-11-18T17:17:40Z, **„already initialised … nothing to do”** (time je i pohranjena lozinka potvrđena na IMAP-u) |
| `manage.py check` | no issues |
| Channex / eVisitor / WhatsApp i domene tenanta | `IntegrationConfig` (channex aktivan, evisitor aktivan, whatsapp neaktivan) i domene **identični** snimci od prije (ID, aktivnost, `updated_at`); 0 izmijenjenih `integrations_integrationconfig` i `tenants_tenant` redaka u zadnjih 15 min |
| Ostali tenanti | reception settings tenanta 1, 8 (`channex@stay.hr`, kursor 0, UIDVALIDITY NULL), 9, 12 nepromijenjeni; u 15 min izmijenjen **točno 1** redak (tenant 2) |
| Poll | flag i dalje prazan (isključen); beat zadatak ne radi |
| Novi sandučić | `MESSAGES 1`, `UNSEEN 1`, `UIDNEXT 2`, `UIDVALIDITY 1795020730` (poruka nije pročitana/označena) |
| Kontejneri / logovi | Stay servisi nisu restartani (isti uptime), 0 `traceback/critical` u logovima |

Napomena: u kontejneru `stay_django` ostala je pomoćna datoteka `/tmp/smtpcheck.py` (bez tajni; `rm` nije dopušten vlasniku datoteke) — bezopasna.

**Rollback (nije bio potreban):** `cutover_backup_and_rollback.py` s `CUTOVER_MODE=rollback` i JSON-om iz backupa na stdin (vraća staru adresu, ime, isti šifrirani zapis, kursor 1128, UIDVALIDITY 1775254578, `imap_enabled`); odbija ako redak nije u novom stanju.

**Stanje:** Stay za gostinjsku e-poštu tenanta `uzorita` koristi `rezervacije@uzorita-sibenik.stay.hr`. **Preostalo (svako uz odobrenje):** (1) ručna promjena kontakt e-maila objekta u Booking.com extranetu/Channexu (vlasnik; do tada odgovori gostiju e-mailom ne stižu na novu adresu), (2) čišćenje domene `uzorita.hr` (compose/`.env`/`TenantDomain`/kod), (3) posebna odluka o uključivanju IMAP polla, (4) faza 5 (legacy objekti u bazi `postgres`).

### Čišćenje domene `uzorita.hr` — PRIMIJENJENO (2026-11-18, ~17:42–17:45 UTC, **PASS**)

Odluka vlasnika: `uzorita.hr` je namjerno napuštena. Primijenjeni su prethodno pripremljeni i **ponovno provjereni** diffovi (produkcijske datoteke i redak 7 bili su identični pripremljenim originalima). Nisu diranji: Channex/Booking.com postavke, Cloudflare DNS, stari Uzorita sandučići, legacy baza `postgres`, legacy Docker kontejneri, konfiguracije drugih projekata; bez Git operacija.

**Backup** (`/root/stay-domain-cleanup-backup/`, direktorij `0700`, datoteke `0600`, izvan Gita): `docker-compose.yml.20261118T174252Z.bak`, `env.20261118T174252Z.bak`, `rollout_uzorita_domains.py.20261118T174252Z.bak`, `tenantdomain-id7.20261118T174252Z.json`.

**Uklonjeno**
| Što | Detalj |
|---|---|
| `docker-compose.yml` | routeri `stay-uzorita-admin` i `stay-booking-uzorita` (13 linija, uključujući komentar); `stay-booking-uzorita-sibenik` netaknut (**identičan prepared verziji**, `cmp`) |
| `.env` (samo 2 retka, 4 promijenjene linije) | `booking.uzorita.hr` iz `DJANGO_ALLOWED_HOSTS`; `https://booking.uzorita.hr` iz `DJANGO_CSRF_TRUSTED_ORIGINS`; sve ostalo isto, prava `0644` nepromijenjena |
| `backend/apps/tenants/management/commands/rollout_uzorita_domains.py` | blok `legacy_domain` (stvarao je ponovno `booking.uzorita.hr`) i poruke o njemu; `py_compile` OK; modul se uspješno uvozi u Django okolini (bez DB-a); testova za tu naredbu nema (0). **Napomena:** kod je u imageu, a recreate je bio `--no-build`, pa promjena ulazi u promet tek pri sljedećem buildu imagea (running kontejneri koriste staru verziju naredbe; ona se ne pokreće) |
| Stay DB `tenants_tenantdomain` | redak **id 7** (`booking.uzorita.hr`, `custom_domain`, `is_primary=false`, `is_verified=true`, tenant 2, property 4). Prije brisanja: ponovno provjereni ID/naziv/tenant, 0 FK ovisnosti (Django `Collector` i `pg_constraint`), dry-run s rollbackom; zatim **jedna transakcija**, `DELETE` → `(1, {tenants.TenantDomain: 1})`. Primarna domena id 10 (`uzorita-sibenik.stay.hr`) netaknuta |

**Primjena:** `docker compose config -q` OK; recreate **samo** `web-booking` i `django` (`--no-deps --no-build --force-recreate`), redom; migracije nisu pokretane (samo postojeći no-op iz entrypointa: `migrate --check` bez neprimijenjenih migracija). Django `check` bez problema.

**Verifikacija**
| Provjera | Rezultat |
|---|---|
| `https://uzorita-sibenik.stay.hr/` (javno) | **200** (`admin.stay.hr/admin/login/` 200) |
| Tenant `uzorita` | `active`; domene: samo `uzorita-sibenik.stay.hr` (primarna) |
| Kontaktni e-mail | `rezervacije@uzorita-sibenik.stay.hr` (kursor 1, UIDVALIDITY 1795020730 netaknuti) |
| Podaci | brojevi redaka **svih 91 tablice** prije/poslije: jedina razlika `tenants_tenantdomain` 5 → 4 (sve tenante); rezervacije 1143, jedinice rezervacija 1249, smještajne jedinice 12, računi 311, fiskalizacije 1678 nepromijenjeni |
| Channex / eVisitor / WhatsApp | `IntegrationConfig` redci **identični** (ID, aktivnost, `updated_at`); `channel_manager` nepromijenjen. Channex stanje nije mijenjano (po zapisu u bazi `channex` redak je `is_active=true`; vlasnik ga opisuje kao „isključeno” — vjerojatno gašenje na razini procesa; nije dirano) |
| Traefik | API: **0 routera** za `booking.uzorita.hr`/`rooms.uzorita.hr`; jedini router s „uzorita” je `stay-booking-uzorita-sibenik@docker` (enabled); zahtjev na uklonjeni host vraća 404 iz Traefika |
| Ostali servisi | od Stay servisa recreate-ani samo `stay_django` i `stay_web_booking`; `celery-worker`, `celery-beat`, `web-reception`, `quede_web` nisu restartani. Uz to se u istom razdoblju sami promijenili `fiskal_otel_collector`, `gha-tablio-docker-runner`, `gha-tablio-runner` (poznate petlje rušenja, vidi korak 4 DKIM-a) |

**Odstupanja / napomene**
- `stay_web_booking` je neposredno nakon starta zabilježio 10 poruka „Failed to find Server Action … older or newer deployment”: uobičajeno kad otvoreni preglednici s prethodnog builda pogode novi kontejner (17:43:55–17:43:59Z); nije grešku aplikacije.
- `stay_celery_worker` bilježi `Received unregistered task` za dva Channex taska (`sync_channex_messages_for_upcoming_checkins`, `process_channex_booking_revisions_feed_periodic`) — **već postojeće stanje** (zadnji put 17:39:32Z, prije recreatea; worker nije dirnut), vezano uz Channex koji nije predmet ovog zahvata.
- `https://uzorita-sibenik.stay.hr/admin/` vraća 308 (preusmjeravanje), ne grešku.

**Rollback** (nije bio potreban): (1) vratiti `docker-compose.yml`, `.env` i `rollout_uzorita_domains.py` iz gornjih backupa (`cp -p`); (2) `docker compose up -d --no-deps --no-build --force-recreate web-booking django`; (3) vratiti redak: `INSERT INTO tenants_tenantdomain (id, domain, domain_type, is_primary, is_verified, created_at, updated_at, tenant_id, property_id) VALUES (7, 'booking.uzorita.hr', 'custom_domain', false, true, '2026-05-23 12:06:09.878458+02', '2026-05-24 10:09:02.884042+02', 2, 4);` (JSON backup retka je u istom direktoriju). Povrat nema praktičnog smisla jer `uzorita.hr` nije delegirana.

**Stanje:** aktivna Stay.hr konfiguracija više ne sadrži `booking.uzorita.hr`; `rooms.uzorita.hr` je već bio bez routera (legacy kontejneri zaustavljeni). Preostalo (svako uz odobrenje): ručna promjena kontakt e-maila u Booking.com extranetu/Channexu (vlasnik); opcionalno brisanje legacy compose labela i prazne Traefik dynamic datoteke; zasebna odluka o IMAP pollu; faza 5 (legacy objekti u bazi `postgres`, nakon promatranja).

## Preostale faze (nisu izvršene)

Faze 0–4 su izvršene (vidi gore). Preostaje:

- Faza 5 (uz izričito odobrenje, nakon razdoblja promatranja; nepovratno): čišćenje Uzorita objekata u bazi `postgres` i rola `stay_uzorita_ro`. Bazu `postgres` ne brisati.
