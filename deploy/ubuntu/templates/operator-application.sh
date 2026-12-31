# Source this installed file after entering the root shell.
LEDGEROS_OPERATOR_OPS=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || return 1
. "$LEDGEROS_OPERATOR_OPS/operator-common.sh" || return 1
dc() {
    [ -x "$LEDGEROS_OPERATOR_OPS/compose.sh" ] || {
        echo 'Missing compose.sh; install/adopt the complete deployment package.' >&2; return 1;
    }
    "$LEDGEROS_OPERATOR_OPS/compose.sh" "$@"
}
