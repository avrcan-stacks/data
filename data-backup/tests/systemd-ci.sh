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
ordinary="/run/systemd/system/$unit-ordinary.service"
timer="/run/systemd/system/$unit.timer"
stamp="/var/lib/systemd/timers/stamp-$unit.timer"

cleanup() {
    local rc=$? failed=0 loaded
    trap - EXIT
    touch "$fixture/release"
    if [[ -v holder ]]; then
        wait "$holder" || failed=1
    fi
    if [[ -e "$timer" ]]; then
        sudo systemctl stop "$unit.timer" || failed=1
    fi
    for name in "$unit.service" "$unit-ordinary.service"; do
        loaded=$(sudo systemctl list-units --all --no-legend --plain --state=loaded "$name") || failed=1
        if [[ -n "$loaded" ]]; then
            sudo systemctl stop "$name" || failed=1
            if sudo systemctl is-failed --quiet "$name"; then
                sudo systemctl reset-failed "$name" || failed=1
            fi
        fi
    done
    sudo rm -f "$service" "$ordinary" "$timer" "$stamp" || failed=1
    sudo systemctl daemon-reload || failed=1
    sudo rm -rf "$fixture" || failed=1
    if (( rc != 0 )); then
        exit "$rc"
    fi
    exit "$failed"
}
trap cleanup EXIT

cat > "$fixture/runner.py" <<'PY'
import os
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
import backup

root = Path(__file__).parent
kind = sys.argv[2]
os.environ['DATA_BACKUP_SENDMAIL'] = str(root / 'sendmail')
os.environ['FIXTURE_MAIL'] = str(root / (kind + '.mail'))

def run():
    if kind == 'ordinary':
        raise RuntimeError('synthetic ordinary failure')
    return {'event': 'fixture_verification'}

raise SystemExit(backup.run_job('restore', root / 'lock', root / kind / 'state', run,
                                'recovery@example.test'))
PY
cat > "$fixture/sendmail" <<'SHMAIL'
#!/bin/sh
[ "$#" = 1 ] && [ "$1" = -t ] || exit 1
cat >> "$FIXTURE_MAIL"
SHMAIL
chmod 700 "$fixture/sendmail"

for mode in timer ordinary; do
    destination=$service
    [[ "$mode" != ordinary ]] || destination=$ordinary
    sed -e '/^After=/d' -e '/^Wants=/d' -e '/^EnvironmentFile=/d' \
        -e 's/^RestartSec=.*/RestartSec=2s/' \
        -e "s|^ExecStart=.*|ExecStart=/usr/bin/python3 $fixture/runner.py $PWD/data-backup $mode|" \
        data-backup/systemd/data-backup-restore.service | sudo tee "$destination" >/dev/null
done
# Choose an event definitely behind activation time. There is no future event
# that could accidentally satisfy the persistent catch-up assertion.
missed=$(date -u -d '2 minutes ago' '+%Y-%m-%d %H:%M:%S UTC')
sed -e "s/^Unit=.*/Unit=$unit.service/" -e "s/^OnCalendar=.*/OnCalendar=$missed/" \
    -e '/^Persistent=/a AccuracySec=1s' \
    data-backup/systemd/data-backup-restore.timer | sudo tee "$timer" >/dev/null
sudo mkdir -p /var/lib/systemd/timers
sudo touch -d '5 minutes ago' "$stamp"
sudo systemctl daemon-reload

sudo flock "$fixture/lock" bash -c '
    touch "$1/locked"
    for _ in {1..300}; do
        [[ ! -e "$1/release" ]] || exit 0
        sleep 0.1
    done
    exit 1
' _ "$fixture" &
holder=$!
for _ in {1..30}; do
    [[ -e "$fixture/locked" ]] && break
    sleep 0.1
done
[[ -e "$fixture/locked" ]]
sudo systemctl start "$unit.timer"
for _ in {1..100}; do
    sudo test -f "$fixture/timer/state/last-restore-failure.json" && break
    sleep 0.1
done
sudo grep -q '"retryable_lock_contention": true' "$fixture/timer/state/last-restore-failure.json"
sudo grep -q 'To: recovery@example.test' "$fixture/timer.mail"
for _ in {1..25}; do
    status=$(sudo systemctl show "$unit.service" --property=ExecMainStatus --value)
    [[ "$status" == 75 ]] && break
    sleep 0.1
done
[[ "$status" == 75 ]]
echo 'Verified persistent catch-up, lock contention and notification'
touch "$fixture/release"
wait "$holder"
unset holder
for _ in {1..100}; do
    sudo test -f "$fixture/timer/state/last-restore-success.json" && break
    sleep 0.1
done
sudo test -f "$fixture/timer/state/last-restore-success.json"
echo 'Verified successful retry'
sudo systemctl stop "$unit.timer"
sudo rm "$service"
sudo systemctl daemon-reload
loaded=$(sudo systemctl list-units --all --no-legend --plain --state=loaded "$unit.service")
[[ -z "$loaded" ]]
echo 'Verified the timer unit is unloaded before testing ordinary failure'

# A one-shot timer service can be unloaded here. Use an independent unit for
# the ordinary failure test so its result is independent of garbage collection.
if sudo systemctl start "$unit-ordinary.service"; then
    echo 'ordinary failure unexpectedly succeeded' >&2
    exit 1
fi
[[ "$(sudo systemctl show "$unit-ordinary.service" --property=ExecMainStatus --value)" == 1 ]]
[[ "$(sudo systemctl show "$unit-ordinary.service" --property=ActiveState --value)" == failed ]]
[[ "$(sudo systemctl show "$unit-ordinary.service" --property=NRestarts --value)" == 0 ]]
sudo grep -q '"notification_sent": true' "$fixture/ordinary/state/last-restore-failure.json"
[[ "$(sudo grep -c 'synthetic ordinary failure' "$fixture/ordinary.mail")" == 1 ]]
echo 'Verified ordinary failure, exit status, no retry and notification'
