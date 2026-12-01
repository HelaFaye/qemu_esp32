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
# For every SoC integration patch, compare the resulting source blob with the
# new blob recorded in its diff header. This catches context-offset applications.
for PATCH in "$HERE"/*.patch; do
    PATCH_NAME=${PATCH##*/}
    if ! git -C "$DIR" -c user.name=build -c user.email=build@localhost am -q "$PATCH"; then
        echo "error: failed applying $PATCH_NAME" >&2
        echo "SoC source blob at failure:" >&2
        if [ -f "$DIR/hw/xtensa/esp32s3.c" ]; then
            git -C "$DIR" hash-object hw/xtensa/esp32s3.c >&2
            sed -n '635,705p' "$DIR/hw/xtensa/esp32s3.c" >&2
        fi
        echo "Staged SoC index entry:" >&2
        git -C "$DIR" ls-files -s -- hw/xtensa/esp32s3.c >&2
        echo "Worktree SoC blob:" >&2
        git -C "$DIR" hash-object hw/xtensa/esp32s3.c >&2
        echo "Index SoC blob:" >&2
        git -C "$DIR" show :hw/xtensa/esp32s3.c | git -C "$DIR" hash-object --stdin >&2
        echo "Cached/worktree diff:" >&2
        git -C "$DIR" diff --cached -- hw/xtensa/esp32s3.c >&2
        git -C "$DIR" diff -- hw/xtensa/esp32s3.c >&2
        echo "Index-only patch check:" >&2
        git -C "$DIR" apply --cached --verbose --check "$PATCH" || true
        # Compare each old-side hunk to the exact preimage before asking Git
        # to apply it. This distinguishes bad hunk context from apply machinery.
        python3 - "$PATCH" "$DIR/hw/xtensa/esp32s3.c" <<'PY'
import pathlib
import sys

# Preserve line terminators so CRLF/LF differences remain visible.
patch_lines = pathlib.Path(sys.argv[1]).read_bytes().decode("utf-8").splitlines(keepends=True)
source_lines = pathlib.Path(sys.argv[2]).read_bytes().decode("utf-8").splitlines(keepends=True)
in_soc = False
i = 0
while i < len(patch_lines):
    line = patch_lines[i]
    if line.startswith("diff --git "):
        in_soc = line.rstrip(chr(13) + chr(10)) == "diff --git a/hw/xtensa/esp32s3.c b/hw/xtensa/esp32s3.c"
        i += 1
        continue
    if not in_soc or not line.startswith("@@"):
        i += 1
        continue
    header = line
    old = []
    i += 1
    while i < len(patch_lines) and not patch_lines[i].startswith("@@") and not patch_lines[i].startswith("diff --git "):
        item = patch_lines[i]
        if item.startswith(" ") or item.startswith("-"):
            old.append(item[1:])
        i += 1
    matches = [n for n in range(len(source_lines) - len(old) + 1)
               if source_lines[n:n + len(old)] == old]
    print(f"preimage {header}: " +
          (f"exact context at source line(s) {[n + 1 for n in matches]}" if matches
           else "NO exact old-side context match"))
    if not matches:
        print("Expected old-side context:", [repr(x) for x in old])
        pos = int(header.split()[1].split(",")[0][1:]) - 1
        print("Source at declared line:", [repr(x) for x in source_lines[pos:pos + len(old)]])
PY
        git -C "$DIR" apply --verbose --check "$PATCH" || true
        echo "SoC source around the failed integration:" >&2
        nl -ba "$DIR/hw/xtensa/esp32s3.c" | sed -n '635,705p;1040,1075p' >&2
        git -C "$DIR" status --short >&2

        exit 1
    fi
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
        printf 'SoC patch %s: expected blob prefix %s, actual %s\n' "$PATCH_NAME" "$EXPECTED" "$ACTUAL"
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
