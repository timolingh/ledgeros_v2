# Source separately from operator-application.sh. Validation never activates Caddy.
LEDGEROS_OPERATOR_OPS=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || return 1
. "$LEDGEROS_OPERATOR_OPS/operator-common.sh" || return 1
check_ledgeros_site() {
    (
        set -o pipefail
        ledgeros_require SERVER_IP ACME_DNS_TARGET ACME_EMAIL GCP_PROJECT || exit 1
        case "${1:-}" in
            candidate) config_dir=$CADDY_CANDIDATE_DIR ;;
            live) config_dir=$CADDY_LIVE_DIR ;;
            *) echo 'Use check_ledgeros_site candidate or check_ledgeros_site live' >&2; exit 2 ;;
        esac
        [ "$#" -eq 1 ] || { echo 'Specify exactly one configuration tree.' >&2; exit 2; }
        for dependency in systemd-run python3; do
            command -v "$dependency" >/dev/null || { echo "Install $dependency before Caddy validation." >&2; exit 1; }
        done
        for file in "$config_dir/Caddyfile" "$config_dir/sites/ledgeros.caddy" "$CADDY_ENV_FILE" "$LEDGEROS_OPERATOR_OPS/preflight.py"; do
            [ -f "$file" ] || { echo "Missing $file; prepare the selected Caddy tree and environment before validation." >&2; exit 1; }
        done
        [ -x "$CADDY_BINARY" ] || { echo "Install the approved Caddy binary at $CADDY_BINARY." >&2; exit 1; }
        systemd-run --quiet --wait --pipe --collect --property="User=$CADDY_USER" \
            --property="EnvironmentFile=$CADDY_ENV_FILE" \
            "$CADDY_BINARY" adapt --validate --config "$config_dir/Caddyfile" --adapter caddyfile |
            python3 "$LEDGEROS_OPERATOR_OPS/preflight.py" --config-only --caddy-json \
                --imported-site "$config_dir/sites/ledgeros.caddy"
    )
}
