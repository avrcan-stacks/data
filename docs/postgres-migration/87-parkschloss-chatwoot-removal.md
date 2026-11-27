# 87 — Uklanjanje Das-Parkschloss + chatwoot

Datum: 2026-11-18. Odluka vlasnika: potpuno uklanjanje sa servera, **bez arhiviranja** (bez dumpa, backupa volumena i tajni).

## Status
- Faza 0 (provjera, samo čitanje): izvršeno.
- Faza 1 (dokumentacija): ovaj dokument.
- Faza 2 (gašenje): izvršeno 2026-11-19, vidi dnevnik.
- Faza 3 (DNS/Cloudflare): ODBAČENA. Domenu je preuzeo netko drugi i sam upravlja Cloudflareom; ništa se ne radi na Cloudflareu.
- Faze 4-5 (brisanje sa servera, završna provjera): izvršeno 2026-11-19.

## 1. Docker resursi
| Resurs | Detalji |
|---|---|
| Kontejneri | parkschloss, parkschloss-api, parkschloss-admin, chatwoot-rails, chatwoot-sidekiq, chatwoot-redis, chatwoot-backup |
| Volumeni | chatwoot_redis (65 MB), chatwoot_storage (0 B), das-parkschloss_gallery_data (6 MB), das-parkschloss_suites_data (3 MB), das-parkschloss_parkschloss_pg (48 MB, orphan, bez kontejnera) |
| Mreže (dedicated) | chatwoot-internal, parkschloss-internal, das-parkschloss_default |
| Image-i (dedicated) | parkschloss:local, das-parkschloss-api, das-parkschloss-admin, chatwoot/chatwoot:v4.18.0 |

## 2. PostgreSQL (kontejner postgis)
| Baza | Owner | Veličina | Napomena |
|---|---|---|---|
| parkschloss | parkschloss | 7.6 MB | jedini pisac: parkschloss-api |
| chatwoot | chatwoot | 21 MB | vector, pg_trgm, pgcrypto; posebna pg_hba pravila (doc 72 §3-4) |

Role `parkschloss` i `chatwoot` se brišu tek nakon DROP baza.

## 3. Datoteke i konfiguracija
- `/opt/stacks/Das-Parkschloss/` (uklj. `chatwoot/`, `.env`), tajne se ne ispisuju.
- `/opt/stacks/traefik/dynamic/parkschloss.yml`, `/opt/stacks/traefik/renew-parkschloss.sh`, `/opt/stacks/traefik/letsencrypt/parkschloss/` (zaseban lego cert samo za das-parkschloss.com + www; chat. i admin. nemaju zaseban cert u acme.json).
- `/opt/stacks/data/backups/chatwoot` (6.5 MB).

## 4. Cron
Root crontab: `20 4 * * 1 /opt/stacks/traefik/renew-parkschloss.sh ...` (disable komentiranjem, ne brisanjem, do Faze 4).

## 5. Domene i integracije
Domenu das-parkschloss.com je preuzeo netko drugi; DNS/Cloudflare izvan opsega. Na serveru se uklanja samo lokalni trag (Traefik, cert, `.env` s tokenom u Das-Parkschloss).

## 6. Ovisnosti drugih aplikacija
Provjera referenci u /opt/stacks (yml/sh/json/toml): izvan Das-Parkschloss samo Traefik datoteke gore i `immich-cutover/policies/f2-20261115t150714z.json` (nije bilo čitljivog pogotka u kontekstu; pregledati prije Faze 4). Aktivne konekcije u postgis samo od ovih aplikacija (5+5).

## 7. Podaci koji nestaju
Razgovori i privici chatwoota, galerija i suites slike, baze parkschloss/chatwoot. Bez arhive, odluka vlasnika.

## 8. Klasifikacija: NE brisati
- `redis:7.4-alpine`, `redis:7-alpine` (koriste drugi stackovi); `redis:7.4.7-alpine` obrisati samo ako ga nijedan kontejner ne koristi nakon uklanjanja.
- `postgres:16.13-alpine`: provjeriti druge korisnike prije brisanja.
- Mreže `proxy` i `postgis`; Traefik; ostale baze u postgis.

## 9. Plan povratka
Do Faze 4: `docker start` kontejnera i otkomentiranje crona. Nakon Faze 4: nema povratka.

## Dnevnik izvršenja
- Faza 0: PASS (read-only).
- Faza 2: izvršeno (po izričitoj potvrdi vlasnika). `docker stop -t 30` svih 7 kontejnera (exit 0, osim chatwoot-rails 1 i chatwoot-backup 137, očekivano pri gašenju). Cron `renew-parkschloss.sh` zakomentiran (`#DISABLED-2026-11-18`); originalni crontab u scratchpadu `crontab.orig`. Povratak: `docker start ...` + otkomentirati cron.
- Opservacija: u tijeku (24-48 h) prije Faze 3 i 4.
- Faza 3: odbačena po odluci vlasnika (DNS nije naš). Izvršeno je jedno read-only čitanje popisa DNS zapisa prije odluke; ništa nije mijenjano, pomoćna skripta i snimka su obrisane.
- Faza 4: izvršeno 2026-11-19 (po izričitoj potvrdi vlasnika): `docker compose down -v` (oba direktorija), orphan volumen `das-parkschloss_parkschloss_pg` i mreža `das-parkschloss_default` obrisani; u postgis `DROP DATABASE parkschloss/chatwoot WITH (FORCE)` i `DROP ROLE` oba; iz `pg_hba.conf` uklonjena 3 chatwoot retka (backup: `$PGDATA/pg_hba.conf.bak-pre-87`, 0 grešaka u `pg_hba_file_rules`, reload OK); obrisani Traefik `dynamic/parkschloss.yml`, `renew-parkschloss.sh`, `letsencrypt/parkschloss/`, log obnove, cron linija, `backups/chatwoot`, `/opt/stacks/Das-Parkschloss` (uklj. `.env`); uklonjeni image-i parkschloss:local, das-parkschloss-api, das-parkschloss-admin, chatwoot/chatwoot:v4.18.0, redis:7.4.7-alpine, postgres:16.13-alpine (nitko drugi ih nije koristio). Redis 7.4/7 image-i ostali. Nema povratka.
- Faza 5: završna provjera: nema kontejnera/volumena/mreža/image-a/baza/rola/referenci; Traefik Up bez grešaka.
- Faza 4b (SSH pristup): na hostu je postojao Linux korisnik `parkschloss` (uid/gid 1000, home `/home/parkschloss` s `.ssh/authorized_keys` i ključem `parkschloss@das-parkschloss`, ed25519 SHA256:kPl/UaRzcFlyYX3wcqm5axPmquvV5/5YFkw1HA9SFL8). Nije bio u sudoers ni sshd_config. Obrisano `userdel -r parkschloss` (korisnik, grupa, home, subuid/subgid). **Datoteke s numeričkim uid 1000 izvan homea (`/opt/stacks/emqx/data|log`, `/opt/stacks/coturn/certs`, `/tmp/f1-pts-*`) pripadaju drugim servisima i nisu diran; sada se prikazuju kao `1000`.** Docker userns-remap nije u upotrebi. root `~/.ssh` nema parkschloss ključeva.
