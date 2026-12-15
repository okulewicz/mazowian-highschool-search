#!/usr/bin/env bash
set -euo pipefail
umask 077

readonly EXPECTED_REPOSITORY_URL="https://github.com/okulewicz/mazowian-highschool-search-release"
readonly TOKEN_DIRECTORY="${RUNNER_SECRET_DIRECTORY:-/run/secrets}"
readonly TOKEN_FILE="${TOKEN_DIRECTORY}/runner-registration-token"
readonly WINDOWS_TOKEN_DIRECTORY="${RUNNER_WINDOWS_TOKEN_DIRECTORY:-}"
readonly WINDOWS_TOKEN_FILE="${WINDOWS_TOKEN_DIRECTORY}/runner-registration-token"
readonly RUNNER_APP_SOURCE="${RUNNER_APP_SOURCE:-/opt/actions-runner-image}"
readonly RUNNER_MODE="${RUNNER_MODE:-ephemeral}"
readonly RUNNER_RUNTIME_DIR_CONFIG="${RUNNER_RUNTIME_DIR:-}"
readonly RUNNER_RUNTIME_DIR="${RUNNER_RUNTIME_DIR:-/run/actions-runner}"

fail() {
    printf 'local-runner: %s\n' "$1" >&2
    exit 1
}

if [[ "$RUNNER_MODE" != "ephemeral" && "$RUNNER_MODE" != "persistent" ]]; then
    fail "RUNNER_MODE must be ephemeral or persistent"
fi

