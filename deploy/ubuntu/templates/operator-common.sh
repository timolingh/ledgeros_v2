# Sourced by the application/infrastructure helpers. No service changes on load.
ledgeros_require() {
    local settings
    command -v python3 >/dev/null || { echo 'Install python3 before loading LedgerOS helpers.' >&2; return 1; }
    [ -f "$LEDGEROS_OPERATOR_OPS/operator_config.py" ] || {
        echo 'Missing operator_config.py; install/adopt the complete operator helper package.' >&2; return 1;
    }
    settings=$(python3 "$LEDGEROS_OPERATOR_OPS/operator_config.py" --require "$@") || return 1
    eval "$settings"
}
ledgeros_require || return 1
