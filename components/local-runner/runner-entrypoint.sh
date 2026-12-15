#!/usr/bin/env bash
set -euo pipefail
umask 077

readonly EXPECTED_REPOSITORY_URL="https://github.com/okulewicz/mazowian-highschool-search-release"
readonly TOKEN_DIRECTORY="${RUNNER_SECRET_DIRECTORY:-/run/secrets}"
readonly TOKEN_FILE="${TOKEN_DIRECTORY}/runner-registration-token"
readonly WINDOWS_TOKEN_DIRECTORY="${RUNNER_WINDOWS_TOKEN_DIRECTORY:-}"
readonly WINDOWS_TOKEN_FILE="${WINDOWS_TOKEN_DIRECTORY}/runner-registration-token"
readonly RUNNER_APP_SOURCE="${RUNNER_APP_SOURCE:-/opt/actions-runner-image}"
readonly RUNNER_RUNTIME_DIR="${RUNNER_RUNTIME_DIR:-/run/actions-runner}"

fail() {
    printf 'local-runner: %s\n' "$1" >&2
    exit 1
}

remove_token_copy() {
    if [[ -e "$TOKEN_FILE" || -L "$TOKEN_FILE" ]]; then
        rm -f -- "$TOKEN_FILE"
    fi
    if [[ -n "$WINDOWS_TOKEN_DIRECTORY" && ( -e "$WINDOWS_TOKEN_FILE" || -L "$WINDOWS_TOKEN_FILE" ) ]]; then
        rm -f -- "$WINDOWS_TOKEN_FILE"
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

if [[ -z "$token" || "$token" == *$'\n'* ]]; then
    fail "registration token file must contain one non-empty line"
fi

mkdir -p "$HOME" "$RUNNER_RUNTIME_DIR"
cp -R "$RUNNER_APP_SOURCE"/. "$RUNNER_RUNTIME_DIR"/
cd "$RUNNER_RUNTIME_DIR"

./config.sh \
    --url "$EXPECTED_REPOSITORY_URL" \
    --token "$token" \
    --name "$RUNNER_NAME" \
    --work "$RUNNER_WORK_DIR/_work" \
    --labels mazowian-release \
    --ephemeral \
    --disableupdate \
    --unattended

unset token
exec ./run.sh
