#!/bin/sh
# Espressif's QEMU at the pinned commit (BASE), with this patch series, built for Xtensa
# (machines esp32 and esp32s3) in $1 (default: ./esp-qemu). Then:
#   $1/build/qemu-system-xtensa -machine esp32s3 ...
#   cd $1/build && QTEST_QEMU_BINARY=./qemu-system-xtensa ./tests/qtest/esp32s3-gpspi-test
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
DIR=${1:-esp-qemu}
read -r URL COMMIT < "$HERE/BASE"

normalize_url() {
    case "$1" in
        git@github.com:*) URL_VALUE="https://github.com/${1#git@github.com:}" ;;
        ssh://git@github.com/*) URL_VALUE="https://github.com/${1#ssh://git@github.com/}" ;;
        *) URL_VALUE=$1 ;;
    esac
    printf '%s\n' "$URL_VALUE" | sed 's/\.git$//'
}

# This directory is a disposable QEMU source/build workspace, not an arbitrary
# Git checkout. Refuse a different remote or local changes rather than resetting
# a caller's branch or overwriting files.
if git -C "$DIR" rev-parse --git-dir >/dev/null 2>&1; then
    ACTUAL_URL=$(git -C "$DIR" remote get-url origin 2>/dev/null || true)
    if [ -z "$ACTUAL_URL" ] || [ "$(normalize_url "$ACTUAL_URL")" != "$(normalize_url "$URL")" ]; then
        echo "error: $DIR is a Git repository, but origin is '$ACTUAL_URL' (expected '$URL')" >&2
        exit 1
    fi
else
    if [ -e "$DIR" ]; then
        if [ ! -d "$DIR" ] || [ -n "$(find "$DIR" -mindepth 1 -maxdepth 1 -print -quit)" ]; then
            echo "error: $DIR exists and is not an empty Git workspace; refusing to initialize it" >&2
            exit 1
        fi
    else
        mkdir -p "$DIR"
    fi
    git init -q "$DIR"
    git -C "$DIR" remote add origin "$URL"
fi

WORKSPACE=$(cd "$DIR" && pwd -P)
GIT_ROOT=$(git -C "$DIR" rev-parse --show-toplevel)
if [ "$GIT_ROOT" != "$WORKSPACE" ]; then
    echo "error: $DIR resolves inside another Git work tree ($GIT_ROOT); refusing to use it" >&2
    exit 1
fi

if [ -n "$(git -C "$DIR" status --porcelain --untracked-files=all)" ]; then
    echo "error: $DIR has local changes or untracked files; refusing to reset it" >&2
    exit 1
fi

git -C "$DIR" fetch -q --depth 1 origin "$COMMIT"
# Work detached at the pinned base. Do not use checkout -B: that can move an
# existing caller-owned branch named "patched" on every build.
git -C "$DIR" checkout -q --detach "$COMMIT"

# Apply the series one commit at a time so CI identifies the exact failing patch.
# The LEDC patch's esp32s3.c section is applied with exact byte-context matching:
# git apply rejects that section despite identical indexed/worktree preimages.
for PATCH in "$HERE"/*.patch; do
    PATCH_NAME=${PATCH##*/}
    case "$PATCH_NAME" in
        0031-esp32s3-LEDC-low-speed-timers-and-PWM-waveforms.patch)
            TMP_PATCH_DIR=$(mktemp -d)
            trap 'rm -rf "$TMP_PATCH_DIR"' EXIT
            python3 "$HERE/apply_exact_file_hunks.py" extract \
                "$PATCH" hw/xtensa/esp32s3.c \
                "$TMP_PATCH_DIR/other-files.patch" "$TMP_PATCH_DIR/esp32s3.c.diff"
            git -C "$DIR" -c user.name=build -c user.email=build@localhost \
                am -q "$TMP_PATCH_DIR/other-files.patch"
            INDEX_LINE=$(grep '^index ' "$TMP_PATCH_DIR/esp32s3.c.diff")
            OLD_EXPECTED=$(printf '%s\\n' "$INDEX_LINE" | cut -d ' ' -f 2 | cut -d '.' -f 1)
            OLD_ACTUAL=$(git -C "$DIR" hash-object hw/xtensa/esp32s3.c)
            case "$OLD_ACTUAL" in
                "$OLD_EXPECTED"*) ;;
                *)
                    echo "error: LEDC SoC preimage mismatch: expected $OLD_EXPECTED, got $OLD_ACTUAL" >&2
                    exit 1
                    ;;
            esac
            git -C "$DIR" apply --recount --check "$TMP_PATCH_DIR/esp32s3.c.diff"
            git -C "$DIR" apply --recount "$TMP_PATCH_DIR/esp32s3.c.diff"
            git -C "$DIR" add -- hw/xtensa/esp32s3.c
            git -C "$DIR" -c user.name=build -c user.email=build@localhost \
                commit -q -m "esp32s3: integrate LEDC peripheral"
            rm -rf "$TMP_PATCH_DIR"
            trap - EXIT
            ;;
        *)
            if ! git -C "$DIR" -c user.name=build -c user.email=build@localhost am -q "$PATCH"; then
                echo "error: failed applying $PATCH_NAME" >&2
                git -C "$DIR" status --short >&2
                exit 1
            fi
            ;;
    esac

    if grep -q '^diff --git a/hw/xtensa/esp32s3.c ' "$PATCH"; then
        EXPECTED=$(awk '
            /^diff --git a\/hw\/xtensa\/esp32s3.c / { in_file=1; next }
            in_file && /^diff --git / { exit }
            in_file && /^index / {
                sub(/^index /, "")
                split($0, fields, " ")
                split(fields[1], hashes, "\\.\\.")
                print hashes[2]
                exit
            }
        ' "$PATCH")
        ACTUAL=$(git -C "$DIR" hash-object hw/xtensa/esp32s3.c)
        printf 'SoC patch %s: expected blob prefix %s, actual %s\\n' "$PATCH_NAME" "$EXPECTED" "$ACTUAL"
        case "$ACTUAL" in
            "$EXPECTED"*) ;;
            *)
                echo "error: SoC source differs from patch $PATCH_NAME output blob" >&2
                exit 1
                ;;
        esac
    fi
done

OPTS="--target-list=xtensa-softmmu --disable-werror --without-default-features --disable-docs"
OPTS="$OPTS --enable-gcrypt --enable-slirp --enable-pixman"
# Configure once, and again whenever OPTS change: a build directory from an
# earlier version of this script keeps its options otherwise, and loses what
# they add (screendump needs --enable-pixman).
if [ ! -f "$DIR/build/build.ninja" ] || [ "$(cat "$DIR/build/.configure-opts" 2>/dev/null)" != "$OPTS" ]; then
    rm -rf "$DIR/build"
    mkdir -p "$DIR/build"
    (cd "$DIR/build" && ../configure $OPTS && echo "$OPTS" > .configure-opts)
fi
cd "$DIR/build"
ninja qemu-system-xtensa
