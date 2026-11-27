# B5.2 — Izdvajanje Borg pristupne fraze

Datum: 2026-11-18. Status: **B5.2_BORG_SECRET_ISOLATION_PASS**

Nijedna tajna vrijednost nije ispisana ni zapisana u ovaj dokument.

## Provjera potrošača (read-only)

- `BORG_PASSPHRASE` je bio samo u `/opt/stacks/data/.env` (`0644`), jedna linija.
- Compose izvori koji učitavaju `.env`: `docker-compose.yml` (`postgis`) i `docker-compose.postgres-new.yml` (dva servisa).
- Pokrenuti kontejner `postgis` nije imao `BORG_*` varijable; nijedan proces na hostu nije imao `BORG_PASSPHRASE` u okolini.
- Nema cron zadataka, systemd jedinica ni skripti koje koriste varijablu. Jedini potrošač bio je ad hoc `BORG_PASSCOMMAND` iz B5.1 (čitao je liniju iz `.env`).
- Nepoznatih potrošača nema.

## Promjene

1. Fraza premještena u `/root/.config/borg-postgres/passphrase` (`0600`), direktorij `0700`; kopija provjerena usporedbom bez ispisa.
2. Iz `.env` uklonjena samo linija `BORG_PASSPHRASE`; skup ostalih ključeva identičan prije/poslije.
3. `.env` postavljen na `0600`. `.env.example` zadržava prazan placeholder `BORG_PASSPHRASE=` (nije tajna) — ostaje radi dokumentacije; ne upisivati vrijednost.

## Siguran način korištenja

```bash
export BORG_PASSCOMMAND="cat /root/.config/borg-postgres/passphrase"
export BORG_RSH="ssh -F /root/.ssh/config"
borg info ssh://storagebox/./backups/postgres/repository
```

Ne koristiti `BORG_PASSPHRASE` u okolini niti vraćati frazu u `.env`.

## Provjere

| Provjera | Rezultat |
|---|---|
| Prava `.env` / datoteke fraze / direktorija | 600 / 600 / 700 |
| `BORG` u `.env` | 0 |
| `docker compose config` (`docker-compose.yml`) — pojave BORG | 0 |
| `docker compose -f docker-compose.postgres-new.yml config` — pojave BORG | 0 |
| `postgis-tailscale.env` i compose datoteke | 0 |
| Borg pristup (`borg info`, `BORG_PASSCOMMAND`) | OK, repokey BLAKE2b, ID repozitorija nepromijenjen |
| `BORG_*` u kontejneru `postgis` | 0 |

Docker restart/recreate nije izvršen, baze i Borg repozitorij/arhive nisu mijenjani, Git operacije nisu izvršene.

## Preostali rizik (za odluku vlasnika)

Vrijednost fraze pronađena je (usporedbom, bez ispisa) i izvan ovog stacka: u nekoliko datoteka u drugim projektima pod `/opt/stacks` (testovi, skripte, bilješke, `admin_password.txt`), u povijesti IDE-ova/alata pod `/root` i u jednom Claude transkriptu. Moguće je da se ista zaporka koristi na više mjesta. Preporuka: rotirati Borg frazu (`borg key change-passphrase`) nakon čišćenja tih izvora, te napraviti novi sigurnosni zapis ključa. Ovdje nije mijenjano.