if [[ "$RUNNER_MODE" == "persistent" ]]; then
    if [[ -z "$RUNNER_RUNTIME_DIR_CONFIG" || "$RUNNER_RUNTIME_DIR" != /* ||
        "$RUNNER_RUNTIME_DIR" == "/run" || "$RUNNER_RUNTIME_DIR" == "/run/"* ||
        "$RUNNER_RUNTIME_DIR" == "/tmp" || "$RUNNER_RUNTIME_DIR" == "/tmp/"* ]]; then
        fail "persistent mode requires RUNNER_RUNTIME_DIR on a persistent mount outside /run and /tmp"
    fi
fi

remove_token_copy() {
    if [[ -e "$TOKEN_FILE" || -L "$TOKEN_FILE" ]]; then
        rm -f -- "$TOKEN_FILE" || return 1
    fi
    if [[ -n "$WINDOWS_TOKEN_DIRECTORY" && ( -e "$WINDOWS_TOKEN_FILE" || -L "$WINDOWS_TOKEN_FILE" ) ]]; then
        rm -f -- "$WINDOWS_TOKEN_FILE" || return 1
    fi
}

consume_registration_token() {
    if [[ -n "$WINDOWS_TOKEN_DIRECTORY" ]]; then
        if [[ -L "$WINDOWS_TOKEN_FILE" || ! -f "$WINDOWS_TOKEN_FILE" || ! -r "$WINDOWS_TOKEN_FILE" ]]; then
            fail "Windows registration token copy is missing or unreadable"
        fi
        mkdir -m 700 -- "$TOKEN_DIRECTORY"
        cat -- "$WINDOWS_TOKEN_FILE" > "$TOKEN_FILE"
        rm -f -- "$WINDOWS_TOKEN_FILE"
        if [[ -e "$WINDOWS_TOKEN_FILE" || -L "$WINDOWS_TOKEN_FILE" ]]; then
            fail "Windows registration token copy is still present"
        fi
    fi

    if [[ -L "$TOKEN_FILE" || ! -f "$TOKEN_FILE" || ! -r "$TOKEN_FILE" ]]; then
        fail "registration token file is missing or unreadable"
    fi

    token_mode="$(stat -c '%a' "$TOKEN_FILE")"
    if (( (8#$token_mode & 077) != 0 )); then
        fail "registration token file must not grant group or other access"
    fi

    token="$(cat "$TOKEN_FILE")"
    if ! remove_token_copy; then
        fail "could not remove runtime registration token copy"
    fi
    if [[ -e "$TOKEN_FILE" || -L "$TOKEN_FILE" ]]; then
        fail "runtime registration token copy is still present"
    fi

    if [[ -z "$token" || "$token" == *$'\n'* || "$token" == *$'\r'* ]]; then
        fail "registration token file must contain one non-empty line"
    fi
}

trap remove_token_copy EXIT

if [[ "${RUNNER_REPOSITORY_URL:-}" != "$EXPECTED_REPOSITORY_URL" ]]; then
    fail "target must be the private release repository"
fi

if [[ ! "${RUNNER_NAME:-}" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$ ]]; then
    fail "RUNNER_NAME is missing or invalid"
fi

if [[ -z "${RUNNER_WORK_DIR:-}" || "$RUNNER_WORK_DIR" != /* ]]; then
    fail "RUNNER_WORK_DIR must be an existing writable absolute path"
fi

if [[ ! -d "$RUNNER_WORK_DIR" || ! -w "$RUNNER_WORK_DIR" ]]; then
    fail "RUNNER_WORK_DIR must be an existing writable absolute path"
fi

if [[ "$(id -u)" -eq 0 ]]; then
    fail "runner must not run as root"
fi

mkdir -p "$HOME" "$RUNNER_RUNTIME_DIR"
if [[ -L "$RUNNER_RUNTIME_DIR" || ! -d "$RUNNER_RUNTIME_DIR" || ! -w "$RUNNER_RUNTIME_DIR" ]]; then
    fail "runner runtime directory must be a writable, non-symlink directory"
fi
if [[ "$RUNNER_MODE" == "persistent" ]]; then
    if [[ "$(stat -c '%u' "$RUNNER_RUNTIME_DIR")" != "$(id -u)" ]]; then
        fail "persistent runner state directory must be owned by the runner user"
    fi
    chmod 700 "$RUNNER_RUNTIME_DIR"
fi

configured=false
if [[ "$RUNNER_MODE" == "persistent" ]]; then
    if [[ -e "$RUNNER_RUNTIME_DIR/.runner" || -L "$RUNNER_RUNTIME_DIR/.runner" ||
        -e "$RUNNER_RUNTIME_DIR/.credentials" || -L "$RUNNER_RUNTIME_DIR/.credentials" ||
        -e "$RUNNER_RUNTIME_DIR/.credentials_rsaparams" ||
        -L "$RUNNER_RUNTIME_DIR/.credentials_rsaparams" ]]; then
        if [[ ! -f "$RUNNER_RUNTIME_DIR/.runner" || -L "$RUNNER_RUNTIME_DIR/.runner" ||
            ! -s "$RUNNER_RUNTIME_DIR/.runner" || ! -f "$RUNNER_RUNTIME_DIR/.credentials" ||
            -L "$RUNNER_RUNTIME_DIR/.credentials" || ! -s "$RUNNER_RUNTIME_DIR/.credentials" ||
            ! -f "$RUNNER_RUNTIME_DIR/.credentials_rsaparams" ||
            -L "$RUNNER_RUNTIME_DIR/.credentials_rsaparams" ||
            ! -s "$RUNNER_RUNTIME_DIR/.credentials_rsaparams" ]]; then
            fail "persistent runner state is incomplete or invalid"
        fi
        configured=true
    elif find "$RUNNER_RUNTIME_DIR" -mindepth 1 -maxdepth 1 -print -quit | grep -q .; then
        fail "persistent runner state directory must be empty before first configuration"
    fi
fi

if [[ "$configured" == "true" ]]; then
    if ! remove_token_copy; then
        fail "could not remove unused registration token copy"
    fi
    if [[ -e "$TOKEN_FILE" || -L "$TOKEN_FILE" ||
        ( -n "$WINDOWS_TOKEN_DIRECTORY" && ( -e "$WINDOWS_TOKEN_FILE" || -L "$WINDOWS_TOKEN_FILE" ) ) ]]; then
        fail "unused registration token copy is still present"
    fi
    for state_file in .runner .credentials .credentials_rsaparams; do
        if [[ -e "$RUNNER_APP_SOURCE/$state_file" || -L "$RUNNER_APP_SOURCE/$state_file" ]]; then
            fail "runner image source must not contain registered runner state"
        fi
    done
    cp -R "$RUNNER_APP_SOURCE"/. "$RUNNER_RUNTIME_DIR"/
else
    consume_registration_token
    cp -R "$RUNNER_APP_SOURCE"/. "$RUNNER_RUNTIME_DIR"/
fi

cd "$RUNNER_RUNTIME_DIR"

if [[ "$configured" != "true" ]]; then
    config_args=(
        --url "$EXPECTED_REPOSITORY_URL"
        --token "$token"
        --name "$RUNNER_NAME"
        --work "$RUNNER_WORK_DIR/_work"
        --labels mazowian-release
        --disableupdate
        --unattended
    )
    if [[ "$RUNNER_MODE" == "ephemeral" ]]; then
        config_args+=(--ephemeral)
    fi
    ./config.sh "${config_args[@]}"
    unset token
fi

if [[ "$RUNNER_MODE" == "persistent" ]]; then
    for state_file in .runner .credentials .credentials_rsaparams; do
        if [[ -L "$state_file" ]]; then
            fail "persistent runner state files must not be symlinks"
        fi
        if [[ -e "$state_file" ]]; then
            chmod 600 "$state_file"
        fi
    done
fi

exec ./run.sh
