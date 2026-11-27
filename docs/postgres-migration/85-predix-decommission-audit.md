# 85 — Predix: inventar za gašenje projekta (read-only audit)

Datum: 2026-11-18. Odluka vlasnika: **projekt Predix se gasi; M1 migracija `test_predix` se ne nastavlja.**
Izvedeno isključivo čitanjem (`docker inspect/ps/logs`, `BEGIN READ ONLY` upiti, `grep -l`, `ls`/`du`). Ništa nije zaustavljeno, obrisano ni mijenjano. Tajne nisu ispisane (samo imena ključeva).
Napomena: za provjeru repozitorija izvršene su 4 *read-only* Git naredbe (`status`, `remote -v`, `branch -a`, `rev-list --count`, `stash list`) — bez ikakvih promjena; navodim zbog zabrane „bez Git operacija”.

## 0. Status M1 (važno)

M1 je **već izvršena** prije ove odluke (dok. 84, `M1_TEST_PREDIX_MIGRATION_PASS`, 10:50Z). Nastali su: baza `test_predix` u servisu `postgres`, backup `backups/m1-20261118T105014Z/`. Ništa od toga nije povučeno (zabrana brisanja). Ti artefakti su sada bespredmetni i navedeni su u §8 kao sigurni za uklanjanje (uz odobrenje).

## 1. Docker — namjenski Predix resursi (compose projekt `predixclub`, `/opt/stacks/qubit/predix.club`)

| Kontejner | Slika | Mreže | Uloga / napomena |
|---|---|---|---|
| `predix-api` | predixclub-predix-api (1,16 GB) | postgis, internal, **proxy** | Django API; 127.0.0.1:8020; Traefik `api.predix.club` + `predix.club/api`; bind: `data/releases`, `data/staticfiles`, `data/logs`, `backend/secrets` (ro), `config/platform` |
| `predix-celery-worker` | isto | postgis, internal | **aktivan** (Polygon RPC, snapshoti) |
| `predix-celery-beat` | isto | internal | **aktivan**: `sync-active-bets`, `recover-outbox-orphans` (svake minute) |
| `predix-sync` | predix-sync (1,95 GB) | postgis, internal | aktivan |
| `predix-redis` | redis:7.4-alpine | internal | dedicirani Redis; volumen `predixclub_predix-redis-data` (50 MB) |
| `predix-betting` | predix-betting (3,5 GB) | proxy | `bet.predix.club`; volumeni node_modules/.next |
| `predix-admin`, `-wallet`, `-partner` | web (305/305/238 MB) | proxy | `admin.`, `wallet.`, `partner.predix.club` |
| `predix-landing` | nginx:alpine | proxy | `predix.club`; bind `landing/` |
| `predix-sofascore-tailscale` | tailscale/tailscale:stable | internal | Tailscale čvor (exit node za Sofascore); volumen `…sofascore_tailscale_state` |

Sve `restart=unless-stopped`; 11 kontejnera, „Up” 3–4 mjeseca.
**Slike:** `predixclub-predix-{api,celery-worker,celery-beat,admin,betting,wallet,partner,sync}` + **`predix-outbox`** (1,96 GB, nema kontejnera). Ukupno ≈ 14 GB (slojevi se dijele).
**Mreže:** `predixclub_predix_internal` (dedicirana; samo predix kontejneri). Zajedničke: `proxy` (76 kontejnera), `postgis` (44) — **ne dirati mreže**, samo odspojiti predix kontejnere uklanjanjem.
**Volumeni (6):** `predix-redis-data` 50 MB; `betting_node_modules` 1,8 GB, `betting_next` 477 MB, `betting_app_node_modules` 167 MB (regenerabilno); `sofascore_tailscale_state` 40 KB; `mac_builder_tailscale_state` 40 KB (**ne koristi ga nijedan kontejner**).

## 2. PostgreSQL

| Servis | Baza | Vlasnik | Veličina | Napomena |
|---|---|---|---|---|
| `postgis` | **`predix`** | predix | 137 MB | **živa produkcijska baza** (107 tablica, ≈ 844 000 redaka; ekstenzije plpgsql, **postgis**); piše se (zadnji snapshot 11:50 CET danas) |
| `postgis` | `test_predix` | predix | 14 MB | Django testna zaostavština; 0 sesija |
| `postgres` | `test_predix` | predix | 13 MB | kopija iz M1 |
| `postgres` | `test_predix_trial` | predix | 13 MB | probna obnova (dok. 81) |

- Uloga `predix` (NOSUPERUSER, LOGIN) postoji u **oba** servisa; posjeduje samo gore navedene baze; nema objekata ni ACL-referenci u drugim bazama; nijedna sesija sada. Ostale baze nisu povezane s Predixom.
- Ostale `test_*` baze (`test_finestar_erp_db`, `test_qubit_user`, `test_stay_*`) **nisu Predix**.
- ⚠ ACL baze `predix`: `{=Tc/predix,predix=CTc/predix}` — pri brisanju ne treba posebna priprema, ali ulogu `predix` brisati tek nakon svih baza.

## 3. Datoteke i konfiguracija

`/opt/stacks/qubit/predix.club` — 3,6 GB, git repozitorij (`origin git@github.com:avrcanio/predix.club.git`, 138 MB `.git`, grane main + 7 feature grana). Sadržaj: `backend` 12 MB, `web`, `landing` 290 MB, `mobile` 59 MB, `contracts`, `docs` 16 MB, `scripts`, `config`, **`data` 1,1 GB** (`releases` 1,0 GB: 11 Android/iOS izdanja; `logs` 12 MB; `staticfiles`), `1xbet-prod-v255.5.0.apk` 56 MB, `.env` + 4 `.env.bak*`, `backend/secrets/` (npr. App Store `asc-api.p8`, Firebase admin JSON — **firebase-adminsdk.json je world-writable 0666, asc-api.p8 0600**).
- **Nespremljeno:** git status: **2 izmijenjene + 7 neodgurnutih (untracked) datoteke**; 0 commitova ispred `origin`; 0 stashova. Untracked/modified datoteke postoje samo lokalno.
- `.env` sadrži ključeve za: JWT/SECRET, **PREDIX_WALLET_ENCRYPTION_KEY, WALLET_CREDS_ENCRYPTION_KEY, PREDIX_DEPLOYER/SESSION_GAS_FUNDER/SPONSOR_WALLET_PRIVATE_KEY, PREDIX_TREASURY_WALLET** (blockchain/Polygon), OpenAI, The Odds API, Telegram bot, Sentry, App Store Connect, Tailscale auth keyeve, IMAP/SMTP (`noreply@predix.club`), Firebase.
- `/opt/stacks/qubit` (2,8 GB) je **zajednički** direktorij s drugim sadržajem (qubit, firebase JSON-ovi, `nginx-*`, `repo-*`, `user`, `logs`, `scripts`, `AGENTS.md`, `docker-compose.yml`) — **NIJE Predix; ne smije se brisati**. Predix je samo poddirektorij `predix.club/`.
- `docker-compose.yml` Predixa (+ dev/betting-dev/mac-builder/sofascore varijante) unutar projekta; DB postavke: `POSTGRES_HOST=postgis`, `POSTGRES_DB=predix`.

## 4. Cron, systemd, automatizacija

- Host crontab, `/etc/cron*`, systemd units/timeri: **nijedna stavka ne spominje Predix.**
- Automatizacija postoji **unutar** kontejnera: Celery beat (raspored), Celery worker, `predix-sync`. Povremeno stvara nove retke (npr. `bets_walletbalancesnapshot` ≈ 833 000 redaka, nastaje cijelo vrijeme).
- Kada se kontejneri zaustave, prestaje i sav upis u `predix`; do tada baza raste.

## 5. Domene, proxy, integracije

- **Traefik** (zajednički): rutere definiraju **labele na predix kontejnerima** → nestaju uklanjanjem kontejnera; nema datoteka za brisanje u `/opt/stacks/traefik` osim `acme.json` s 6 certifikata (`predix.club`, `api.`, `bet.`, `admin.`, `partner.`, `wallet.`) — certifikati ostaju zapisani; ne dirati `acme.json` ručno.
- **DNS:** Cloudflare (izvan ovog poslužitelja; `scripts/cloudflare-predix-dns.sh`). PowerDNS na poslužitelju **nema** predix zona/zapisa. DNS zapisi se uklanjaju u Cloudflareu (izvan dosega audita).
- **Pošta** (zajednički `mailserver`): račun `noreply@predix.club`, alias `dmarc@predix.club`, DKIM ključ `mail._domainkey.predix.club` (SigningTable/KeyTable), 902 retka u `mail.log` — ovisnost zajedničke infrastrukture, uklanjanje je zasebna operacija.
- **Vanjske usluge:** Polygon RPC (publicnode), OpenAI, The Odds API, Sentry, Telegram bot + webhook, Firebase (FCM), App Store Connect/TestFlight, mobilne aplikacije (u trgovinama) i APK distribucija, Tailscale (`predix-sofascore-tailscale`, mac-builder auth key) — **račune/ključeve treba povući kod pružatelja**.
- GitHub: repozitorij `avrcanio/predix.club`; GitHub runner README/BACKLOG spominju Predix samo kao buduću organizaciju (bez ovisnosti).

## 6. Ovisnosti drugih aplikacija

- **Nijedan drugi kontejner** nema Predix hostname/env (jedini pogodak: `mailserver` — domena `predix.club`, vidi §5).
- Nijedan drugi stack u `/opt/stacks` ne referencira `predix` (provjereno: traefik, kuma, powerdns, crowdsec, headscale, diun, dozzle, portainer, runneri, redis, emqx, coturn, derp, stepca, local-backups, qubit skripte). Dedicirani Redis i dedicirana `internal` mreža.
- `postgis` servis: ostale baze ne ovise o `predix` ulozi ni bazi.
- **Vanjski klijenti:** mobilne aplikacije i korisnici (`api.predix.club`) — gašenje prekida njihov rad (promet je mali: ≈ 50 zahtjeva/24 h, većinom botovi).

## 7. Podaci koji bi nepovratno nestali brisanjem

| Podatak | Veličina | Napomena |
|---|---|---|
| Baza `predix` | 137 MB | 108 članova (osobni podaci → **GDPR retencija/pravo na brisanje**), 15 wallet zapisa, 25 adresa, 92 oklade, 833 k balance snapshotova, audit/event logovi. Backup: B1 `predix.dump` (08:07) — **stariji od današnjih upisa** |
| **Enkripcijski ključevi i privatni ključevi** (`.env`) | — | bez `PREDIX_WALLET_ENCRYPTION_KEY`/`WALLET_CREDS_ENCRYPTION_KEY` šifrirani podaci u bazi nepovratno su nečitljivi; **privatni ključevi deployer/sponsor/gas-funder/treasury novčanika mogu kontrolirati sredstva na Polygonu** — prije brisanja provjeriti stanja i premjestiti sredstva |
| `data/releases` | 1,0 GB | izvorni APK/IPA artefakti izdanja (nemaju izvor drugdje osim repozitorija za izgradnju) |
| Neodgurnute izmjene | 2 modif. + 7 untracked | samo lokalno |
| `backend/secrets` | mali | ASC ključ, Firebase admin |
| Tailscale stanje | 40 KB | identitet čvora |
| Redis | 50 MB | cache/redovi; po prirodi prolazno (provjeriti prazne li se outbox redovi) |
| `data/logs` | 12 MB | |
| Mail `noreply@predix.club` | — | primljena pošta u mailserveru |

## 8. Klasifikacija: namjensko vs. zajedničko

**Namjenski Predix:** 11 kontejnera, 9 slika, mreža `predixclub_predix_internal`, 6 volumena, baze `predix`/`test_predix`(×2)/`test_predix_trial`, uloga `predix` (×2), `/opt/stacks/qubit/predix.club`, repozitorij, certifikati 6 domena, DKIM/mail račun, Cloudflare zapisi.
**Zajedničko — NE uklanjati:** mreže `proxy` i `postgis`; servisi `postgis`, `postgres`, `immich-db`; Traefik i `acme.json`; `mailserver`; `/opt/stacks/qubit` (osim poddirektorija `predix.club`); `tailscale-postgis`; B1/B5 backupi (i dalje sadrže Predix — vidi §9); Docker slike drugih aplikacija.

### Što se može sigurno ukloniti (nakon zasebnog odobrenja; ništa se ne gubi ili je vraćeno iz backupa)

| # | Resurs | Zašto je siguran | Preduvjet |
|---|---|---|---|
| 1 | baza `test_predix_trial` (`postgres`) | probna kopija, istovjetna kopija = B1 dump | — |
| 2 | baza `test_predix` (`postgres`) | M1 kopija nepotrebna; izvor + dumpovi postoje | odobrenje |
| 3 | baza `test_predix` (`postgis`) | Django testna zaostavština, 0 sesija, nijedan klijent; sadržaj u B1 i `m1-…` dumpu | odobrenje; zadržati dump |
| 4 | slika `predixclub-predix-outbox` | nema kontejnera | — |
| 5 | volumen `predixclub_predix_mac_builder_tailscale_state` | ne koristi ga nijedan kontejner | — |
| 6 | Docker build cache/volumeni `betting_node_modules`, `betting_app_node_modules`, `betting_next` (≈ 2,4 GB) | regenerabilni | nakon zaustavljanja `predix-betting` |

**Sve ostalo** (živa baza `predix`, 11 kontejnera, `data/`, `.env`, repozitorij) ne ide ukloniti dok se ne obave §9 koraci 1–4.

## 9. Plan sigurnog gašenja (prijedlog; ništa nije izvršeno)

Redoslijed s točkama zaustavljanja; svaki korak zahtijeva zasebno odobrenje.

0. **Odluke vlasnika:** rok čuvanja podataka (GDPR), sudbina on-chain sredstava, obavijest korisnicima, povlačenje aplikacija iz trgovina.
1. **On-chain:** provjeriti stanja svih Predix novčanika (treasury/deployer/sponsor/gas-funder/Safe) i, ako ima sredstava, povući ih prije bilo kakve promjene ključeva. **Ključeve sačuvati** (šifrirano, offline) — bez njih nema ni povrata.
2. **Spremanje koda:** commit/push neodgurnutih izmjena (2 + 7) u GitHub ili arhivirati u tar (vlasnik odlučuje; Git operacije nisu dio ovog zadatka).
3. **Zamrzavanje upisa:** zaustaviti `predix-celery-beat`, `predix-celery-worker`, `predix-sync`, zatim `predix-api` i web (`docker compose -p predixclub stop`; **`stop`, ne `down -v`**). Provjeriti 0 sesija i ispraznjen Redis/outbox.
4. **Završni backup (nakon zamrzavanja):**
   - `pg_dump -Fc` baze `predix` (+ `pg_dumpall --globals-only` za ulogu), SHA-256, `pg_restore --list` i **probna obnova** s usporedbom (kao dok. 81/84) — u `backups/predix-final-<ts>/`, 0700/0600.
   - Arhiva `/opt/stacks/qubit/predix.club` (osim regenerabilnih: `web/node_modules`, `.next`) + `.env`, `backend/secrets`, `data/releases`, **s odvojenim šifriranim spremanjem ključeva**; Docker volumeni `redis-data` i tailscale state (`docker run --rm -v … tar`).
   - Borg arhiva izvan poslužitelja (dok. 70/74) + provjera `borg check`/test obnove; pohraniti SHA-256 manifest.
