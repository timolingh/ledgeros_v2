#!/bin/bash
set -euo pipefail
ops="$(cd "$(dirname "$0")" && pwd)"
# Parse configuration as data. Never source runtime.env or print its secrets.
mapfile -t site < <(python3 - "$ops" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from deployment_config import read_env, validate
from pathlib import Path
values = read_env(Path(sys.argv[1]) / 'runtime.env')
validate(values)
print(values['LEDGEROS_LAN_IP'])
print(values['LEDGEROS_CLIENT_CIDR'])
PY
)
test "${#site[@]}" -eq 2
/usr/sbin/iptables -w -nL DOCKER-USER > /dev/null
rule=(-p tcp -m conntrack --ctdir ORIGINAL --ctorigdst "${site[0]}" --ctorigdstport 443 ! -s "${site[1]}" -j DROP)
if ! /usr/sbin/iptables -w -C DOCKER-USER "${rule[@]}" 2>/dev/null; then
  /usr/sbin/iptables -w -I DOCKER-USER 1 "${rule[@]}"
fi
