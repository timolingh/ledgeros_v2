#!/usr/bin/env python3
"""Read non-executable operator settings; emit only safely quoted known exports."""
import argparse
import ipaddress
from pathlib import Path
import re
import shlex
import stat
import sys

from deployment_config import read_env, read_hostname

KEYS = {'SERVER_IP', 'PARENT_DOMAIN', 'DNS_ZONE', 'ACME_DNS_TARGET', 'ACME_EMAIL',
        'GCP_PROJECT', 'ASSIGNED_NS', 'CADDY_CANDIDATE_DIR', 'CADDY_LIVE_DIR',
        'CADDY_ENV_FILE', 'CADDY_BINARY', 'CADDY_USER'}


def read_site(ops):
    path = ops / 'operator-site.env'
    if path.is_symlink() or not path.is_file() or path.stat().st_uid or stat.S_IMODE(path.stat().st_mode) != 0o600:
        raise ValueError(f'Require root-owned mode 600 {path}; install/adopt operator helpers first.')
    values = read_env(path)
    if values.keys() != KEYS:
        raise ValueError(f'Review keys in {path}; use the packaged template (no hostname or secrets).')
    for key, value in values.items():
        if key.endswith('_DIR') or key in ('CADDY_ENV_FILE', 'CADDY_BINARY'):
            if not re.fullmatch(r'/[A-Za-z0-9/_.-]+', value) or '..' in Path(value).parts:
                raise ValueError(f'{key} must be an absolute path without shell metacharacters.')
    if Path(values['CADDY_CANDIDATE_DIR']).resolve() == Path(values['CADDY_LIVE_DIR']).resolve():
        raise ValueError('Candidate and live Caddy directories must differ.')
    host = read_hostname(ops)
    return {**values, 'APP_HOST': host, 'CHALLENGE_NAME': '_acme-challenge.' + host}


def require(values, keys):
    for key in keys:
        if key not in values:
            raise ValueError(f'Unknown operator setting: {key}')
        value = values[key]
        if value == 'PENDING' or value.startswith('REPLACE_'):
            raise ValueError(f'Set {key} in ops/operator-site.env before this step, then reload the helper.')
        if key == 'SERVER_IP':
            try:
                ipaddress.IPv4Address(value)
            except ValueError:
                raise ValueError('SERVER_IP must be the approved private IPv4 address.') from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require', nargs='*', default=[])
    args = parser.parse_args()
    try:
        values = read_site(Path(__file__).resolve().parent)
        require(values, args.require)
        for key, value in values.items():
            print(f'export {key}={shlex.quote(value)}')
    except (OSError, ValueError) as exc:
        parser.exit(1, f'Operator configuration: {exc}\n')


if __name__ == '__main__':
    main()