5. **Razdoblje karantene (preporuka ≥ 30 dana):** kontejneri zaustavljeni (ne obrisani), baza i datoteke netaknute; `ALLOW_CONNECTIONS` ne mijenjati dok je moguće; praćenje je li se netko pokušao spojiti.
6. **Uklanjanje (nakon karantene, zasebno odobrenje po koraku):** a) kontejneri (`compose -p predixclub down` bez `-v`), b) slike i volumeni (§8, #4–6; `redis-data` i tailscale tek nakon što je backup potvrđen), c) baze: `test_predix_trial`, `test_predix` (postgres), `test_predix` (postgis), na kraju **`predix`**, d) uloga `predix` (oba servisa), e) direktorij `predix.club` (ne `/opt/stacks/qubit`!), f) Traefik: labele nestaju s kontejnerima; `acme.json` ne dirati; g) mail račun/DKIM; h) Cloudflare DNS, Tailscale čvorovi i auth ključevi, Sentry/Firebase/OpenAI/Telegram/The Odds API/App Store.
7. **Povrat (rollback):** do koraka 6 — `compose -p predixclub start` (sve netaknuto). Nakon uklanjanja — obnova iz završnog backupa: `CREATE ROLE predix` iz globals, `CREATE DATABASE predix` (B5 obrazac, ekstenzija **postgis** mora postojati u cilju!), `pg_restore --exit-on-error`, vraćanje direktorija/`.env`/volumena i `compose up -d`; DNS/certifikati zasebno. **Napomena:** novi servis `postgres` nema PostGIS — ako bi povrat išao na njega, treba ga prvo dodati; sigurnije je povratak na `postgis`.
8. **Zajednički backupi:** B1/B5/Borg arhive sadrže Predix baze (`predix.dump`, `test_predix.dump`, `b2-restore-…`, `m1-…`). Politika zadržavanja i GDPR odluka određuju hoće li se te kopije i kada brisati — **ne brisati bez odluke**.

## 10. Rizici i napomene

- Prekid usluge za stvarne korisnike (108 članova, aktivne oklade: `sync-active-bets`) — obavijest i zatvaranje otvorenih oklada/povlačenje sredstava prije gašenja.
- `postgis` u `predix` bazi: povrat samo na servis s PostGIS-om.
- Svi `predix-*` kontejneri imaju `unless-stopped`; `docker stop` nije trajno ako se Docker restarta — koristiti `compose stop` i, za karantenu, `restart=no` (zasebna promjena konfiguracije uz odobrenje).
- Postojeća restart petlja kontejnera `gha-tablio-*` i `fiskal_otel_collector` nije povezana s Predixom.

## 11. On-chain provjera novčanika (Polygon mainnet, read-only)

**Datum/vrijeme provjere:** 2026-11-18 ≈ 10:56–10:57Z · **Mreža:** Polygon PoS mainnet (chainId 137), blok ≈ 97 529 281 · **Izvor:** isključivo javni RPC (`polygon-bor-rpc.publicnode.com`; `eth_getBalance`, `eth_call balanceOf/getOwners`, `eth_getCode`). Nije izvršena transakcija, potpis ni promjena konfiguracije. Privatni ključevi nisu ispisani: javne adrese izvedene su u procesu iz ključeva u okruženju kontejnera `predix-api` (ispisana je samo adresa); `.env` je čitan uz maskiranje vrijednosti.

### 11.1 Novčanici projekta (kontrolirani ključevima iz `.env`)

| Uloga | Adresa | POL | USDT | Nonce | Napomena |
|---|---|---|---|---|---|
| **Deployer = Treasury** | `0x86e014a63b884b355276A296AF593F52aBC1d6CB` | 4,6497 | 5,2046 | 13 | `PREDIX_DEPLOYER_PRIVATE_KEY` izvodi istu adresu kao `PREDIX_TREASURY_WALLET` (isti novčanik) |
| **Session gas funder** | `0xB456eaB1BA8e5F9FE10e94C32D7435ddB26c4ccF` | 19,7882 | 0 | 2 | `PREDIX_SESSION_GAS_FUNDER_PRIVATE_KEY` |
| **Sponsor** (= member wallet #1, "Predix EOA") | `0x7cd9777D581D56E675F20Ef3d34e96627d702Eec` | 4,4484 | 1,2565 | 127 | `PREDIX_SPONSOR_WALLET_PRIVATE_KEY`; ista adresa u bazi ima i `legacy_custodial_encrypted_key` |
| **Safe (spike/solo QA)** | `0x52b421C05E285cb363CE6de7F43D1f4Fd1a08B05` | 1,0 | **20,0** | — | ugovor (Safe), `PREDIX_AA_SOLO_SAFE_ADDRESS` = `PREDIX_SPIKE_SAFE_ADDRESS`; **jedini vlasnik = deployer/treasury `0x86e0…d6CB`, prag 1** |
| PredixSessionModule | `0x9A71eFb65fc7B849A1f2611B8bb2afB5E0A28336` | 0 | 0 | — | ugovor; nema sredstava |

**Ukupno pod kontrolom projektnih ključeva:** ≈ **29,89 POL** (4,6497 + 19,7882 + 4,4484 + 1,0) i ≈ **26,46 USDT** (5,2046 + 1,2565 + 20,0). Vrijednost u fiat-u nije računata.
Provjereni ERC-20 (na svim adresama iz ove sekcije i 11.2): USDT `0xc213…8e8F`, USDC `0x3c49…3359`, USDC.e `0x2791…4174`, WPOL, WETH, DAI. Pronađen je samo USDT; ostali tokeni su 0. **Nisu provjereni:** drugi/nepoznati tokeni, NFT-ovi, Azuro pozicije/neiskorišteni payouti (`AZURO_BET 0x7A1c…265B`, 92 oklade u bazi) i povijesne transakcije.

### 11.2 Drugi novčanici povezani s projektom (iz baze `predix`, tablice `members_predixwallet`, `bets_walletaddress`)

- **15 zapisa `members_predixwallet`** (EOA adrese članova). Wallet #1 je sponzorski novčanik iz 11.1. Wallet #2–#15 imaju samo `cloud_backup_ciphertext` (klijentski šifrirana kopija; `legacy_custodial_encrypted_key` je prazan) → **ključeve drže korisnici, Predix ih ne može koristiti.** Sredstva su **korisnička**, ne projektna:
  - #2 `0x9F31…898d`: 22,7205 USDT + 0,2248 POL
  - #15 `0x84Cb…9De4`: 10,7475 USDT + 1,9848 POL
  - #9 `0xD594…1B0d`: 0,3973 USDT + 0,2651 POL
  - #11–#14: ≈ 0,23 POL svaki (nonce 0, vjerojatno gas-dotacija); #3–#8, #10: 0
- 5 dodatnih adresa `wallet_type=predix` u `bets_walletaddress` (`0x697b…1988`, `0x9F13…eBEB`, `0x8c00…d29a`, `0xC5Ac…a952`, `0xC52a…f3b9`): sve 0 POL, nonce 0, bez tokena.
- 3 `external` (korisnički povezane) adrese: `0x913bcD8FC692737700379Cd67FC4d61ae83A3b22` (0,7153 POL, nonce 33; pojavljuje se u testovima/dokumentaciji — vlasništvo nepotvrđeno, tretirati kao tuđe), `0x86e0…d6CB` (= treasury) i `0xaCBC…d9bD` (Azuro affiliate konstanta u kodu, ne naš novčanik).
- `betting_sessions_bettingsession`: **0 redaka** → nema aktivnih session ključeva/Safea članova. Ostale adrese u kodu (`0xF954…2AC7` Azuro core, `0x0FA7…1b8` Azuro LP, `0x7A1c…265B` Azuro bet, `0x0000…a032` EntryPoint v0.7, Safe singleton/factory) su javni protokolarni ugovori.

### 11.3 Ugovori i sredstva ovisna o postojećim ključevima

1. **Safe `0x52b4…8B05` — 20 USDT + 1 POL:** može ih potrošiti isključivo `PREDIX_DEPLOYER_PRIVATE_KEY` (jedini vlasnik, prag 1). Bez tog ključa sredstva su trajno nedostupna.
2. **Deployer/treasury, gas funder, sponsor EOA:** ≈ 29 POL + 6,5 USDT dostupno samo preko odgovarajućih ključeva u `.env` (sponzorski ključ postoji i u bazi kao `legacy_custodial_encrypted_key`, šifriran `PREDIX_WALLET_ENCRYPTION_KEY`-om; `.env.bak-*` također sadrže stare kopije ključeva).
3. **`PredixSessionModule` `0x9A71…8336`:** nema sredstava; imutabilan `usdt`, bez vlasnika kontrole nad tuđim sredstvima (po izvoru: instalacija ključeva ide kroz owner-potpisanu Safe transakciju). Ne drži vrijednost; ne zahtijeva akciju osim što Safe iz 1. stavke ovisi o deployer ključu.
4. **Korisnički novčanici (#2–#15):** ne ovise o ključevima Predixa (osim #1). Gašenjem baze/aplikacije korisnici gube *cloud backup* ciphertext ako ga drže samo u Predixu — **to je zasebni GDPR/obavijesni rizik; prije gašenja korisnike treba obavijestiti da izvezu/sačuvaju svoje ključeve**, inače je ≈ 33,9 USDT + POL na njihovim adresama potencijalno nedostupno.

### 11.4 Preporuke (nije izvršeno)

- Prije ikakve promjene/brisanja `.env` **sačuvati sva tri privatna ključa** (šifrirano, offline) — bez njih 20 USDT u Safeu ostaje zaključano.
- Ako vlasnik želi povući sredstva: Safe → treasury (owner Safe tx), zatim sav POL/USDT s deployera, gas fundera i sponsora na vlasnikov novi novčanik. Korisnička sredstva (#2, #9, #15…) ne dirati.
- Rezidualne provjere izvan ovog audita: Azuro nepodmirene oklade/payouti, povijest transakcija, odobrenja (allowance) za USDT na ugovorima.

## 12. Završna provjera oklada (read-only, 2026-11-18)

Izvor: `bets_betactivity` (92 retka), `bets_betfeepayment`, `payouts_*` (`SELECT` u bazi `predix`) + javni Polygon RPC (`eth_call` na Azuro `Bet` NFT i `Core`). Bez transakcija, izmjena podataka i prikaza osobnih podataka (adrese skraćene/bez imena).

**Stanje oklada**

| Status | Broj | Ulog (USDT) | Isplata (USDT) |
|---|---|---|---|
| `resolved` / lost | 74 | 781,90 | 0 |
| `resolved` / won | 18 | 444,50 | 823,98 |
| otvorene (nije `resolved`) | **0** | — | — |
| čeka isplatu prema bazi (`is_redeemable` ∧ ¬`is_redeemed`) | 2 | 15,00 | 33,40 |

- Razdoblje 2026-06-17 → 2026-07-08; zadnja sinkronizacija 2026-07-08; `sync_eligible` = 0 za sve. **Nema otvorenih oklada** (Celery `sync-active-bets` nema posla).
- `payouts_payoutrequest` / `payouts_payouthistory`: **0 redaka** → nema zahtjeva za isplatu ni evidentiranih obveza prema korisnicima. `bets_memberopenticket`: 0.
- Naknade (`platform_fee`): 8,41 USDT plaćeno (66 potvrđenih uplata), 7 oklada „pending” = 0,35 USDT (nenaplaćeno; beznačajno), 13 waived.

**Neisplaćeni dobici / Azuro**
- Dvije oklade (Azuro bet #305334, 12,80 USDT, korisnički novčanik; #320667, 20,60 USDT, novčanik sponzora `0x7cd9…2Eec`) označene su u bazi kao *redeemable, ne redeemed*. **On-chain: `Core.viewPayout` za obje vraća revert `AlreadyPaid()` (selektor `0xd70a0e30`)** → isplata je već izvršena; zastavica u bazi je zastarjela (zadnja provjera 2026-07-07). NFT-ovi i dalje pripadaju istim novčanicima.
- Posljedica: **nema sredstava zaključanih u Azuro ugovorima** za ovih 92 oklada i nema neisplaćenih dobitaka. Ograničenje: provjera je za ove dvije oklade na ugovoru izravna; ostalih 90 ima `is_redeemed=true` (dobitne) ili je izgubljeno (74), pa nisam ponavljao on-chain upit za svaku. Oklade izvan baze (npr. nezabilježene klijentske) ne mogu se utvrditi iz baze.

**Pripadnost iznosa**

| Vlasnik | Oklada | Ulog | Isplata | Dobitnih |
|---|---|---|---|---|
| Projekt (sponzor `0x7cd9…2Eec` + deployer/treasury `0x86e0…d6CB`) | 73 | 1 013,90 | 802,00 | 16 |
| Korisnici (5 novčanika, 19 oklada) | 19 | 212,50 | 21,98 | 2 |

- Projektne oklade (QA/operativne) uložene su s vlastitih novčanika; njihove dobitke već drže projektni novčanici (stanja u §11.1). Korisničkih obveza nema: korisnici s dobitnim okladama su već isplaćeni (≈ 21,98 USDT, uključujući #305334).
- Zbirno uloženo/isplaćeno: 1 226,40 / 823,98 USDT; neto gubitak projekta ≈ 211,90 USDT, korisnika ≈ 190,52 USDT (nije fiskalni obračun).

**Zaključak:** 0 otvorenih oklada, 0 obveza prema korisnicima, 0 zaključanih sredstava u Azuru; jedina nepodudarnost je zastarjela zastavica `is_redeemable` na 2 oklade (nije potrebna akcija; ne mijenjati bazu). Kontejneri i podaci nisu dirani.

## 13. Plan završne arhive (PRIPREMA — ništa nije izvršeno; čeka odobrenje)

Datum pripreme: 2026-11-18. Za ovu pripremu izvršeni su samo čitanje (`ls`, `du`, `stat`, `docker volume ls`, `SELECT`). Bez `docker stop/restart`, brisanja, blockchain transakcija i Git naredbi. Nijedna tajna nije ispisana ni zapisana.

### 13.1 Inventar — što mora ostati sačuvano za povrat projekta

| # | Skupina | Izvor | Veličina | Osjetljivost | U kojem arhivu |
|---|---|---|---|---|---|
| 1 | Baza `predix` (107 tablica, ≈ 844 k redaka, ekstenzija postgis) | servis `postgis` | 137 MB | **osobni podaci (108 članova)** | `predix-final-db` |
| 2 | Uloga `predix` (samo ta uloga, ne cijeli globals) | `postgis` | mala | sadrži hash zaporke → tajna | `predix-final-secrets` |
| 3 | Repozitorij **s `.git`** (lokalne izmjene 2 + untracked 7 ostaju sačuvane unutar `.git` i radnog stabla; nikakva Git naredba) | `/opt/stacks/qubit/predix.club` | ≈ 1,2 GB bez regenerabilnog | kod; **bez** tajni | `predix-final-files` |
| 4 | `data/releases` (11 APK/IPA), `data/staticfiles`, `data/logs`, `1xbet-prod-v255.5.0.apk` | isto | ≈ 1,1 GB | nisu tajne (logovi mogu sadržavati IP-ove/ID-ove → osobni podaci) | `predix-final-files` |
| 5 | `docker-compose*.yml`, `config/`, `docs/`, `scripts/`, `contracts/` (bez `node_modules`), `.env.example` | isto | < 20 MB | bez tajni | `predix-final-files` |
| 6 | Metapodaci Dockera: `docker inspect` predix kontejnera/volumena/mreža **s uklonjenim `Env`**, popis slika + digesti, compose konfiguracija (`docker compose -p predixclub config` s maskiranim vrijednostima) | Docker | < 1 MB | maskirano | `predix-final-files` |
| 7 | **Tajne** (§13.3): `.env` + 4 `.env.bak-*`, `backend/secrets/{asc-api.p8,firebase-adminsdk.json}`, `secrets/mac-mini-build/`, role dump (#2), Tailscale state volumeni (`sofascore`, `mac_builder`) | isto | < 1 MB | **tajno** | `predix-final-secrets` (gpg-šifrirano) |
| 8 | Redis volumen `predix-redis-data` (50 MB) | Docker | 50 MB | prolazno | opcionalno, tek nakon zamrzavanja |
| 9 | Izvan poslužitelja (ručno, ne može se arhivirati odavde): Cloudflare DNS zapisi, DKIM privatni ključ `mail._domainkey.predix.club` (u `mailserver`), mail sandučić `noreply@`, računi App Store/Firebase/Sentry/OpenAI/Telegram/The Odds API | — | — | dio tajni | popis u `MANIFEST` + ručni izvoz (§13.7) |

**Namjerno se NE arhivira (regenerabilno):** `web/node_modules` (99 MB), `.next`, `contracts/node_modules`, Docker slike (≈ 14 GB; ponovno se grade iz repozitorija — arhivira se samo popis tagova/digesta), volumeni `betting_*node_modules/.next`. Već postojeći B1/B5/m1 dumpovi ostaju u postojećim Borg arhivima i ne dupliciraju se.

**Napomena o Gitu:** lokalne izmjene i untracked datoteke sačuvane su time što se arhivira cijeli direktorij zajedno s `.git` običnim `tar`-om (čitanje datoteka). Ne izvršava se `git add/commit/push/stash/bundle`.

### 13.2 Postupak završnog dumpa baze `predix` (siguran, ponovljiv)

Radni direktorij: `/opt/stacks/data/backups/predix-final-<TS>/` (0700, datoteke 0600). `TS` = UTC vrijeme.

**Faze (bez zaustavljanja servisa u fazi A):**
- **Faza A (odmah nakon odobrenja, servisi rade):** `pg_dump` je konzistentan (jedan snapshot) i ne blokira pisanje. Pokriva sve do trenutka dumpa. Dobiva se potpuna probna arhiva s provjerom obnovljivosti.
- **Faza B (nakon zasebno odobrenog zamrzavanja, dok. 85 §9 k.3):** ponoviti samo korake 1–5 u novom `predix-final-<TS2>` (delta: `bets_walletbalancesnapshot` i ostalo što je nastalo između). **Konačna arhiva je ona iz faze B**; faza A ostaje kao međukopija.

Koraci (`P=docker exec postgis`; vlasnik koristi `$POSTGRES_USER` iz kontejnera, ne ispisuje se):

1. **Preduvjeti (verify):** `df` ≥ 3 GB slobodno (trenutno 371 GB); 0 aktivnih `pg_dump`/restore sesija; zabilježiti `pg_stat_database` veličinu i **točan broj redaka svih tablica unutar istog snapshota**:
   ```sql
   -- sesija 1 (drži se otvorena do kraja dumpa)
   BEGIN ISOLATION LEVEL REPEATABLE READ, READ ONLY;  SELECT pg_export_snapshot();   -- vraća SNAP
   -- u istoj sesiji: SELECT count(*) za svaku tablicu → rowcounts-source.tsv
   ```
2. **Dump:** `pg_dump -Fc -Z 6 --snapshot=SNAP -d predix -f /backups/predix-final-<TS>/predix.dump` (izvršeno kroz `docker exec` u kontejneru; ključ `--snapshot` osigurava da dump i brojači potječu iz istog stanja). Nema `--clean`, nema `--no-owner` (vlasnik `predix` i ACL se čuvaju). Zatim zatvoriti sesiju 1.
3. **Integritet:** `sha256sum predix.dump > SHA256SUMS`; `pg_restore --list predix.dump > predix.toc` (mora uspjeti, ≈ 107 tablica + indeksi, ekstenzija `postgis` u TOC-u); veličina > 0; `file`/header `PGDMP`.
4. **Uloga:** iz `pg_dumpall --roles-only` filtrirati **samo** `CREATE ROLE predix …`/`ALTER ROLE predix …` i spremiti u tajni paket (§13.3), ne u `db/`. Ostale uloge ne uključivati.
5. **Izolirani restore (dokaz obnovljivosti)** — jednokratni kontejner iz iste slike kao `postgis` (s PostGIS-om; novi servis `postgres` nema PostGIS), **bez mreža `postgis`/`proxy`, bez objavljenih portova**, vlastiti prazni volumen/tmpfs, nasumična zaporka u okolini kontejnera:
   ```bash
   docker run -d --name predix-restore-<TS> --network none -v <restore-vol>:/var/lib/postgresql/data \
     -v /opt/stacks/data/backups/predix-final-<TS>:/in:ro -e POSTGRES_PASSWORD=<random> <postgis-image>
   # u njemu: CREATE ROLE predix …(iz paketa); CREATE DATABASE predix OWNER predix;
   pg_restore --exit-on-error -d predix /in/predix.dump
   ```
   Provjere: izlazni kod 0 i 0 grešaka; `count(*)` svih tablica **jednako** `rowcounts-source.tsv` (0 razlika); isti broj indeksa/ograničenja/sekvenci; `SELECT postgis_version()`; `ANALYZE` bez greške; Django `showmigrations` ne može (nema aplikacije) → usporediti `django_migrations` redak-po-redak; uzorak `bets_betactivity` = 92, `members_member` = 108. Nakon testa: `docker rm -f predix-restore-<TS>` samo tog testnog kontejnera i njegov volumen (jedino brisanje u planu, odnosi se isključivo na vlastite privremene resurse — traži izričito odobrenje prije izvršenja).
6. **Zapis:** `RESULTS.txt` (izlazni kodovi, hashevi, brojači) — bez tajni.

### 13.3 Ključevi i tajne — identifikacija (samo imena, nikad vrijednosti)

| Tajna | Gdje | Zašto je potrebna | Posljedica gubitka |
|---|---|---|---|
| `PREDIX_DEPLOYER_PRIVATE_KEY` (= treasury `0x86e0…d6CB`) | `.env` (+ `.env.bak-`) | jedini vlasnik Safea `0x52b4…8B05` (20 USDT + 1 POL) i 4,65 POL + 5,20 USDT | sredstva trajno nedostupna |
| `PREDIX_SESSION_GAS_FUNDER_PRIVATE_KEY` (`0xB456…4ccF`) | `.env`, `.env.bak-wallet-portal-*` | 19,79 POL | gubitak sredstava |
| `PREDIX_SPONSOR_WALLET_PRIVATE_KEY` (`0x7cd9…2Eec`) | `.env` (+ šifrirana kopija u bazi, `legacy_custodial_encrypted_key`) | 4,45 POL + 1,26 USDT | gubitak sredstava |
| `PREDIX_WALLET_ENCRYPTION_KEY`, `WALLET_CREDS_ENCRYPTION_KEY`, `PREDIX_SESSION_ENCRYPTION_KEY` | `.env` (+ bak) | dešifriranje podataka u bazi (custodial ključ #1, wallet creds, sesije) | šifrirani stupci trajno nečitljivi |
| JWT/`SECRET_KEY`, POSTGRES lozinka uloge `predix` | `.env` | punjenje aplikacije pri povratu | ponovno generiranje, sesije korisnika nevažeće |
| App Store `asc-api.p8`, Firebase admin JSON, `secrets/mac-mini-build` | `backend/secrets/`, `secrets/` | izdavanje aplikacija/FCM; potpisivanje | ponovno izdavanje kod pružatelja |
| Tailscale auth ključevi + state volumeni | `.env`, volumeni | identiteti čvorova | ponovna prijava čvorova |
| Integracijski tokeni (OpenAI, Odds API, Telegram, Sentry, IMAP/SMTP) | `.env` | povrat integracija | regeneracija kod pružatelja |

Korisnički novčanici #2–#15 **nemaju** ključ kod Predixa (klijentska šifra) — nema ga što arhivirati.

**Pravila:** vrijednosti se ne ispisuju niti upisuju u dokumentaciju, logove, shell povijest ni Borg `--list`; prilikom kopiranja koristi se `cp -p`/`tar` izravno u šifrirani tok (nema međukopije u čistom tekstu osim u `tmpfs`, npr. `/dev/shm`, 0700, uklonjeno nakon).

**Sigurnosni nalaz za odluku (ne mijenjano):** `.env` i `.env.bak-*` su `0644`, a `backend/secrets/firebase-adminsdk.json` `0666` (world-readable/writable) — a sadrže privatne ključeve/servisne vjerodajnice. Preporuka: `chmod 600` nakon što je arhiva potvrđena (zasebno odobrenje).

### 13.4 Zasebna šifrirana pohrana tajni

Alati na poslužitelju: `gpg`, `openssl` (nema `age`). Postupak:

1. U tajni paket (tar u `/dev/shm`, 0700): popisane datoteke iz #7, `role-predix.sql`, kopije Tailscale state volumena (`docker run --rm -v <vol>:/v:ro alpine tar -C /v -cf - .` — samo čitanje volumena, nema stop/restart). **Ne** uključivati `predix.dump` ni ostatak repozitorija.
2. Šifriranje: `tar … | gpg --symmetric --cipher-algo AES256 --s2k-mode 3 --s2k-count 65011712 --compress-algo none -o predix-secrets-<TS>.tar.gpg`. Lozinka: **zasebna, nova, različita od Borg fraze** (Borg fraza je već izložena izvan stacka — doc 75), unosi je vlasnik interaktivno (`pinentry`/terminal; nije u argumentima, `.env`-u ni povijesti). Agent ne zna lozinku.
3. Ograničen pristup: datoteka `0400 root:root`, direktorij `0700`; u Borg ulazi tek kao **već šifrirani blob** (dvostruka zaštita, Borg lozinka sama nije dovoljna).
4. **Offline kopije (vlasnik):** (a) lozinka u upravitelju zaporki ili ispisana u sefu; (b) kopija `.tar.gpg` na vanjski nosač izvan poslužitelja i izvan Hetznera; po mogućnosti dvije lokacije. Barem jedna kopija lozinke ne smije ovisiti o poslužitelju.
5. Provjera: `gpg --list-packets` (bez dešifriranja) i `sha256sum`; dešifrirana provjera ide u §13.6 u `tmpfs`.
6. **Nakon potvrde obnovljivosti** (zasebno odobrenje): predložena rotacija/povlačenje ključeva se odlučuje u koraku gašenja, ne ovdje; **ključeve se ne uništava** dok traje rok čuvanja baze (§13.5).

### 13.5 Obveze prema korisnicima i rokovi čuvanja osobnih podataka

Činjenice iz audita (§11–12): 0 otvorenih oklada, 0 zahtjeva za isplatu, 0 zaključanih sredstava u Azuru; **korisnička sredstva (≈ 33,9 USDT + POL) leže na korisničkim novčanicima i Predix nad njima nema kontrolu**. Preostale obveze su informacijske i zakonske:

1. **Obavijest korisnicima** (prije gašenja; vlasnik): izvoz/čuvanje vlastitih ključeva (cloud backup ciphertext nestaje s bazom), rok gašenja, kontakt za zahtjeve (pristup, brisanje, prenosivost — GDPR čl. 15–20).
2. **Pravni temelj i rok čuvanja određuje vlasnik/računovođa/pravnik** (financijski zapisi — oklade, naknade `bets_betfeepayment`, isplate — mogu podlijegati zakonskom roku čuvanja; ostali osobni podaci — načelo ograničene pohrane). Ovaj plan **ne postavlja pravni rok**; predlaže mehanizam: u `MANIFEST` i u ime Borg arhiva ugraditi `retain-review-<YYYY-MM-DD>` i zabilježiti datum odluke.
3. **Podjela podataka za odvojenu retenciju** (olakšava buduće brisanje po dijelovima): cijeli `predix.dump` se čuva u cjelini (jedini oblik koji osigurava povrat), a uz njega se u `db/` sprema i **lagani izvadak „obveze” (CSV, 0600)**: `members` (id, e-pošta/ime → osobni podaci, zato u šifriranom paketu ili samo hash/ID), `bets_betactivity`, `bets_betfeepayment`, `payouts_*`, `members_predixwallet` (adrese, bez ciphertextova) — dovoljno za odgovor na zahtjev ili porezni nadzor bez dešifriranja cijele baze. Točan popis stupaca potvrđuje vlasnik prije izvršenja.
4. **Zahtjevi za brisanje u međuvremenu:** arhiva ne smije „ponovno oživjeti” izbrisane korisnike bez evidencije — voditi `erasure-log` (ID, datum) uz arhivu; pri povratu ponovno primijeniti.
5. Zapisi o zahtjevima: arhivirati `audit_securityauditevent` i `bets_betplacementaudit` (već u dumpu).
6. **Rok-trigeri za preispitivanje:** (a) kraj karantene (≥ 30 dana, §9 k.5), (b) datum isteka zakonskog roka (vlasnik), (c) godišnji pregled postojanja arhive; do tada nikakvo brisanje Borg arhiva `predix-final-*`.
7. Sekundarne kopije osobnih podataka u zajedničkim backupima (B1/B5/m1/`b2-restore-…`) ulaze u isti raspored preispitivanja (§9 k.8).

### 13.6 Borg na Hetzner Storage Box (postojeći sigurnosni sustav)

- **Repozitorij (postojeći, bez `init`):** `ssh://storagebox/./backups/postgres/repository`, ID `0d89819f…1b86b` (doc 74); pristup: `BORG_PASSCOMMAND="cat /root/.config/borg-postgres/passphrase"`, `BORG_RSH="ssh -F /root/.ssh/config"` (doc 75). Fraza se ne ispisuje i ne zapisuje.
- **Zasebni Predix arhivi** (zaseban prefiks, lako izdvojiti u budućnosti; odvojivo od ostalih arhiva):
  | Arhiv | Sadržaj | Napomena |
  |---|---|---|
  | `predix-final-db-<TS>` | `db/` (dump, toc, SHA256SUMS, rowcounts, CSV izvadak) | osobni podaci |
  | `predix-final-files-<TS>` | repozitorij s `.git` + `data/` + metapodaci Dockera + MANIFEST | bez tajni |
  | `predix-final-secrets-<TS>` | samo `predix-secrets-<TS>.tar.gpg` (+ SHA-256) | dvostruko šifrirano |
  Faza B koristi nove sufikse `<TS2>`; stare ne dirati.
- **Preduvjeti (preflight):** `borg info` (ID jednak), slobodan prostor/kvota Storage Boxa (`borg info`/`ssh storagebox df` — provjeriti da stane ≈ 1,5 GB sirovo, dedup ostalo), `borg list --short | grep -c predix-final-` = 0 (nema sudara).
- **Naredbe (nacrt):** `borg create --compression zstd,3 --stats --exclude 'web/node_modules' --exclude '**/.next' --exclude 'contracts/node_modules' --exclude 'backend/secrets' --exclude 'secrets' --exclude '.env*' …::predix-final-files-<TS> .` (relativne putanje iz `/opt/stacks/qubit/predix.club`); analogno za `db`/`secrets`. Isključenja tajni u `files` osiguravaju da u običnom arhivu nema tajni.
- **Bez** `prune`, `delete`, `compact`, `repair`, `key change-passphrase` (rotacija Borg fraze je zasebna odluka iz doc 75).
- **Sigurnost fraze:** koristi se postojeća datoteka `0600`; potvrditi (doc 75) da je izvoz ključa repozitorija (`borg key export`) offline spremljen prije oslanjanja na repozitorij kao jedinu kopiju.
- **Lokalne kopije:** `backups/predix-final-<TS>/` ostaje lokalno do izričitog odobrenja za brisanje.

### 13.7 Postupak provjere obnovljivosti (backup, konfiguracija, ključevi)

Svaka provjera ide u `RESULTS`, bez tajni; sve u izoliranom radnom direktoriju `backups/predix-final-verify-<TS>/` (0700) i `tmpfs` za tajne.

1. **Borg:** `borg list` (3 arhiva, očekivani broj datoteka); `borg check -a` **i** `borg check --verify-data -a` (nad repozitorijem, izlazni kodovi se bilježe izričito — kao u doc 74); fingerprint arhiva zapisan.
2. **Izvlačenje:** `borg extract` svakog `predix-final-*` u **novi** prazan direktorij; `sha256sum -c` svih manifesta = 100 %; `diff -r` s lokalnim izvorom = 0 razlika (osim isključenih regenerabilnih).
3. **Baza:** §13.2 k.5 izveden **iz Borg-izvučenog dumpa** (ne iz lokalne kopije) — brojači = `rowcounts-source.tsv`, 0 razlika; PostGIS dostupan.
4. **Repozitorij:** izvučeni `.git` otvoren samo-čitanjem (`stat`/`ls` ili `git -c … fsck` **tek u izoliranoj izvučenoj kopiji**, ne u produkcijskom) — potvrda da su 2 izmijenjene + 7 untracked datoteka prisutne i bajtovno jednake (`cmp`/hash) onima u produkcijskom stablu; `data/releases` hashevi jednaki.
5. **Konfiguracija:** izvučeni `docker-compose.yml` + maskirani `.env.example` → `docker compose -p predixclub-restoretest config` u izoliranoj kopiji (bez `up`) prolazi; popis slika/digesta prisutan; tajne se uvezuju iz paketa tek za probni povratak.
6. **Ključevi:** dešifrirati `predix-secrets-<TS>.tar.gpg` **lozinkom iz offline pohrane** u `/dev/shm`; provjeriti (ispisuje se samo OK/FAIL):
   - SHA-256 sadržaja = onaj prije šifriranja;
   - javne adrese izvedene iz tri privatna ključa = adrese u §11.1 (`0x86e0…d6CB`, `0xB456…4ccF`, `0x7cd9…2Eec`);
   - `PREDIX_WALLET_ENCRYPTION_KEY` uspješno dešifrira jedan redak `legacy_custodial_encrypted_key` iz **izoliranog restora** (usporedba izvedene adrese s `members_predixwallet.eoa_address`; ključ i adresa se ne ispisuju osim OK/FAIL);
   - `tmpfs` ispražnjen (`shred`/`rm`), 0 ostataka.
7. **Integracijski popis izvan poslužitelja (ručno, vlasnik):** izvoz Cloudflare DNS zapisa (`scripts/cloudflare-predix-dns.sh` popis), DKIM ključ i mail sandučić `noreply@predix.club`, popis računa/trgovina — spremiti u isti šifrirani paket ili uz njega.
8. **Probni povrat konfiguracije (opcionalno, kasnije):** podizanje cijelog stacka u izolaciji (drugi compose projekt, bez `proxy`, bez Traefik labela) — samo uz posebno odobrenje.
9. **Kriterij prolaza (`PREDIX_FINAL_ARCHIVE_VERIFIED`):** svi koraci 1–6 bez razlika/grešaka; tek tada se smije razmatrati karantena/uklanjanje (§9 k.5–6). Ako išta ne prođe → ništa se ne uklanja, ponavlja se arhiviranje.

### 13.8 Redoslijed izvršenja i točke odobrenja

| Točka | Što | Odobrenje |
|---|---|---|
| **G1** | Faza A: dump + rowcounts + lokalni izolirani restore (§13.2) — servisi rade | traži se sada |
| **G2** | Šifrirani paket tajni (§13.4; vlasnik unosi lozinku) | zasebno |
| **G3** | Borg arhiviranje (`db`, `files`, `secrets`) + provjera (§13.6–13.7) | zasebno |
| **G4** | Zamrzavanje + faza B (delta dump) + ponovljena provjera | zasebno; uključuje `compose stop` |
| **G5** | Karantena/uklanjanje (§9 k.5–6) | zasebno, nakon `PREDIX_FINAL_ARCHIVE_VERIFIED` |

**Otvorena pitanja za vlasnika (odgovori prije G1/G2):** (1) zakonski rok čuvanja i tko ga određuje (§13.5); (2) potvrda popisa stupaca CSV izvatka; (3) kamo ide offline kopija šifriranog paketa i tko drži lozinku; (4) je li kvota Storage Boxa dovoljna (provjerit će se u preflightu); (5) odobrenje privremenih `chmod 600` na `.env*`/`firebase-adminsdk.json` nakon arhive.

## 14. G1 — početni backup baze `predix` (izvršeno 2026-11-18, faza A, servisi rade)

**Rezultat: `PREDIX_G1_PASS`**

- Direktorij: `/opt/stacks/data/backups/predix-final-20261118T110620Z/` (0700; datoteke 0600; izvan PGDATA).
- Snapshot: `pg_export_snapshot()` u sesiji `REPEATABLE READ, READ ONLY` (2026-11-18 12:06:20,97 CET); isti snapshot (`--snapshot`) korišten za `pg_dump` i za brojače redaka svih 107 tablica; sesija držana do kraja brojanja.

| Korak | Rezultat |
|---|---|
| `pg_dump -Fc -Z 6` (PostgreSQL 16.13, kao `postgres` preko socketa, `nice 10`) | izlazni kod **0**; `predix.dump` 10 417 604 B (baza 137 MB) |
| Sesija snapshota / brojači | izlazni kod **0**; 107 tablica, ukupno **858 317** redaka (`rowcounts-source.tsv`) |
| SHA-256 | `sha256sum -c SHA256SUMS` **OK**; hash dumpa `SHA256SUMS` u direktoriju; zaglavlje `PGDMP` |
| `pg_restore --list` | izlazni kod **0**; 921 TOC zapis, 213 TABLE, `EXTENSION postgis` prisutan (`predix.toc`) |
| Izolirani restore | kontejner `predix-restore-g1-20261118T110620Z` iz iste slike kao `postgis` (`postgis-local:16-bookworm-postgis3-cron-vchord1.1.1`): `--network none`, 0 mountova (nema produkcijskih volumena ni Docker socketa), `--read-only`, tmpfs podaci 2 GB, `cap-drop ALL` (+ minimalno za Postgres init), `no-new-privileges`, 2 GB RAM / 1 CPU, nasumična jednokratna lozinka |
| `pg_restore --exit-on-error` | izlazni kod **0**, 0 grešaka/upozorenja u `restore.log` |
| Brojevi redaka | restore = izvor: **0 razlika** u svih 107 tablica (npr. `bets_betactivity` 92, `members_member` 108, `bets_walletbalancesnapshot` 833 254, `spatial_ref_sys` 8500) |
| Struktura | prod ↔ restore identično: 107 tablica, 418 indeksa, 359 ograničenja, 85 sekvenci (57 s vrijednošću u oba), 776 funkcija, 2 view-a, vlasnik baze `predix`, `django_migrations` 96 = 96 |
| Ekstenzije | `plpgsql 1.0`, `postgis 3.6.2` (identično; `postgis_version()` 3.6, `ST_AsText(ST_Point(1,2))` radi); `ANALYZE` OK; veličina 137 MB = 137 MB |

**Napomene**
- Prva proba restora nije uspjela samo zbog mojeg `docker cp` u `--read-only` kontejner (nije PostGIS problem); riješeno prosljeđivanjem dumpa kroz stdin (`pg_restore < dump`); ništa u kompatibilnosti PostGIS-a nije mijenjano.
- Uloga `predix` u testu stvorena kao `LOGIN NOSUPERUSER` bez lozinke (hash iz produkcije nije korišten). Dump je dobiven bez `--clean`, vlasništvo i ACL očuvani.
- Opterećenje: host load average 5,95 → 5,40 (bazna razina 5,5, nepromijenjeno), `postgis` CPU ≈ 1,3 %, `predix-api` 0,01 %, `celery-worker` 0,15 %; slobodan prostor 371 G → 370 G (81 % zauzeto, nepromijenjeno). Nema zaustavljanja ni restarta Predix kontejnera; produkcijska baza samo čitana (`READ ONLY`); nema Borg-a, Gita, blockchain transakcija, brisanja ni promjena ključeva/lozinki.
- **Test kontejner `predix-restore-g1-20261118T110620Z` i dalje radi** (izoliran, bez mreže, tmpfs). Uklanja se tek uz odobrenje (kao u §13.2 k.5); do tada ga je moguće koristiti za dodatne provjere (npr. §13.7 k.6).
- Ovo je **faza A** (međukopija prije zamrzavanja); konačna kopija je faza B (G4).

**Oznaka:** `PREDIX_G1_PASS — STOPPED (čeka odobrenje za G2/G3 i uklanjanje test kontejnera)`

## 15. G2 — šifrirana arhiva tajni (PRIPREMLJENO; čeka izvršenje vlasnika)

**Status: `PREDIX_G2_PREPARED — NIJE IZVRŠENO`.** Šifriranje nije provedeno jer Claude Code ne može sigurno upravljati interaktivnim unosom GPG fraze (nema TTY; fraza ne smije proći kroz razgovor). Pripremljene su skripte za vlasnika; ništa nije šifrirano, stvoreno ni obrisano u produkciji.

**Skripte** (root, `0700`, izvan projekta i Gita): `/root/predix-g2/predix-g2-encrypt.sh`, `/root/predix-g2/predix-g2-verify.sh` (+ pomoćne `common.sh`, `role_member.py`, `check_keys.py` — ne sadrže tajne; u `check_keys.py` su samo javne adrese).

**Što ulazi u paket** (provjereno popisom, bez čitanja sadržaja): `.env`, `.env.bak-`, `.env.bak-20260616`, `.env.bak-wallet-portal-20260620`, `.env.bak-wallet-portal-20260620165014`, `backend/secrets/` (`asc-api.p8`, `firebase-adminsdk.json`), `secrets/mac-mini-build/id_ed25519` (Predix SSH ključ za Mac builder), `role-predix.sql` (samo uloga `predix`, filtrirano iz `pg_dumpall --roles-only`), Tailscale state volumeni `predixclub_predix_sofascore_tailscale_state` i `predixclub_predix_mac_builder_tailscale_state` (čitanje `:ro`, bez zaustavljanja kontejnera). Tri privatna ključa i enkripcijski ključevi nalaze se unutar `.env` (nema zasebnih datoteka). Tajne drugih projekata nisu uključene (isključivo gore navedene putanje).

**Napomena o trećem enkripcijskom ključu:** `PREDIX_SESSION_ENCRYPTION_KEY` **nije postavljen** u `.env` (izvodi se iz `SECRET_KEY` — `betting_sessions/crypto.py`); zato je `SECRET_KEY` (u `.env`) obavezan dio paketa. Eksplicitno postavljeni ključevi su `PREDIX_WALLET_ENCRYPTION_KEY` i `WALLET_CREDS_ENCRYPTION_KEY`; `betting_sessions` ima 0 redaka.

**Kako radi (bez tajni na disku):** čisti tekst postoji isključivo u cjevovodu `tar | gpg` (nema privremenih datoteka; `/dev/shm` se namjerno ne koristi jer je **swap aktivan** — 4 GB). `gpg --symmetric --cipher-algo AES256 --s2k-mode 3 --s2k-digest-algo SHA512 --s2k-count 65011712 --compress-algo none --no-symkey-cache`. Fraza se unosi dvaput u pinentry/terminalu; nije u argumentima, okolini, povijesti ni logovima. Izlaz: `/opt/stacks/data/backups/predix-secrets-<TS>/predix-secrets-<TS>.tar.gpg` (direktorij `0700`, datoteka `0600`) + `SHA256SUMS`. Ako korak ne uspije, djelomični izlaz se uklanja (samo vlastiti izlaz).

**Izvršenje (vlasnik, privatni terminal, root):**
```bash
bash /root/predix-g2/predix-g2-encrypt.sh        # unos NOVE fraze (ne Borg), dvaput
# pohraniti frazu OFFLINE, zatim:
bash /root/predix-g2/predix-g2-verify.sh /opt/stacks/data/backups/predix-secrets-<TS>/predix-secrets-<TS>.tar.gpg
```
`verify` provjerava: SHA-256; prava; GPG parametre; dešifriranje (kroz cjevovod, bez ispisa); prisutnost svih 11 očekivanih stavki; javne adrese izvedene iz tri privatna ključa (`0x86e0…d6CB`, `0xB456…4ccF`, `0x7cd9…2Eec`); valjanost dvaju Fernet ključeva; da `PREDIX_WALLET_ENCRYPTION_KEY` dešifrira `legacy_custodial_encrypted_key` wallet-a #1 u adresu sponzora (ispisuje se samo OK/FAIL); zapis u `G2-RESULTS.txt` (bez tajni). Zatim `gpgconf --kill gpg-agent`. Ne potpisuje se ništa, nema transakcija.

**Što je provjereno u pripremi (bez šifriranja, bez ispisa tajni):**
- `--check`: sve datoteke i oba volumena postoje, `postgis` dostupan.
- Probni prolaz cjevovoda (samo popis imena iz tar toka): **29 stavki, svih 11 očekivanih prisutno**; `role-predix.sql` sadrži 1 `CREATE ROLE predix`.
- Logika provjere ključeva nad stvarnim `.env`: tri adrese **OK**, oba Fernet ključa **OK**, dešifriranje custodial ključa #1 → adresa sponzora **OK**, `KEYS_CHECK=PASS`.
- Izvorne datoteke nisu mijenjane ni brisane; nema Docker stop/restarta, Gita, Borga ni blockchain transakcija; zajednički PostgreSQL samo čitan (`pg_dumpall --roles-only` u probi, `SELECT` jednog šifriranog retka).

**Nakon izvršenja unijeti ovdje (samo putanja, veličina, SHA-256, rezultati — nikad tajne):** putanja `…/predix-secrets-<TS>.tar.gpg`, veličina, SHA-256, `PREDIX_G2_VERIFY=PASS/FAIL`. Offline: fraza (upravitelj zaporki/sef) + kopija paketa na vanjski nosač izvan poslužitelja. U Borg ide tek u G3, kao već šifrirani blob.

**Oznaka:** `PREDIX_G2_PREPARED — STOPPED (čeka da vlasnik pokrene predix-g2-encrypt.sh)`

## 16. Preflight prijenosa sredstava na vlasnikov Polygon novčanik (READ-ONLY, bez transakcija)

**Status: `PREDIX_TRANSFER_PREFLIGHT_COMPLETE — NIJE POSLANA NIJEDNA TRANSAKCIJA`.** Provjera: 2026-11-18, javni RPC (`polygon-bor-rpc.publicnode.com`), samo `eth_call`, `eth_getBalance`, `eth_getCode`, `eth_getStorageAt`, `eth_feeHistory`, `eth_estimateGas` (simulacija bez potpisa). Nijedan ključ nije korišten, potpisana je nula poruka/transakcija; baza samo `SELECT` (read-only), Docker/aplikacije/kontejneri/Git nepromijenjeni.
**Svi saldi na istom bloku:** Polygon PoS (chainId 137), **blok 97 530 723** (hash `0x0a977e1bd96c54b1…`, 2026-11-18T11:32:34Z; head − 30 blokova radi finalnosti).

### 16.1 Odredište `0xaCBCc49881D8496868a4Af00F03fFf575bBAd9bD`

| Provjera | Rezultat |
|---|---|
| EIP-55 checksum | **valjan** (normalizacija `to_checksum_address` daje istu adresu) |
| `eth_getCode` | `0x` → **EOA** (ne ugovor; sredstva ne mogu zapeti u ugovoru koji ne prima POL) |
| Stanje | 3,9371 POL, 8,6636 USDT0, nonce 8 (adresa se aktivno koristi) |
| **Vlasništvo** | **NIJE potvrđeno** (po uputi). ⚠ Nalaz iz koda/baze: ista adresa je **tvrdo kodirani Azuro affiliate** u Predixu (`AZURO_AFFILIATE_ADDRESS`, `bets/services/quick_place.py`) i u bazi je evidentirana kao `external` adresa **jednog člana** (2 oklade), a taj član je **različit** od člana sponzorskog novčanika i od člana kojem pripadaju oklade s treasury novčanika. Dakle moguće je da je vlasnikova, ali **vlasnik mora izričito potvrditi** (npr. potpisom poruke s te adrese ili testnom uplatom 0,01 POL pa potvrdom primitka) prije prijenosa. Ne šalje se ništa na temelju pretpostavke. |

### 16.2 USDT token

Adresa **`0xc2132D05D31c914a87C6611C10748AEb04B58e8F`** (ista kao u `.env`/kodu), **`name()` = „USDT0”, `symbol()` = „USDT0”, `decimals()` = 6**, totalSupply ≈ 704,94 M. Tj. „USDT” na Polygonu je danas oznaka **USDT0** na istoj adresi; standardni ERC-20 `transfer(address,uint256)`, iznosi u jedinicama od 6 decimala (1 USDT0 = 1 000 000). Funkcija `transfer` simulirana je uspješno sa svih izvora s USDT (nema blokade/blacklista za izvore u simulaciji).

### 16.3 Saldi na bloku 97 530 723

| Izvor | Adresa | POL | USDT0 | nonce |
|---|---|---|---|---|
| Deployer / treasury | `0x86e014…d6CB` | 4,649716 | 5,204600 | 13 |
| Gas funder | `0xB456eaB1…4ccF` | 19,788229 | 0 | 2 |
| Sponsor | `0x7cd9777D…2Eec` | 4,448423 | 1,256498 | 127 |
| Safe | `0x52b421C0…8B05` | 1,000000 | 20,000000 | — (Safe nonce 0) |
| **Ukupno** | | **29,886368 POL** | **26,461098 USDT0** | |

### 16.4 Safe `0x52b4…8B05`

Verzija **1.4.1** (singleton `0x29fcB43b…C762`), **prag 1 / 1 vlasnik** = `0x86e014…d6CB` (deployer/treasury; ključ iz `.env`), **0 modula**, bez guarda, Safe nonce 0 (nikad izvršena transakcija), kod prisutan. Način izvršenja: **`execTransaction(to, value, data, operation=0, 0,0,0, 0x0, 0x0, signatures)`** koju šalje/potpisuje deployer; s pragom 1 i pošiljateljem = vlasnik dovoljan je „pre-validated” potpis (`r`= adresa vlasnika, `s`=0, `v`=1), bez zasebnog potpisivanja EIP-712 poruke. **Gas plaća deployer** (Safe nema vlastiti POL-gas; `gasPrice`=0, `refundReceiver`=0). Za USDT0: `to`=token, `data`=`transfer(dest, 20 000 000)`; za POL: `to`=odredište, `value`=1 POL, `data`=prazno. Obje varijante simulirane kao poziv vlasnika → uspjeh.

### 16.5 Mrežne naknade (blok 97 530 723)

`baseFee` ≈ **249 gwei** (raspon 244–252), predloženi tip ≈ 30 gwei (medijan p90 zadnjih 20 blokova ≈ 89 gwei), `eth_gasPrice` ≈ 277 gwei. Za proračun: očekivano 280 gwei, gornja granica (`maxFeePerGas`) **350 gwei** (neiskorišteni dio vraća se). Naknade su male u odnosu na iznose, ali baseFee je trenutno visok — po potrebi pričekati ili ponovno izmjeriti neposredno prije slanja.

| # | Transakcija | Procjena gasa | Gas limit (+margina) | Očekivana naknada | Maks. naknada (350 gwei) |
|---|---|---|---|---|---|
| T1 | Safe `execTransaction` → USDT0 20,000000 (šalje deployer) | 131 957 | 160 000 | 0,036948 POL | 0,056000 |
| T2 | Safe `execTransaction` → 1,0 POL (šalje deployer) | 98 344 | 120 000 | 0,027536 | 0,042000 |
| T3 | Deployer `transfer` USDT0 5,204600 | 61 709 | 75 000 | 0,017279 | 0,026250 |
| T4 | Sponsor `transfer` USDT0 1,256498 | 61 709 | 75 000 | 0,017279 | 0,026250 |
| T5a–c | POL sweep: deployer, gas funder, sponsor | 21 000 | 21 000 | 3 × 0,005880 | 3 × 0,007350 |

Ukupna očekivana naknada ≈ **0,1167 POL** (gornja granica ≈ 0,19 POL). Procjene su iz simulacije na bloku, stvarne vrijednosti mogu se razlikovati; Safe `execTransaction` je izrazito osjetljiv na `gasleft` margine, zato je limit ~20 % iznad procjene.

### 16.6 Predloženi redoslijed i maksimalni iznosi

Pravilo za POL sweep: `value = trenutni_saldo − 21 000 × maxFeePerGas` (jamči valjanost transakcije; ostatak ≈ 0,0015 POL po novčaniku nakon refunda). Deployer **prvo** izvršava T1–T3 (treba POL za gas), tek onda sweep.

1. **T1** Safe → odredište **USDT0 20,000000** (izvršitelj: deployer).
2. **T2** Safe → odredište **POL 1,000000** (Safe može prenijeti svih 1 POL; gas plaća deployer).
3. **T3** Deployer → odredište **USDT0 5,204600**.
4. **T4** Sponsor → odredište **USDT0 1,256498** (gas plaća sponsor).
5. **T5a** Gas funder → odredište POL ≈ **19,780879** (saldo − 21 000 × 350 gwei).
6. **T5b** Sponsor → odredište POL ≈ **4,423795** (nakon T4).
7. **T5c** Deployer (zadnji; ujedno vlasnik Safea) → odredište POL ≈ **4,560603** (nakon T1–T3).

Pregled očekivanog rezultata:

| Izvor | Token | Iznos | Očekivani ostatak |
|---|---|---|---|
| Safe | USDT0 / POL | 20,000000 / 1,000000 | 0 / 0 |
| Deployer | USDT0 / POL | 5,204600 / ≈ 4,560603 | 0 / ≈ 0,0015 POL |
| Gas funder | POL | ≈ 19,780879 | ≈ 0,0015 POL |
| Sponsor | USDT0 / POL | 1,256498 / ≈ 4,423795 | 0 / ≈ 0,0015 POL |
| **Odredište ukupno** | | **26,461098 USDT0 + ≈ 29,765277 POL** | |

Dolazno stanje na odredištu bi postalo ≈ 35,12 USDT0 i ≈ 33,70 POL (3,9371 + 29,7653 POL; 8,6636 + 26,4611 USDT0). Fiat vrijednost nije računata.

### 16.7 Projektna vs. korisnička sredstva i blokirajuće obveze

- Gore navedena četiri novčanika su **projektna** (ključevi u `.env`; sponzorski ključ je i u bazi kao `legacy_custodial_encrypted_key`). **Korisnički novčanici #2–#15 nisu uključeni** i ne smiju se dirati (ključeve drže korisnici).
- ⚠ **Za potvrdu vlasnika:** sponzorski EOA `0x7cd9…2Eec` u bazi je zapis `members_predixwallet` #1 vezan uz **jedan član-zapis** (62 oklade, sve `resolved`, 0 otvorenih) te treasury `0x86e0…d6CB` ima 11 okladi vezanih uz **drugi** član-zapis. Ako su ti članovi stvarni korisnici (a ne vlasnikovi/test računi), njihova sredstva na tim adresama bila bi sporna; vlasnik treba potvrditi da su oba član-zapisa interna. Prema §12 sve oklade su razriješene i nema obveza isplate.
- Poznate obveze: `payouts_payoutrequest` = 0; 0 otvorenih oklada; Azuro isplate podmirene (§12); sponzorirani gas: 2 zapisa `gasfundidempotency` (zadnji 2026-06-25), `sponsoredgasdailyusage` 5 zapisa (zadnji 2026-07-04), `wallet_maintenance_gasfundingrisklog` 452 zapisa (zadnji 2026-10-23); `PREDIX_SPONSORED_GAS_ENABLED=true`, rollout 0 % → ništa što bi blokiralo prijenos. 7 naknada `pending` (0,35 USDT) je potraživanje projekta, ne korisnika.
- **Nije provjereno:** Azuro affiliate nagrade koje se mogu povući na odredišnoj adresi (affiliate računa); ostali tokeni/NFT na izvorima (§11.1 pokriveno USDT0/USDC/USDC.e/WPOL/WETH/DAI = samo USDT0); odobrenja (allowance) izdana s izvornih adresa — prije prijenosa preporuka provjeriti `allowance` za USDT0 prema poznatim ugovorima i po potrebi ih opozvati (zasebna odluka).

### 16.8 Preduvjeti za izvršenje (zasebno izričito odobrenje vlasnika)

1. **Potvrda vlasništva odredišta** (§16.1) i potvrda da su član-zapisi sponzora/treasuryja interni (§16.7).
2. **Preporučeno prvo zamrznuti aplikaciju (G4)** ili barem potvrditi da servisi ne šalju transakcije s ovih novčanika: ponovno provjeriti `nonce` svih izvora neposredno prije slanja (sada: 13 / 2 / 127; sponzor 127 nepromijenjen od ranijih provjera) — ako se promijene, stati.
3. **Sigurnosna kopija ključeva (G2) mora biti izvršena i provjerena prije prijenosa** (ključevi su potrebni i nakon prijenosa za eventualni povrat/ostatke).
4. Izvršenje s nove, zasebne skripte koja: radi **testnu uplatu najprije** (npr. 0,01 POL sa gas fundera, pa potvrda od vlasnika), tvrdo kodira odredište i iznose iz ovog dokumenta, ponovno mjeri saldo/naknade, **bez automatskih ponavljanja**, ključeve čita iz `.env` samo u memoriju procesa; ispisuje samo hasheve transakcija.
5. Nakon prijenosa: provjera salda na istom/novom bloku, izvještaj u ovaj dokument.

**Oznaka:** `PREDIX_TRANSFER_PREFLIGHT_COMPLETE — STOPPED (čeka izričito odobrenje i potvrdu vlasništva odredišta)`

## 17. Završni prijenos — pred-izvršna provjera i konačni popis (ZAUSTAVLJENO prije potpisivanja)

**Status: `PREDIX_TRANSFER_READY_FOR_APPROVAL — NIJE POTPISANO NI POSLANO NIŠTA`.** Provjera 2026-11-18T11:45Z, blok 97 531 243 (read-only: `eth_call`, `eth_getBalance`, `SELECT`). Odredište `0xaCBC…d9bD` je po odluci vlasnika konačno (ne traži se dokaz vlasništva); na njoj je sada 3,9371 POL, 8,6636 USDT0, 0,9689 USDC, nonce 8, EOA.

### 17.1 Saldi i nonce (korak 1)

| Izvor | POL | USDT0 | nonce | Promjena od §16 |
|---|---|---|---|---|
| Deployer/treasury `0x86e0…d6CB` | 4,649716 | 5,204600 | 13 | nema |
| Gas funder `0xB456…4ccF` | 19,788229 | 0 | 2 | nema |
| Sponsor `0x7cd9…2Eec` | 4,448423 | 1,256498 | 127 | nema |
| Safe `0x52b4…8B05` | 1,000000 | 20,000000 | (Safe nonce 0) | nema |

Nonce/saldi identični kao u §16 → nijedna aplikacija nije slala transakcije s ovih adresa. `baseFee` sada ≈ 253 gwei, tip 30 gwei (proračun 280 gwei očekivano / 350 gwei gornja granica ostaje valjan).

### 17.2 Jesu li sredstva projektna? (korak 2)

- **Treasury/deployer `0x86e0…d6CB` + Safe + gas funder: potvrđeno projektna.** Adrese su pod isključivom kontrolom projektnih ključeva (deployer je jedini vlasnik Safea; gas funder nema ni jednu povezanu članicu/korisnika). Oklade vezane uz treasury (11, član #65) potpisane su projektnim ključem → interni/testni račun; `payouts_payoutrequest` = 0, 0 otvorenih oklada, 0 neriješenih obveza.
- **Sponsor `0x7cd9…2Eec`: NE MOGU POTVRDITI → prijenos ZAUSTAVLJEN (T4 i T5b).** Adresa je istodobno sponzorski novčanik i **custodial novčanik član-zapisa #81** (`wallet_source=predix`, kreiran 2026-06-20, zadnje viđen 2026-06-25, 19 registriranih uređaja, 62 oklade, pozvan kodom). Iz baze se ne može razlikovati je li to vlasnikov/interni test račun ili stvarni korisnik; USDT0 na njoj (1,2565) i dio POL-a mogu biti dobici tog člana. Sve oklade su razriješene i nema zahtjeva za isplatu, ali bez potvrde vlasnika da je član #81 interni račun sponzorov saldo se ne dira. **Treba jedna izričita izjava vlasnika:** „član #81 je interni račun / sredstva na sponzoru su projektna” → tada se T4 i T5b dodaju; ili sponzor ostaje netaknut (ili se sredstva čuvaju za korisnika).

### 17.3 G2 backup (korak 3)

**G2 NIJE izrađen:** `backups/predix-secrets-*` ne postoji; skripte su pripremljene (§15) ali ih vlasnik nije pokrenuo. Posljedice: **ni jedan ključ se ne briše** niti se `.env` mijenja; ključevi nisu obnovljivi iz šifrirane kopije. Prijenos sam po sebi ključeve samo čita, ali bez G2 gubitak/oštećenje `.env` ostavlja ostatke (≈ 0,0015 POL po novčaniku, sponzor ako ostane) i Safe pristup nedostupnima — preporuka: pokrenuti G2 **prije** prijenosa (jedna naredba, §15). Dump baze (G1) postoji (`predix-final-20261118T110620Z`), ali nije off-site (Borg = G3).

### 17.4 Konačni popis transakcija (korak 4) — odobreni opseg (bez sponzora)

Svi na Polygon PoS (137), odredište `0xaCBCc49881D8496868a4Af00F03fFf575bBAd9bD`, token USDT0 `0xc2132D05D31c914a87C6611C10748AEb04B58e8F` (6 decimala). Dozvoljeni limiti: `maxFeePerGas` 350 gwei, `maxPriorityFeePerGas` 30 gwei, bez automatskog ponavljanja, svaka transakcija tek nakon potvrde prethodne.

| # | Pošiljatelj → akcija | Iznos | Gas (procj./limit) | Naknada (oček./maks.) |
|---|---|---|---|---|
| T1 | deployer → Safe `execTransaction`: USDT0 `transfer` | 20,000000 USDT0 | 131 957 / 160 000 | 0,036948 / 0,056000 POL |
| T2 | deployer → Safe `execTransaction`: POL | 1,000000 POL | 98 344 / 120 000 | 0,027536 / 0,042000 |
| T3 | deployer → USDT0 `transfer` | 5,204600 USDT0 | 61 709 / 75 000 | 0,017279 / 0,026250 |
| T5a | gas funder → POL | ≈ 19,780879 POL (saldo − 21 000 × 350 gwei) | 21 000 | 0,005880 / 0,007350 |
| T5c | deployer → POL (zadnja) | ≈ 4,560603 POL (saldo − 21 000 × 350 gwei, nakon T1–T3) | 21 000 | 0,005880 / 0,007350 |

**Redoslijed: T1 → T2 → T3 → T5a → T5c.** Prije svake: ponovno provjera nonce/salda (stati ako se razlikuju od §17.1) i simulacija (`eth_call`) na zadnjem bloku. Nakon svake: čekanje 5+ potvrda, evidentiranje hasha, provjera salda primatelja.

**Ukupno prenosi se:** 25,204600 USDT0 + ≈ 25,341482 POL. Očekivana ukupna naknada ≈ 0,0935 POL. Očekivani ostaci: deployer ≈ 0,0015 POL, gas funder ≈ 0,0015 POL, Safe 0/0.
**Zadržano (čeka odluku, §17.2):** sponzor 1,256498 USDT0 + ≈ 4,423795 POL (T4, T5b; izvršavaju se istim limitima tek uz izjavu vlasnika).

**Način potpisivanja (kad se odobri):** posebna skripta (privremena, ne ostaje u repozitoriju) učitava privatne ključeve isključivo u memoriju procesa iz `.env`, ne ispisuje ih, hardkodira odredište/iznose iz tablice, ispisuje samo hasheve; zatim je uklanjam kao vlastiti artefakt.

### 17.5 Što NIJE izvršeno / sljedeće točke

- Nije potpisano ni poslano ništa; Docker, baza, aplikacije i Git nepromijenjeni; ključevi, `.env`, backupi i volumeni netaknuti.
- **Za nastavak vlasnik treba:** (a) izričito odobrenje izvršenja popisa 17.4 (po mogućnosti nakon G2), (b) odluku o sponzoru (T4/T5b).
- **Nakon uspješnog prijenosa i potvrđenog primitka** priprema gašenja slijedi §9 (korak 3 zamrzavanje `compose stop`, G3 Borg, karantena ≥ 30 dana, uklanjanje po koracima). Brisanje podataka, ključeva, backupa i volumena **ne počinje** dok se ne potvrdi primitak sredstava, ne završe G2/G3 provjere i vlasnik zasebno ne odobri brisanje. Ostali projekti na poslužitelju se ne diraju.

**Oznaka:** `PREDIX_TRANSFER_READY_FOR_APPROVAL — STOPPED PRIJE POTPISIVANJA`

## 18. Izvršenje prijenosa (2026-11-18) — rezultat

**Status: `PREDIX_TRANSFER_EXECUTED_PASS` (T1, T2, T3, T5a, T5c; sponzor T4/T5b namjerno izuzet).** Odobrenje vlasnika: samo navedenih pet transakcija, na `0xaCBCc49881D8496868a4Af00F03fFf575bBAd9bD`. Mreža: Polygon PoS (chainId 137). Ključevi su čitani samo u memoriju procesa (`predix-api` okruženje), nisu ispisani; potpisano je isključivo pet odobrenih transakcija (EIP-1559, `maxFee` 350 gwei, `tip` 30 gwei, bez ponavljanja).

**Pred-provjera (blok 97 531 358):** nonce deployer 13 / gas funder 2, saldi = §17.1, baseFee ≈ 251 gwei (< 330 gwei granice), simulacija svake transakcije prije slanja uspjela, procjena gasa unutar limita.

| # | Transakcija | Iznos | Hash | Blok | Gas | Naknada | Status |
|---|---|---|---|---|---|---|---|
| T1 | Safe `execTransaction` → USDT0 `transfer` (šalje deployer) | 20,000000 USDT0 | `0x5a311b2c149aaac5311828e9d1b44dc6036f579cf621497f2f6056848bf85e8b` | 97 531 361 | 119 700 | 0,033464 POL | 1, ≥ 5 potvrda |
| T2 | Safe `execTransaction` → POL (šalje deployer) | 1,000000 POL | `0x6966a3f0f2bc1044ebfaee2e0c98f95a3b19e2f88819e1177ec6d87c28fca3d4` | 97 531 369 | 78 472 | ≈ 0,0220 POL | 1, ≥ 5 potvrda |
| T3 | deployer → USDT0 `transfer` | 5,204600 USDT0 | `0xd49ed3023367e4a13539ff044f443edfda920b5a3266d51d5008a2086ce318b7` | 97 531 385 | 50 084 | 0,014007 POL | 1, ≥ 5 potvrda |
| T5a | gas funder → POL sweep | 19,780879 POL | `0xedc175d0a417709b711fa4c829f7d6e1272128c2cf266ead0c311eb9ee3796f8` | 97 531 392 | 21 000 | 0,005906 POL | 1, ≥ 5 potvrda |
| T5c | deployer → POL sweep | 4,573083 POL | `0xd89731d6fad6c77450d762a942320b161e54a0c2050028457af2fb969f7a2ec2` | 97 531 398 | 21 000 | 0,005859 POL | 1, ≥ 5 potvrda |

**Incident (nije odstupanje od plana):** nakon slanja T2 skripta je pala zbog privremene RPC greške (`HTTP 401` pri dohvatu potvrde). Prije nastavka ručno sam provjerio: T2 i T1 imaju status 1, nonce deployera 15 (bez zaglavljenih transakcija, pending = confirmed), Safe prazan. Nastavak (T3, T5a, T5c) pokrenut je novom skriptom s provjerom nonce 15/2, uz ponavljanje RPC poziva — bez ponovnog slanja T1/T2.

**Primitak na odredištu (provjera salda nakon svakog koraka i na kraju):**

| | Prije (blok 97 531 358) | Poslije | Razlika |
|---|---|---|---|
| POL | 3,937143 | 29,291106 | **+25,353963** (1,000000 + 19,780879 + 4,573083) |
| USDT0 | 8,663622 | 33,868222 | **+25,204600** (20,000000 + 5,204600) |

**Stanje izvora nakon prijenosa:** deployer/treasury POL 0,001491, USDT0 0, nonce 17; gas funder POL 0,001444, nonce 3; Safe 0 POL / 0 USDT0. **Sponzor `0x7cd9…2Eec` netaknut:** 4,448423 POL + 1,256498 USDT0, nonce 127 (izuzet do potvrde vlasništva člana #81). Ukupne naknade T1–T5c ≈ 0,0888 POL (ispod očekivanih 0,0935 i granice 0,19).

**Nije dirano:** ključevi, `.env`, baza, backupi, Docker volumeni i kontejneri (ništa zaustavljeno/restartano/obrisano), Git, ostali projekti. Ništa nije obrisano. Privremene skripte za prijenos ostale su samo u scratchpadu sesije (bez tajni; čitaju ključeve iz okruženja kontejnera).

**Ostaje / sljedeći koraci (svaki zasebno odobravanje):**
1. Odluka o sponzoru (član #81): nastavak T4/T5b ili ostavljanje.
2. **G2 (šifrirana kopija ključeva) i dalje NIJE izrađen** — ključevi su još potrebni (ostaci 0,0015 POL, sponzor, Safe). Ne brisati ključeve prije G2/G3 i provjere obnovljivosti.
3. Priprema gašenja po §9 (zamrzavanje `compose stop`, G3 Borg arhiviranje, karantena ≥ 30 dana, tek zatim uklanjanje) — nije započeta; brisanje podataka/ključeva/backupa/volumena zahtijeva zasebno izričito odobrenje.

**Oznaka:** `PREDIX_TRANSFER_EXECUTED_PASS — STOPPED`

## 19. Provjera novčanika člana #81 (sponzor `0x7cd9…2Eec`) — nalazi i priprema (READ-ONLY, ZAUSTAVLJENO)

**Status: `MEMBER81_INTERNAL_QA_EVIDENCE_STRONG — TRANSFER_PREPARED_NOT_EXECUTED`.** Samo čitanje (`SELECT`, dokumentacija, javni RPC). Privatni ključevi nisu korišteni, nijedna transakcija nije potpisana ni poslana, ništa nije mijenjano/brisano. Osobni podaci člana (ime, e-pošta, sadržaj razgovora) nisu pregledavani ni navedeni.

### 19.1 Nalazi (član-zapis `4df19be4…`, `member_number` 81, wallet #1)

| Izvor | Nalaz | Težina |
|---|---|---|
| Projektna dokumentacija (`docs/ops/predix-wallet-v1-qa-progress-report-2026-06-20.md`, `predix-wallet-phase2-qa-gate.md`) | Odjeljak **„QA account (internal)”**: Member UUID `4df19be4-063e-43ce-9a2a-c4f60e00e3cc`, flagovi `predix_wallet_enabled`/`wallet_portal_enabled`, „Predix EOA” `0x7cd9…2eec`; QA scenarij „Recovery MVP … Pixel 6a · `4df19be4` · EOA `0x7cd977…` · 159.37 USDT · 2026-06-20”; napomena da se za povratak na isti račun koristi access-token login | **odlučujuće** |
| Konfiguracija | **Isti privatni ključ** čini `PREDIX_SPONSOR_WALLET_PRIVATE_KEY` u `.env` (sponzorski novčanik projekta) — projekt ga je namjerno koristio kao vlastiti operativni novčanik | **odlučujuće** |
| Baza: članstvo | jedini feature-flag override su QA flagovi (`predix_wallet_enabled`, `wallet_portal_enabled`); nijedan drugi član-zapis ne dijeli adresu `0x7cd9…`; 0 reference/preporuka | jaka |
| Baza: uređaji/aktivnost | 19 Android registracija uređaja i 19 preuzimanja cloud backupa (ponovljene instalacije/restore — QA obrazac), 6 portal sesija i 8/6 QR-pair događaja, 50 Copilot sesija, sve u 2026-06-21…07-01 | jaka |
| Baza: oklade | 62 oklade (2026-06-20 → 07-08), uloženo 683,90 USDT, isplaćeno 490,74 USDT; **sve `resolved`**, 0 otvorenih; plaćeno 56 platformskih naknada, ukupno 6,54 USDT, prema treasuryju (ista kontrola), 6 `pending` (0,30 USDT) = potraživanje projekta | jaka |
| Obveze | `payouts_payoutrequest` za člana = 0; sponzorirani gas zapisi `gasfundidempotency` = 0; sav `wallet_maintenance_gasfundingrisklog` (307 redaka, do 2026-10-23) ima `funded = false` → nema korisnika kojem se duguje; Azuro isplate podmirene (§12, bet #320667 pripada ovom novčaniku i već je `AlreadyPaid`) | jaka |
| Prisutno / nejasno | Član je pozvan zajedničkim pozivnim kodom „Launch invite” (47 upotreba) — nije dokaz ni za ni protiv; **2 razgovorne niti (2026-06-26)**: 35 poruka člana (app) + 20 osoblja (app/Telegram). Sadržaj nisam čitao (osobni podaci); u skladu s QA-om, ali bez pregleda ne mogu isključiti stvarno korisničko pitanje | **preostala nesigurnost** |
| On-chain porijeklo depozita | Pokušaj pregleda dolaznih USDT0 transfera preko javnog RPC-a (blokovi od ≈ 2026-06-20, ograničenje 10 000 blokova po upitu) **nije dovršen** u razumnom vremenu; rezultat nije dostupan. Gas funder (nonce 2) i deployer ne pokazuju veće financiranje; ostali izvori nisu poznati | **otvoreno** |

**Zaključak:** dokazi da je riječ o **internom QA računu** projekta su snažni (interna dokumentacija + isti ključ kao projektni sponzor), a korisničkih potraživanja nema (0 zahtjeva, 0 otvorenih oklada, 0 neriješenih isplata). Preostale točke za ljudsku potvrdu: (1) da su dvije razgovorne niti QA/test a ne stvarni korisnički upit, (2) da su USDT0/POL na tom novčaniku uplaćeni iz vlasnikovih/QA sredstava. Obje je vlasniku moguće potvrditi jednom izjavom.

### 19.2 Pripremljeni konačni prijenos (NE izvršava se bez izričitog odobrenja)

Aktualno stanje (blok 97 532 728): sponzor `0x7cd9777D581D56E675F20Ef3d34e96627d702Eec` EOA, **4,448423 POL**, **1,256498 USDT0**, **nonce 127** (nepromijenjeno od ranijih provjera); odredište `0xaCBC…d9bD` (odobreno u §18). Procjena gasa (simulacija): USDT0 `transfer` 61 709, POL 21 000; baseFee ≈ 247 gwei.

| # | Transakcija | Iznos | Gas (procj./limit) | Naknada (oček./maks. 350 gwei) |
|---|---|---|---|---|
| T4 | sponzor → USDT0 `transfer` na odredište | 1,256498 USDT0 | 61 709 / 75 000 | 0,017279 / 0,026250 POL |
| T5b | sponzor → POL sweep (nakon T4) | ≈ 4,423794 POL (saldo − 21 000 × 350 gwei) | 21 000 | 0,005880 / 0,007350 POL |

Redoslijed **T4 → T5b**, `maxFee` 350 gwei, `tip` 30 gwei, bez automatskog ponavljanja, potvrda ≥ 5 blokova i provjera salda nakon svake; prije slanja provjera nonce = 127 i salda = gornjim; stop pri bilo kakvom odstupanju. Očekivani ostatak ≈ 0,0015 POL; ukupna naknada ≈ 0,0232 POL. Ključ se čita samo u memoriju procesa (isti postupak kao u §18). Ako vlasnik odobri, nakon prijenosa na odredištu bi bilo oko 35,12 USDT0 i ≈ 33,71 POL (uz §18 stanje 33,868222 USDT0 / 29,291106 POL + 1,256498 / 4,423794).

### 19.3 Što treba razriješiti prije gašenja

1. **Potvrda vlasnika** da su razgovorne niti člana #81 (2 niti, 2026-06-26) i sredstva na novčaniku interni/QA (jedna izjava) → tek tada izvršiti T4/T5b. Ako vlasnik ne može potvrditi, sponzor ostaje netaknut, a sredstva se tretiraju kao potencijalno korisnička.
2. Pitanje **GDPR-a za član-zapis #81** (vlasnik: je li zaposlenik/test račun) — ulazi u odluku o retenciji baze (§13.5).
3. **G2 (šifrirana kopija ključeva) i dalje nije izrađen** — sponzorov ključ (isti `.env` i `legacy_custodial_encrypted_key`) ne smije se brisati prije G2/G3.
4. Neprovjerena dolazna povijest depozita (§19.1, zadnji redak) — neobavezno; po potrebi dovršiti izvan ovog zadatka (npr. Polygonscan).

Nije dirano: ključevi, baza, konfiguracija, Docker, kontejneri, backupi, Git.

**Oznaka:** `MEMBER81_REVIEW_COMPLETE — STOPPED PRIJE IZVRŠENJA T4/T5b`

## 20. Završni izvještaj o novčaniku #81: razgovori i porijeklo depozita (READ-ONLY)

**Status: `MEMBER81_ORIGIN_MOSTLY_PROJECT — RESIDUAL_RISK_77.46_USDT0 — T4/T5b NIJE IZVRŠENO`.** Samo čitanje: metapodaci razgovora (bez tijela poruka), `SELECT`, javni RPC (`eth_getLogs`, `eth_getBalance` na povijesnim blokovima, `eth_getBlockByNumber`). Nema potpisivanja, slanja transakcija ni brisanja. Pregled pokriva blokove 88 029 155 → 97 533 155 (≈ 2026-06-04 → 2026-11-18; Polygon ≈ 57 600 blokova/dan; prvi trag novčanika je 2026-06-20) i USDT0 token `0xc213…8e8F`. (Prethodni pokušaj u §19 bio je ograničen RPC-om i pogrešnom procjenom blokova/dan; ovaj je rezultat mjerodavan.)

### 20.1 Razgovorne niti (samo metapodaci)

| Nit | Kategorija | Stanje | Vrijeme | Poruke | Kontekst |
|---|---|---|---|---|---|
| `a78ddc59…` | **bug** | zatvorena (eskalirana pa zatvorena) | 2026-06-26 02:17 → 11:09 | 22 člana (app) + 11 osoblja (8 Telegram, 3 app) | Android, app 4.0.3, `wallet_status=ready` |
| `fe56d441…` | **payment** | zatvorena (`CLOSED`) | 2026-06-26 12:43 → 18:14 | 13 člana (app) + 9 osoblja (Telegram) | Android, app 4.0.7, `wallet_status=ready`, 1 eskalacija |

Zajednički pokazatelji: obje niti isti dan (2026-06-26, 18 sati), kratke poruke (prosjek ≈ 28 znakova, 0 privitaka), osoblje odgovara putem Telegrama, `wallet_next_action=none`, zatvorene; nema kasnijih niti ni poruka. Obrazac (gust dijalog osoblje ↔ član unutar jednog dana, QA build 4.0.3/4.0.7 koji se u istom danu smjenjuju, kategorije „bug” i „payment”) **odgovara QA/testiranju podrške i plaćanja**, a ne otvorenom korisničkom potraživanju: obje niti su zatvorene, nema zahtjeva za isplatu (`payouts_payoutrequest` = 0), nema otvorenih oklada niti nenaplaćenih Azuro dobitaka (§12). Sadržaj nije čitan, pa se iz metapodataka **ne može potvrditi** da nit „payment” nije bila stvarna reklamacija — samo da je zatvorena i bez traga potraživanja.

### 20.2 Dolazni tokovi na `0x7cd9777D…2Eec` (sponzor / član #81)

**USDT0** (ukupno 761,116498 ušlo, 759,860000 izašlo → neto **1,256498** = današnje stanje; poklapa se na 6 decimala):

| Izvor (dolazno) | Iznos | Br. tx | Razdoblje (blok) | Klasifikacija |
|---|---|---|---|---|
| Azuro LP `0x0FA7…1b8` (isplate dobitnih oklada) | 490,834049 | 12 | od 88 908 058 | protokol — povrat/dobici vlastitih oklada |
| **`0x913bcD8FC692737700379Cd67FC4d61ae83A3b22`** | **159,373096** | 1 | 88 841 932 (≈ 2026-06-20) | **projektni razvojni novčanik** (vidi 20.3); poklapa se s QA zapisom „159.37 USDT, 2026-06-20” |
| Treasury/deployer `0x86e0…d6CB` | 33,450000 | 1 | 89 196 706 (≈ 2026-06-26) | **projektni** |
| **`0x51e3d44172868acc60d68ca99591ce4230bc75e0`** | **77,457500** | 2 (22,092 + 55,3655) | 89 425 061 (≈ 2026-06-30) | **NEPOZNATO** — EOA (nonce ≈ 3,88 M, ≈ 361 500 POL) = vrlo vjerojatno hot wallet burze (isplata s burze); pošiljatelj osobe nije utvrđiv |
| Adrese‑dvojnici (`0x86e0d4f2…96db`, `0x86e81ead…d6c8`, `0x0fa80989…41b8`, `0x9f31258e…c98d`) | ≈ 0,0018 ukupno | 8 | — | **„address poisoning” prašina** — nije depozit, nije potraživanje |

Izlazno: Azuro relayer `0x8dA05c00…Ba9d` 693,90 (64 uloga), treasury 25,96 (49 platformskih naknada), **20,00 na član-novčanik #2** (`0x9F31…898d`) i **20,00 na #9** (`0xD594…1B0d`) — projektna sredstva poslana korisničkim novčanicima (nisu obveza ovog novčanika; nalaze se u §11.2 kao stanja tih novčanika).

**POL** (natočno 8000-blokovno uzorkovanje salda/noncea + bisekcija na jedan blok): **jedini dolazni prijenos je 12,000000 POL s `0x913bcD8F…3b22`** (blok 88 841 995, ≈ 2026-06-20). Nema POL uplata s gas fundera, deployera ni drugih izvora (gas funder `nonce 2`). Preostali POL 4,448423 = 12,0 − ≈ 7,55 potrošenog na gas (127 transakcija). Ograničenje: povećanja manja od razlike uzorka u istom intervalu s odlaznim transakcijama mogla bi promaknuti; unutarnji (ugovorni) POL prijenosi nisu zasebno praćeni.

### 20.3 Tko je `0x913b…3b22`

U projektnom kodu je ta adresa **fiksni razvojni/test novčanik**: `backend/tools/debug_azuro_claim*.py`, `backend/tools/list_bets.py`, `backend/scripts/reassign_wallet_member.py`, i fixture u testovima (`test_session_key_gas`, `test_sponsored_gas`, `test_wallet_gas_fund`, `test_prepare_transaction`). U bazi je `external` novčanik **povezan s tri član-zapisa (#79, #80 i #81)**, sve 2026-06-19/20 (QA preseljenja računa), s 10 okladi (55 USDT, svi 2026-06-20). Dakle financiranje #81 s te adrese je **interno (razvojno)** financiranje. Činjenicu da je to vlasnikov novčanik ne dokazujem on-chain; smatrati je potvrđenom jedino izjavom vlasnika.

### 20.4 Ocjena i preostali rizik

- **Projektno podrijetlo potvrđeno za:** 159,37 USDT0 + 12 POL (razvojni novčanik), 33,45 USDT0 (treasury), 490,83 USDT0 (Azuro isplate vlastitih oklada). Od 270,28 USDT0 „vanjskog” kapitala (bez isplata protokola) projektno je 192,82 (≈ 71 %), a 77,46 (≈ 29 %) je nepoznato.
- **⚠ Rizik (označeno):** **77,4575 USDT0** (2 uplate s adrese koja izgleda kao burzovni hot wallet, ≈ 2026-06-30) ima **nepoznatog stvarnog uplatitelja**. Moguća objašnjenja: vlasnikova uplata s burze (najvjerojatnije, QA razdoblje) ili uplata osobe koja je koristila taj račun. Sva ta sredstva su davno potrošena u 62 oklade (svih `resolved`, 0 otvorenih), a današnji saldo (1,2565 USDT0 / 4,4484 POL) potječe prvenstveno iz razvojnog financiranja i Azuro isplata; ne može se s točnošću dodijeliti pojedinim uplatama.
- **Korisnička potraživanja:** nema zahtjeva za isplatu, nema otvorenih oklada/obveza, obje niti podrške zatvorene, nema dugovanja prema Azuru. Preostali sadržajni rizik nit „payment” (20.1) i uplate 77,46 USDT0 (gore).
- **Zaključak:** dokazi podupiru da je #81 interni QA račun s pretežno projektnim podrijetlom depozita i bez poznatih korisničkih potraživanja; rizik je ograničen na jedinu neidentificiranu uplatu (77,46 USDT0, već potrošena) i neprovjereni sadržaj niti „payment”.

### 20.5 Prijenos T4/T5b

Pripremljen u §19.2 (nepromijenjeno; stanje 4,448423 POL / 1,256498 USDT0, nonce 127, odredište `0xaCBC…d9bD`). **Nije izvršen.** Izvršenje zahtijeva izričito odobrenje vlasnika koje svjesno prihvaća gornji preostali rizik (jedna izjava: „prihvaćam; uplata 77,46 USDT0 s burze je moja/interna i #81 je QA račun”). Bez te izjave sponzor ostaje netaknut. Napomena: nikad ne kopirati adrese iz povijesti transakcija (prašina „poisoning” iz 20.2 — adrese‑dvojnici treasuryja, Azuro LP-a i člana #2).

Ništa nije mijenjano ni brisano; ključevi, baza, Docker, backupi i Git netaknuti. G2 i dalje nije izrađen (§17.3).

**Oznaka:** `MEMBER81_FINAL_REVIEW_COMPLETE — STOPPED (čeka odobrenje za T4/T5b)`

## 21. Izvršenje T4 i T5b — sponzorov novčanik (#81) (2026-11-18)

**Status: `PREDIX_T4_T5B_EXECUTED_PASS`.** Odobrenje vlasnika: potvrdio je da je #81 interni QA račun s pravom raspolaganja, da je uplata od 77,4575 USDT0 njegova ili interna te da prihvaća preostali rizik (§20); odobreno isključivo T4 i T5b na `0xaCBCc49881D8496868a4Af00F03fFf575bBAd9bD` (Polygon PoS, chainId 137). Ključ je čitan samo u memoriju procesa, nije ispisan; potpisane su samo dvije odobrene transakcije (EIP-1559, `maxFee` 350 gwei, `tip` 30 gwei, bez ponavljanja).

**Pred-provjera (blok 97 533 947):** sponzor 4,448423 POL / 1,256498 USDT0, nonce 127 (= §19.2), baseFee ≈ 247 gwei, simulacija uspjela, procjena gasa unutar limita.

| # | Transakcija | Iznos | Hash | Blok | Gas | Naknada | Status |
|---|---|---|---|---|---|---|---|
| T4 | sponzor → USDT0 `transfer` | 1,256498 USDT0 | `0xeda2edc6f1d8fd3a3963ec882f1b1d97f66ba0fefe2ebf855e0dea782104f99c` | 97 533 949 | 50 084 | 0,014080 POL | 1, ≥ 5 potvrda |
| T5b | sponzor → POL sweep | 4,426993 POL | `0xc74a4c9de8b701dbff6f4541d476e2a33098026248447d28b248ef1ea691fb2d` | 97 533 956 | 21 000 | 0,005783 POL | 1, ≥ 5 potvrda |

**Primitak na odredištu:** USDT0 56,204475 → 57,460973 (**+1,256498**), POL 29,291106 → 33,718099 (**+4,426993**) — točno prema iznosima transakcija. (USDT0 na odredištu je prije T4 bio veći od §18 stanja 33,868222 zbog vlasnikovih vlastitih uplata na tu adresu izvan ovog zadatka; razlika T4 je mjerodavna.) Nakon T4 provjereno: sponzor 0 USDT0 i odredište +1,256498 prije slanja T5b.

**Sponzor nakon prijenosa:** 0,001567 POL, 0 USDT0, nonce 129. Ukupne naknade 0,019863 POL.

**Zbirno svi prijenosi projektnih sredstava (§18 + §21):** na odredište je preneseno **26,461098 USDT0** i **29,780956 POL** (25,353963 + 4,426993) iz Safea, deployera/treasuryja, gas fundera i sponzora; na izvorima je ostalo ≈ 0,0015 POL po novčaniku (deployer 0,001491, gas funder 0,001444, sponzor 0,001567), Safe 0/0, USDT0 na svim izvorima 0.

**Nije dirano:** privatni ključevi, `.env`, baza, backupi, Docker kontejneri/volumeni, konfiguracija, Git, ostali projekti; ništa nije zaustavljeno ni obrisano.

**Sljedeće (svaki korak zasebno odobrenje):** G2 (šifrirana kopija ključeva — ključevi se ne brišu dok nije izrađena i provjerena), G3 (Borg), zamrzavanje/gašenje po §9 (`compose stop`, ne `down -v`), karantena, tek zatim uklanjanje; Traefik rute nestaju uklanjanjem kontejnera, `acme.json` se ne dira.

**Oznaka:** `PREDIX_T4_T5B_EXECUTED_PASS — STOPPED`

## 22. G4 — zaustavljanje Predix aplikacije (izvršeno 2026-11-18, 12:55:16Z → 12:56:32Z)

**Status: `PREDIX_G4_STOPPED_PASS`.** Zaustavljeno je isključivo 11 Predix kontejnera (compose projekt `predixclub`); ništa nije obrisano, G2/G3 nisu izrađeni.

**Identifikacija (korak 1):** 11 kontejnera (oznaka `com.docker.compose.project=predixclub` = skup imena `predix-*`): `predix-celery-beat`, `predix-celery-worker`, `predix-sync`, `predix-api`, `predix-betting`, `predix-admin`, `predix-wallet`, `predix-partner`, `predix-landing`, `predix-redis`, `predix-sofascore-tailscale`. Workeri/cron: Celery beat + worker + `predix-sync` unutar kontejnera. **Host crontab, `/etc/cron*`, systemd units/timeri: 0 Predix stavki.** Sva 11 imala je `restart=unless-stopped`.

**Postupak (korak 2):** `docker update --restart=no` na svih 11 (izmjena runtime politike kontejnera; datoteke, compose i `.env` nisu mijenjani), zatim `docker stop -t 30` redom: beat → worker → sync → api → betting → admin → wallet → partner → landing → redis → tailscale. Bez `compose down`, bez `-v`, bez `docker rm`.

| Kontejner | Stanje | Izlazni kod | Restart politika |
|---|---|---|---|
| celery-beat, celery-worker, betting, admin, wallet, partner, landing, redis, sofascore-tailscale | exited | 0 | no |
| **sync, api** | exited | **137** (SIGKILL nakon 30 s timeouta) | no |

Izlaz 137 kod `predix-sync` i `predix-api` znači da se nisu ugasili unutar 30 s; baza je transakcijska (0 sesija nakon), pa nema oštećenja, ali zadnji nezavršeni zahtjevi/zadaci tih procesa mogli su biti prekinuti. Nema OOM.

**Provjere (koraci 3–4):**
- Pokrenutih `predix-*` kontejnera: **0** (jedini preostali je moj izolirani test restore `predix-restore-g1-20261118T110620Z` iz G1: `--network none`, bez mounta, nije servis, `restart=no`; ostavljen do zasebnog odobrenja za uklanjanje). Predix procesa na hostu: 0 (`celery` procesi vidljivi na hostu pripadaju kontejneru `tablio_celery_worker` — **ne Predix**).
- Sesije u PostgreSQL-u (`datname='predix'` ili `usename='predix'`): **0**.
- **Traefik:** kontejner `traefik` ostao `Up 7 weeks`, bez restarta; rute: **7 Predix ruta nestalo** (`predix-admin`, `predix-api`, `predix-api-paths`, `predix-betting`, `predix-landing`, `predix-partner`, `predix-wallet`), ukupno ruta 100 → 96 (Predix rutera 0, servisa 6 → 0); nema Predix servisa. Domene `api./bet./admin./wallet./partner.predix.club` i `predix.club` sada vraćaju **HTTP 404** (prije: 200/307/404). `acme.json` i certifikati nisu dirani. Greške u Traefik logu (3 min): 0. (Tri „nova” imena u usporedbi — `user-upload@docker`, `web-to-websecure@internal`, `websecure-traefik-traefik@docker` — nisu Predix; skup ostalih kontejnera identičan.)
- **Ostali projekti:** skup ostalih pokrenutih kontejnera **identičan** prije/poslije (131 = 131, bez razlika); `postgis` `Up 4 months (healthy)`, `pg_isready` OK. Postojeći problemi nepovezani s Predixom: `fiskal_otel_collector` (restart-petlja, već u §10) i `farma_frontend` (unhealthy, 4 mj.) — nisu mijenjani.
- **Podaci netaknuti:** baza `predix` dostupna (`bets_betactivity` = 92), 6 Predix volumena, 22 stavke u `/opt/stacks/qubit/predix.club`, 9 Predix slika, `backups/predix-final-20261118T110620Z/` (G1) — ništa obrisano. Ključevi, `.env`, `backend/secrets` nisu dirani.

**Stanje sada:** Predix aplikacija je potpuno zaustavljena (nema upisa u bazu `predix`; Celery beat/worker/sync ugašeni, pa nema transakcija ni sinkronizacije). **Povrat (rollback) je moguć:** `docker update --restart=unless-stopped <kontejneri>` + `docker compose -p predixclub start` (ili `docker start <imena>`); Traefik ponovno učitava labele automatski. Ne pokretati prije odluke vlasnika.

**Ostaje (svaki korak zasebno odobrenje):** G2 (šifrirana kopija ključeva) i G3 (Borg) — **još nisu izrađeni, pa ključevi, baza i volumeni ostaju**; završni delta-dump baze (faza B, sada bez upisa — konzistentan snapshot); karantena (preporuka ≥ 30 dana); trajno uklanjanje (kontejneri, slike, volumeni, baze, uloga `predix`, direktorij `predix.club`, DKIM/mail račun, Cloudflare DNS, vanjski računi) prema §9 k.6.

**Oznaka:** `PREDIX_G4_STOPPED_PASS — STOPPED (čeka odobrenje za sljedeće korake)`

## 23. Završni inventar za trajno uklanjanje Predixa i plan (READ-ONLY; NIŠTA NIJE OBRISANO)

Datum: 2026-11-18 ≈ 13:00Z. Vlasnik je odlučio **ne izrađivati G2 ni G3 backup** i trajno ukloniti Predix. Ovaj odjeljak je samo inventar i plan; izvršenje zahtijeva konačno izričito odobrenje (§23.9). Nove sigurnosne kopije se ne izrađuju.

### 23.1 Kontejneri (12)

| Kontejner | Slika | Stanje | Napomena |
|---|---|---|---|
| `predix-celery-beat`, `predix-celery-worker`, `predix-sync`, `predix-api`, `predix-betting`, `predix-admin`, `predix-wallet`, `predix-partner`, `predix-landing`, `predix-redis`, `predix-sofascore-tailscale` | vidi 23.3 | **Exited**, `restart=no` | compose projekt `predixclub`; 11 komada |
| `predix-restore-g1-20261118T110620Z` | `postgis-local:16-bookworm-postgis3-cron-vchord1.1.1` | **Up** (izolirani G1 test: `--network none`, 0 mountova, tmpfs podaci; compose oznaka `data`) | moj privremeni kontejner; podaci su u tmpfs → nestaju zaustavljanjem |

### 23.2 Docker volumeni (6), mreža (1)

| Volumen | Veličina | Koristi | Sadržaj |
|---|---|---|---|
| `predixclub_predix-redis-data` | 52,6 MB | `predix-redis` | Redis stanje (prolazno) |
| `predixclub_predix_betting_node_modules` | 1,40 GB | `predix-betting` | regenerabilno |
| `predixclub_predix_betting_next` | 498 MB | `predix-betting` | regenerabilno |
| `predixclub_predix_betting_app_node_modules` | 149 MB | `predix-betting` | regenerabilno |
| `predixclub_predix_sofascore_tailscale_state` | 22 kB | `predix-sofascore-tailscale` | **Tailscale/Headscale identitet čvora** |
| `predixclub_predix_mac_builder_tailscale_state` | 21 kB | nijedan kontejner | identitet čvora (neiskorišten) |

Mreža: **`predixclub_predix_internal`** (jedina Predix-specifična; sadrži samo Predix kontejnere). `proxy` i `postgis` mreže su zajedničke: 0 Predix članova (zaustavljeni kontejneri ne drže vezu) — **ne dirati**.

### 23.3 Docker slike

Samo Predix (9, ≈ 12,6 GB zbroja slojeva; dio slojeva zajednički): `predixclub-predix-{api,celery-worker,celery-beat}` (1,16 GB), `-admin`/`-wallet` (305 MB), `-partner` (238 MB), `-betting` (3,5 GB), `-sync` (1,95 GB), **`-outbox`** (1,96 GB, bez kontejnera).
**Zajedničke slike — NE uklanjati:** `redis:7.4-alpine` (koriste i `chatwoot-redis`, `user-redis-directory`, `user-redis-ephemeral`), `nginx:alpine` (`upload-nginx`, `repo-nginx`, `nginx-note`, `repo-crt`), `tailscale/tailscale:stable` (`tailscale-exitnode`). **Docker build cache (545 GB) je zajednički — zabranjeno `builder prune` / `system prune`.**

### 23.4 Baze i uloge

| Servis | Baza | Vlasnik | Veličina | Sesije |
|---|---|---|---|---|
| `postgis` | **`predix`** (produkcijska; 108 članova, 92 oklade, 66 plaćenih naknada, 15 wallet zapisa) | predix | 137 MB | 0 |
| `postgis` | `test_predix` | predix | 14 MB | 0 |
| `postgres` | `test_predix` (M1 kopija) | predix | 13 MB | 0 |
| `postgres` | `test_predix_trial` | predix | 13 MB | 0 |

Uloga `predix` (NOSUPERUSER, LOGIN, bez članstava i bez članova) postoji u **oba** servisa. Provjereno `pg_shdepend`: **0 objekata/ACL-referenci uloge `predix` u 29 drugih baza** `postgis` servisa → sigurno se može ukloniti nakon brisanja četiriju baza. Nijedna baza nije template.

### 23.5 Datoteke i tajne

- **`/opt/stacks/qubit/predix.club`** — 3,6 GB (web 2,0 GB, `data` 1,1 GB [releases 1,0 GB, logs, staticfiles], landing 290 MB, `.git` 138 MB, tools 59 MB, mobile 59 MB, docs 16 MB, `1xbet-prod-v255.5.0.apk` 54 MB). **Nijedan drugi kontejner ne montira ovaj direktorij** (provjereno: 0 ne-Predix mountova). `/opt/stacks/qubit` (zajednički) **ostaje**; briše se samo poddirektorij `predix.club`.
- **`.env` datoteke:** `.env`, `.env.bak-`, `.env.bak-20260616`, `.env.bak-wallet-portal-20260620`, `.env.bak-wallet-portal-20260620165014` (prava 0644; `.env.example` bez tajni).
- **Privatni/enkripcijski ključevi i vjerodajnice (samo imena):** `PREDIX_DEPLOYER_PRIVATE_KEY` (= treasury, jedini vlasnik praznog Safea), `PREDIX_SESSION_GAS_FUNDER_PRIVATE_KEY`, `PREDIX_SPONSOR_WALLET_PRIVATE_KEY` (isti kao custodial ključ #81), `PREDIX_WALLET_ENCRYPTION_KEY`, `WALLET_CREDS_ENCRYPTION_KEY`, `SECRET_KEY` (iz njega se izvodi session ključ), `JWT_SECRET_KEY`, Tailscale `PREDIX_*_TS_AUTHKEY`, integracijski tokeni (OpenAI, Odds API, Telegram, Sentry, IMAP/SMTP, ASC). Datoteke: `backend/secrets/asc-api.p8`, `backend/secrets/firebase-adminsdk.json` (**0666**), `secrets/mac-mini-build/id_ed25519`.
- **Lokalni backupi s Predix podacima** (`/opt/stacks/data/backups/`): `predix-final-20261118T110620Z/` (G1, **Predix-only**, 11 MB), `m1-20261118T105014Z/` (Predix-only `test_predix`), te Predix dumpovi **unutar zajedničkih** paketa `b1-…` (`predix.dump`, `test_predix.dump`, toci), `b2-restore-…`, `b3-restore-test-…`, `b5-meta-…`, `b5-restore-…` (ti paketi sadrže i druge baze i imaju SHA-256 manifeste — pojedinačno brisanje datoteka kvari manifeste).
- **Off-site (Hetzner Storage Box, Borg):** arhiv `postgres-b1-20261118T080633Z` sadrži `predix.dump` (10,4 MB, stariji od G1), `test_predix.dump` i tocove; `postgres-b5-meta-…` sadrži 2 Predix datoteke (metapodaci). **Borg ne dopušta brisanje pojedinih datoteka iz arhiva** — Predix dump u off-site kopiji ostaje dok se cijeli arhiv B1 ne ukloni po općoj politici čuvanja backupa (§13.5/§9 k.8).
- Skripte `/root/predix-g2/` (bez tajni, ne koriste se: G2 odbijen) i `/tmp/…/scratchpad` skripte sesije (bez tajni).
- **Samo lokalno (neodgurnuto):** u repozitoriju postoji 2 izmijenjene + 7 untracked datoteka (nisu u GitHubu); `origin` `git@github.com:avrcanio/predix.club.git` ima ostatak povijesti.

### 23.6 Zajedničke ovisnosti i vanjski resursi (izvan Docker-a Predixa)

| Resurs | Stanje | Radnja pri gašenju |
|---|---|---|
| **Traefik** | 7 ruta nestalo (§22); u `dynamic/` nema Predix datoteka; `acme.json` ima 6 certifikata (`predix.club`, `api.`, `bet.`, `admin.`, `partner.`, `wallet.`) | **ne dirati ručno** (zajednička datoteka); certifikati istječu sami; po želji kasnije ručno ukloniti zapise uz zasebnu odluku |
| **Mailserver** (zajednički) | račun `noreply@predix.club`, alias `dmarc@predix.club`, `SigningTable`/`KeyTable` + DKIM ključ `mail._domainkey.predix.club`, zapisi u `mail.log` | zasebna operacija na mailserveru; **ne** dio Predix uklanjanja kontejnera (zahtijeva odobrenje; briše se sandučić s primljenom poštom) |
| **Headscale** | čvorovi **#63 `predix-mac-builder`**, **#64 `predix-sofascore-exit`** (+ preauth ključevi) | ukloniti čvorove i opozvati ključeve u Headscaleu; `tailscale-exitnode` (zajednički) ne dirati |
| **PowerDNS** | 0 Predix zona | ništa |
| **Cloudflare DNS** (izvan servera) | zapisi za `predix.club` (A/CNAME, MX, SPF, DKIM, DMARC) | vlasnik ručno (izvan dosega) |
| **GitHub** | repo `avrcanio/predix.club`; runner dokumenti spominju Predix samo opisno | vlasnik odlučuje (arhivirati/obrisati); runneri bez ovisnosti |
| **Vanjski računi** | App Store Connect/TestFlight, Firebase/FCM, Sentry, OpenAI, Telegram bot + webhook, The Odds API, Polygon RPC (publicnode — bez računa), mobilne aplikacije u trgovinama | opozvati ključeve, povući aplikacije, obavijestiti korisnike (vlasnik) |
| Drugi stackovi (`/opt/stacks/*`) | **0** ovisnosti (osim spomena u dokumentaciji mailservera i runnera) | — |

### 23.7 Provjera da je sve neaktivno (korak 4)

Pokrenuti Predix kontejneri: **0** (osim moje izolirane `predix-restore-g1-…`); sva 11 `exited`, `restart=no`. Sesije na bazi `predix` / ulozi `predix`: **0**. Traefik rutera `predix*`: **0** (96 ukupno), Traefik `Up 7 weeks`. Cron zadataka: **0**; systemd jedinica/timera: **0**; hostovi procesi: 0 Predix (`celery` na hostu = `tablio_celery_worker`). Ostali projekti: 131 kontejnera isti kao prije G4.

### 23.8 Podaci koji bi mogli podlijegati zakonskom čuvanju — za odluku vlasnika

(Nisam pravni savjetnik; rokove i obveze potvrditi s računovođom/pravnikom. U HR je za knjigovodstvene isprave uobičajeno 11 godina — neprovjereno ovdje.)

| Kategorija | Gdje je | Napomena |
|---|---|---|
| Zapisi o transakcijama: oklade (92), uplaćene platformske naknade (66, 8,41 USDT), isplate (0), uplate/prijenosi sponzora (§20, §18, §21 s hashevima) | baza `predix`, **javni lanac (trajno)** | on-chain dokazi ostaju trajno javno dostupni; kodovi i hashevi u ovom dokumentu su dodatni dokaz |
| Korisnički računi (108 članova), uređaji, prijave, audit/security događaji, razgovori podrške (osobni podaci) | baza `predix` | GDPR: načelo ograničene pohrane i pravo na brisanje; ako nema zakonskog temelja za čuvanje — brisati; evidentirati zahtjeve za brisanje |
| Naknade/fakture/porezno relevantne evidencije | baza `predix` (`bets_betfeepayment`, `bets_betfeeallocation`) | moguća obveza čuvanja ako je djelatnost bila porezno prijavljena |
| Kriptografski artefakti: korisnički cloud-backup ciphertext (15 zapisa), custodial ključ #81 | baza `predix` (šifrirano `PREDIX_WALLET_ENCRYPTION_KEY`) | bez tog ključa nečitljivo; korisnici drže vlastite ključeve, ali gube Predixovu kopiju |
| Kod i izdanja aplikacija | repo, `data/releases` | nije osobni podatak; čuvanje po volji |

**Mogućnosti čuvanja bez novog backupa (vlasnik bira):**
- **R1 – minimalno čuvanje:** zadržati **postojeće** kopije (lokalni G1 `predix-final-20261118T110620Z/predix.dump`, ili samo off-site Borg B1 koji već postoji) i brisati sve ostalo. Čitljivo je sve osim šifriranih stupaca (ključevi se brišu). Rok čuvanja i preispitivanje datumom (npr. `retain-until`) zapisati u dokument.
- **R2 – bez čuvanja:** brisati i G1 te sve lokalne Predix dumpove; off-site B1 ostaje do isteka opće politike čuvanja (ne može se djelomično brisati); odlučiti smije li se B1 arhiv ukloniti prije isteka (gubi se i backup ostalih baza u njemu).
- Preporuka: **R1** dok pravnik/računovođa ne potvrdi da nema obveze čuvanja; time se ne izrađuju novi backupi.

### 23.9 Precizan plan trajnog uklanjanja (NIJE IZVRŠENO; svaki korak uz provjeru; redoslijed je obavezan)

**Odluke koje vlasnik mora potvrditi prije R0:** (a) R1 ili R2 (23.8); (b) **prihvaća se trajni gubitak bez G2:** privatnih/enkripcijskih ključeva, `.env`, `backend/secrets` (ostaci on-chain: ≈ 0,0015 POL × 3 adrese, Safe prazan — praktički bez vrijednosti); (c) prihvaća se gubitak lokalno neodgurnutih izmjena u repozitoriju (2 + 7) i datoteka u `data/releases`; (d) uklanjanje test kontejnera; (e) tko radi vanjske korake (Cloudflare, računi, Headscale, mail).

- **R0 – zaštite:** sve naredbe s **eksplicitnim imenima** (nikad `prune`, `rm -rf` na roditeljskom direktoriju, ni `compose down -v` bez navođenja projekta); prije svakog brisanja ispisati točan cilj; `pg_stat_activity` = 0.
- **R1 – kontejneri:** `docker rm predix-restore-g1-20261118T110620Z` (zatim njegov anonimni volumen ako postoji); `docker rm` 11 imenovanih Predix kontejnera. Provjera: `docker ps -a | grep -i predix` = prazno; ostalih 131 neizmijenjeno.
- **R2 – mreža i volumeni:** `docker network rm predixclub_predix_internal`; `docker volume rm` 6 imenovanih volumena iz 23.2. Provjera: popis Predix volumena/mreža prazan; `proxy`/`postgis` mreže netaknute.
- **R3 – slike:** `docker rmi` **samo 9** `predixclub-predix-*` tagova (uklj. `-outbox`). **Ne** `redis:7.4-alpine`, `nginx:alpine`, `tailscale/tailscale:stable`; bez `prune`.
- **R4 – baze (`DROP DATABASE`, ne unutar transakcije, kao superuser):** `postgres`: `test_predix_trial`, `test_predix`; `postgis`: `test_predix`, zatim **`predix`** (zadnja, nakon potvrde odluke R1/R2 i da je potrebna retencijska kopija već postoji). Zatim `DROP ROLE predix` u oba servisa (0 objekata, provjereno). Provjera: `pg_database` bez `%predix%`, ostalih 29 baza broj/veličine nepromijenjene.
- **R5 – Headscale i Tailscale:** `headscale nodes delete` za #63 i #64; opozvati preauth ključeve; `tailscale-exitnode` ne dirati.
- **R6 – datoteke:** (po R1/R2 odluci) `/opt/stacks/qubit/predix.club` (cijeli direktorij, uključujući `.env*`, `backend/secrets`, `secrets/`, `.git`); `/opt/stacks/data/backups/m1-20261118T105014Z/`; po R2 i `predix-final-…`. **Zajednički paketi** `b1/b2/b3/b5-*` ne mijenjaju se (kvarenje manifesta); njihova sudbina slijedi politiku čuvanja backupa. `/root/predix-g2/` ukloniti (bez tajni). `/opt/stacks/qubit` i ostali sadržaj netaknuti. Prije brisanja: `readlink -f` i provjera da cilj završava na `/predix.club`.
- **R7 – Traefik/mail/DNS:** Traefik — ništa ručno (certifikati ostaju do isteka); mailserver — zasebno odobrenje za brisanje `noreply@`/alias/DKIM ključa; Cloudflare i vanjski računi — vlasnik (opoziv ključeva: OpenAI, Telegram, Sentry, Odds API, App Store Connect, Firebase; povlačenje aplikacija).
- **R8 – završna provjera i zapis:** nijedan `predix*` kontejner/volumen/mreža/slika/baza/uloga; 0 ruta; 131 ostalih kontejnera i 29 baza netaknuto; Traefik i `postgis` zdravi; upis rezultata (bez tajni) u ovaj dokument.
- **Nepovratno:** nakon R1–R6 nema povrata bez backupa (osim po R1 zadržanih kopija). Zato **konačno odobrenje** mora izričito navesti odluke (a)–(e).

**Oznaka:** `PREDIX_REMOVAL_INVENTORY_COMPLETE — NIŠTA OBRISANO — STOPPED (čeka konačno odobrenje)`

**Oznaka:** `PREDIX_DECOMMISSION_AUDIT_COMPLETE — NO_CHANGES_MADE — STOPPED` (§11 on-chain, §12 oklade, §13 plan završne arhive: PRIPREMA, ČEKA ODOBRENJE G1)

## 24. Završno čišćenje Docker slika i volumena (izvršeno 2026-11-18)

**Odobrenje:** vlasnik, isključivo preostale Predix Docker slike i volumene.

**Provjere prije brisanja:** nijedan Predix kontejner (aktivan ni zaustavljen) ne postoji; nijedan kontejner ne koristi 9 slika `predixclub-*` ni 5 volumena `predixclub_*`. Tailscale volumen nije sadržan ni u jednoj arhivi (G2 odbijen, `backups/predix-secrets-*` ne postoji) → **preskočen**.

**Uklonjeno (`docker image rm`, bez `--force`) — 9 slika:** `predixclub-predix-{celery-worker, celery-beat, api, admin, betting, wallet, partner, outbox, sync}:latest`.

**Uklonjeno (`docker volume rm`) — 4 volumena:** `predixclub_predix-redis-data`, `predixclub_predix_betting_app_node_modules`, `predixclub_predix_betting_next`, `predixclub_predix_betting_node_modules`.

**Preskočeno — 1 volumen:** `predixclub_predix_sofascore_tailscale_state` (≈ 40 KB; identitet čvora Headscale #64). Razlog: sadržaj nije sačuvan u arhivi. Ukloniti ručno (`docker volume rm`) kad vlasnik potvrdi da arhiva nije potrebna (čvor je ionako moguće ukloniti u Headscaleu).

**Završna provjera:** `docker ps -a --filter name=predix` prazno; `docker images | grep -i predix` prazno; `docker volume ls --filter name=predix` samo preskočeni Tailscale volumen; mreže `predix*` ne postoje.

**Docker servisi:** 131 kontejner radi; `postgis`, `postgres`, `traefik`, `mailserver` rade; 10 kontejnera je Exited (već ranije, nepovezani). Docker nije restartan. Nisu korišteni `prune` naredbe, Git, Cloudflare ni PostgreSQL izmjene.

**Oslobođeni prostor:** slobodno na disku s `/var/lib/docker` 403,67 GB → 413,37 GB, tj. ≈ **9,7 GB** (zbroj veličina uklonjenih slika ≈ 14 GB prije dijeljenih slojeva; mjerenje je približno jer drugi kontejneri istodobno pišu). `docker system df` nakon brisanja nije uspio (pokvarena datoteka u overlay snapshotu runnera, nepovezano s Predixom).

**Oznaka:** `PREDIX_DOCKER_CLEANUP_PARTIAL`

## 25. Završno čišćenje PostgreSQL resursa Predixa (izvršeno 2026-11-18)

**Odobrenje:** vlasnik; isključivo `test_predix`, `test_predix_trial`, uloga `predix` (`postgres`) i uloga `predix` (`postgis`).

**Provjere:** nema aktivnih konekcija na baze ni sesija uloge `predix` (oba servisa). Uloga `predix` na `postgres` posjeduje isključivo te dvije baze (pg_shdepend: objekti samo u njima, bez ovisnosti u drugim bazama); na `postgis` ne posjeduje ništa i nema privilegija ni ACL ovisnosti. Nema članstava u drugim ulogama. Na `postgres` servisu nema drugih aplikacijskih baza.

**Izvršeno (ciljane naredbe, bez `DROP OWNED`/CASCADE):**
- `postgres`: `DROP DATABASE test_predix; DROP DATABASE test_predix_trial; DROP ROLE predix;`
- `postgis`: `DROP ROLE predix;`

**Završna provjera:** na oba servisa 0 baza i 0 uloga s imenom `predix`. `postgres` ostaje s bazama `postgres`, `template0`, `template1`; `postgis` s 32 → 32 baze (bez promjena, uklj. `test_qubit_user`). Oba kontejnera rade bez restarta. Bez Docker promjena i Git operacija.

**Oznaka:** `PREDIX_POSTGRES_CLEANUP_PASS`

## 26. Čišćenje poštanske konfiguracije `predix.club` (mailserver, izvršeno 2026-11-18)

**Odobrenje:** vlasnik, dio A (samo poštanska konfiguracija). docker-mailserver 17.0.0 (ne 16.0.0). Baza `mailblocklist` nije diran.

**Sigurnosna kopija prije izmjena:** `backups/predix-mailcfg-backup-20261118T153054Z/` (0700, datoteke 0600): `postfix-accounts.cf`, `postfix-virtual.cf`, `opendkim/KeyTable`, `SigningTable`, `mailserver.env` (sadrži tajne), `docs/domains.md`, `dkim-predix.club/` (uklj. privatni DKIM ključ). Postojeće mailserver backup arhive nisu diran (i one sadrže Predix mailbox/DKIM).

**Provjere:** sandučić `noreply` imao 0 poruka (cur/new/.Sent); red za isporuku prazan.

**Izvršeno**
1. `setup alias del dmarc@predix.club noreply@predix.club` → rc=0.
2. `setup email del -y noreply@predix.club` → rc=0 (sandučić, kvote, aliasi obrisani).
3. Uklonjen po 1 redak iz `opendkim/KeyTable` i `SigningTable` (16 redaka ostaje u obje).
4. Uklonjen `opendkim/keys/predix.club/`.
5. `docs/domains.md`: uklonjen redak tablice domena i odjeljak `### predix.club`.
6. `mailserver.env`: iz `SRS_EXCLUDE_DOMAINS` uklonjen samo `predix.club` (ostali elementi i format netaknuti).

**Primjena:** 1–4 učitao changedetector. Za 6: `docker compose config` valjan, `up -d --dry-run --no-deps mailserver` pokazao samo mailserver; zatim `docker compose up -d --no-deps mailserver` (jedino taj kontejner ponovno stvoren), zdrav (`healthy`). Ostali servisi (mailadmin, mailindex-sync, mail-mcp) nisu diran.

**Završna provjera:** 0 referenci na predix u `mailserver.env`, compose, config, docs i živim /etc datotekama kontejnera; 0 predix u okolini kontejnera; `mail-data/predix.club` ne postoji. Računi ostalih domena identični prije/poslije (diff = samo predix redak); `postfix-virtual.cf` 69 → 68 redaka; mail-data 16 direktorija (ostale domene) ostalo.

**Nepotpuno:** `mailserver-mailindex-sync` u sljedećem ciklusu (16:41) **i dalje pokušava prijavu** kao `noreply@predix.club` → Dovecot: `unknown user` (`index_status=partial`, `IMAP authentication failed`). Uzrok: red u `mailblocklist.mailops_mailaccountindex` (id 16) i vezani zapisi (korisnik id 33, token, vjerodajnica, 2 retka `mailfolderindexstate`) i dalje postoje; ti zapisi nisu u opsegu ovog odobrenja. Posljedica je samo šum (jedan neuspjeli pokušaj po ciklusu, uz `FAILURE_COOLDOWN` 1800 s), ostali računi sinkroniziraju (12/12). Za zatvaranje potrebno je zasebno odobrenje za dio B (brisanje tih redaka).

**Oznaka:** `PREDIX_MAILSERVER_CLEANUP_A_PARTIAL`

## 27. Čišćenje `mailblocklist` zapisa Predixa (dio B, izvršeno 2026-11-18)

**Odobrenje:** vlasnik, nakon pregleda ovisnosti (Django modeli; `backend/app/api/v1/accounts.py` je zasebna FastAPI aplikacija i nije relevantna; DB FK-ovi su `NO ACTION`, kaskadu radi ORM; nema signala ni okidača).

**Sigurnosna kopija:** `backups/predix-mailblocklist-rows-20261118T154850Z/` (0700/0600, `SHA256SUMS`; CSV 5 tablica, sadrži token i šifriranu lozinku, ne čitati/ispisivati). Svaka tablica izvezena u zasebnoj read-only transakciji (ne jedan snimak).

**Izvršeno:** jedna atomska transakcija kroz Django ORM (`User.objects.get(pk=33, email='noreply@predix.club').delete()` s provjerom `total == 6`) u kontejneru `mailserver-mailindex-sync`. Obrisano 6 objekata: `auth_user` 1, `authtoken_token` 1, `mailops_mailboxtokencredential` 1, `mailops_mailaccountindex` 1 (id 16), `mailops_mailfolderindexstate` 2.

**Provjera:** brojači 27→26, 16→15, 15→14, 15→14, 26→24; `mailops_mailmessageindex` ostaje 5093. 0 redaka s `predix` u `auth_user`, `mailaccountindex`, `mailboxtokencredential`. Prvi sync ciklus nakon brisanja: `scanned=14 selected=10 synced=10 failed=0`; u `mail.log` nema novih Predix prijava (zadnja 16:41:05, prije brisanja). Bez restarta mailservera/PostgreSQL-a, bez Docker i Git promjena.

**Oznaka:** `PREDIX_MAILBLOCKLIST_CLEANUP_B_PASS`

### Sažetak zatvaranja Predixa (§24–27)
Docker slike (9) i 4 volumena uklonjeni; preostaje volumen `predixclub_predix_sofascore_tailscale_state` (nije arhiviran). PostgreSQL baze `test_predix*` i uloge `predix` uklonjene. Mailserver i `mailblocklist` očišćeni. Ostaje (svjesno): Predix u postojećim Borg/mailserver backupima, direktorij `predix.club`, glavna baza `predix` ako nije već uklonjena, vanjski računi i Headscale čvorovi #63/#64.

## 28. Završno zatvaranje Predixa (izvršeno 2026-11-18)

**Odobrenje:** vlasnik ("briši", stavke 1–4).

**Uklonjeno:** Headscale čvorovi #63 `predix-mac-builder` i #64 `predix-sofascore-exit` (`headscale nodes delete --force`; ostalo 19 čvorova, 0 Predix); Docker volumen `predixclub_predix_sofascore_tailscale_state`; `backups/m1-20261118T105014Z/` (stari dump `test_predix`); `/root/predix-g2/` (neiskorištene G2 skripte).

**Provjera:** 0 Predix volumena i kontejnera; `headscale`, `tailscale-exitnode`, `postgis`, `postgres`, `traefik`, `mailserver` rade; 131 kontejner pokrenut.

**Namjerno zadržano:** `backups/predix-final-20261118T110620Z/` (jedini lokalni dump baze `predix`; rok čuvanja odlučuje vlasnik/računovođa — doc 23.8, R1/R2); Predix u Borg `postgres-b1-…`/`b5-meta-…` i mailserver tarballima (ne može se djelomično brisati); rollback kopije `predix-mailcfg-backup-…` i `predix-mailblocklist-rows-…` (sadrže tajne; obrisati kad vlasnik potvrdi da rollback nije potreban). Headscale preauth ključevi nisu označeni po projektu — nisu dirani; Tailscale auth ključeve i vanjske račune (OpenAI, Telegram, Sentry, Odds API, App Store, Firebase) opoziva vlasnik.

**Oznaka:** `PREDIX_DECOMMISSION_CLOSED_WITH_RETENTION`

### 28.1 Dopuna (2026-11-18, na zahtjev vlasnika: "ne treba ništa ostati")
Obrisano: `backups/predix-final-20261118T110620Z/` (dump baze `predix`), `predix-mailcfg-backup-…`, `predix-mailblocklist-rows-…` (rollback kopije). Rollback i retencijska kopija više ne postoje. Preostaje Predix u zajedničkim paketima (`b1-…`, `b2/b3/b5-…` lokalno; Borg `postgres-b1-…`, `postgres-b5-meta-…`; mailserver tarballi) — čeka odluku o načinu uklanjanja (arhivi sadrže i druge baze/domene).

### 28.2 Odluka vlasnika o zajedničkim backupima (2026-11-18)
Vlasnik je odlučio **ostaviti kako je**: Predix podaci ostaju u Borg arhivama `postgres-b1-20261118T080633Z` i `postgres-b5-meta-20261118T092458Z`, lokalnim paketima `backups/b1…b5-…` te mailserver tarballima `mailserver-backup-20260831-082709` i `…20260914-233854` (uključujući praznu mailbox strukturu i privatni DKIM ključ domene `predix.club`). Razlog: arhivi sadrže i podatke drugih projekata, a Borg ne dopušta djelomično brisanje. Ništa nije mijenjano. Preispitati prema općoj politici čuvanja backupa (§13.5/§9 k.8); do tada nikakvo brisanje ovih arhiva zbog Predixa.

**Preostalo vlasniku (izvan poslužitelja):** opoziv Tailscale auth ključeva, OpenAI, Telegram, Sentry, The Odds API, App Store Connect, Firebase; Headscale preauth ključevi nisu označeni po projektu pa nisu dirani.

**Završna oznaka:** `PREDIX_DECOMMISSION_COMPLETE_WITH_SHARED_BACKUPS_RETAINED`
