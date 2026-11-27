# 88 — Uklanjanje emqx

Datum: 2026-11-19. Odluka vlasnika: emqx se više ne koristi; ukloniti sa servera (bez arhiviranja). Nastavak doc 87.

## Stanje prije
- Kontejner `emqx` (emqx/emqx:5.6.0), compose u `/opt/stacks/emqx` (git repo, remote `dedicated-server-emqx` na GitHubu), bind mountovi `data/` (9 MB) i `log/`, direktoriji `backup-20260211`, `backup-20260219-admin-reset`, `mqtt_logs.txt`. Mreže `backend`, `proxy` (vanjske, ne diraju se). Traefik rute samo kroz container labels (emqx.qubitmdm.online/mqtt, emqx.tailnet.qubitsecured.online).
- Broker nije odgovarao (`Node emqx@emqx not responding to pings`), healthcheck je provjeravao samo proces.
- Ovisnost: aplikacija `qubit` (/opt/stacks/qubit/user/.env) imala je MDM/CHAT MQTT i EMQX_API_* postavke.

## Izvršeno
- Backup `qubit/user/.env` u scratchpad (`qubit-user.env.bak-pre-emqx`, 0600). Iz `.env` obrisani `MDM_MQTT_*`, `CHAT_MQTT_*`, `MQTT_ADMIN_PROVIDER`, `EMQX_API_*`; dodano `MDM_MQTT_ENABLED=false`. Kontejner `qubit` NIJE restartan (učitat će nove vrijednosti pri sljedećem restartu).
- `docker compose down` za emqx; obrisan `/opt/stacks/emqx` (uklj. backupe i lokalni git); obrisan image emqx/emqx:5.6.0.

## Nije diran
- `headscale/config/config.yaml`: extra DNS zapisi `emqx.tailnet…` i `emqx-broker.tailnet…` ostaju (VPN konfiguracija; zasebna odluka).
- GitHub repo `dedicated-server-emqx` (izvan servera).
- Python paketi `paho-mqtt` u qubit `.venv`.
