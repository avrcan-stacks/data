#!/usr/bin/env bash
# Run only on a fresh GitHub-hosted CI VM. Generated units call synthetic commands.
set -euo pipefail

[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]]
[[ "$(cat /proc/1/comm)" == systemd ]]
systemd-analyze verify data-backup/systemd/*.service data-backup/systemd/*.timer
for timer in data-backup/systemd/*.timer; do
    systemd-analyze calendar "$(sed -n 's/^OnCalendar=//p' "$timer")"
done

fixture=$(mktemp -d)
unit="data-backup-ci-$(basename "$fixture" | tr -cd '[:alnum:]')"
service="/run/systemd/system/$unit.service"
timer="/run/systemd/system/$unit.timer"
stamp="/var/lib/systemd/timers/stamp-$unit.timer"
cleanup() {
    sudo systemctl stop "$unit.timer" "$unit.service" || true
    sudo systemctl reset-failed "$unit.service" || true
    sudo rm -f "$service" "$timer" "$stamp"
    sudo systemctl daemon-reload
    sudo rm -rf "$fixture"
}
trap cleanup EXIT

cat > "$fixture/runner.py" <<'PY'
import os
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
import backup

root = Path(__file__).parent
def run():
    if (root / 'fail').exists():
        raise RuntimeError('synthetic ordinary failure')
    return {'event': 'fixture_verification'}
os.environ.pop('DATA_BACKUP_EMAIL', None)
raise SystemExit(backup.run_job('restore', root / 'lock', root / 'state', run))
PY

sed -e '/^After=/d' -e '/^Wants=/d' -e '/^EnvironmentFile=/d' \
    -e 's/^RestartSec=.*/RestartSec=2s/' \
    -e "s|^ExecStart=.*|ExecStart=/usr/bin/python3 $fixture/runner.py $PWD/data-backup|" \
    data-backup/systemd/data-backup-restore.service | sudo tee "$service" >/dev/null
sed -e "s/^Unit=.*/Unit=$unit.service/" -e 's/^OnCalendar=.*/OnCalendar=*-*-* *:*:00 UTC/' \
    data-backup/systemd/data-backup-restore.timer | sudo tee "$timer" >/dev/null
sudo mkdir -p /var/lib/systemd/timers
sudo touch -d '5 minutes ago' "$stamp"
sudo systemctl daemon-reload

# Hold the common lock across the missed activation. systemd must record exit 75,
# then retry and succeed after release.
sudo flock "$fixture/lock" sleep 5 &
holder=$!
for _ in {1..20}; do
    [[ -e "$fixture/lock" ]] && break
    sleep 0.1
done
sudo systemctl start "$unit.timer"
for _ in {1..16}; do
    sudo test -f "$fixture/state/last-restore-failure.json" && break
    sleep 0.25
done
sudo grep -q '"retryable_lock_contention": true' "$fixture/state/last-restore-failure.json"
wait "$holder"
for _ in {1..16}; do
    sudo test -f "$fixture/state/last-restore-success.json" && break
    sleep 0.25
done
sudo test -f "$fixture/state/last-restore-success.json"
sudo systemctl stop "$unit.timer"
sudo systemctl reset-failed "$unit.service"
sudo touch "$fixture/fail"
if sudo systemctl start "$unit.service"; then
    echo 'ordinary failure unexpectedly succeeded' >&2
    exit 1
fi
[[ "$(sudo systemctl show "$unit.service" --property=ExecMainStatus --value)" == 1 ]]
[[ "$(sudo systemctl show "$unit.service" --property=ActiveState --value)" == failed ]]
