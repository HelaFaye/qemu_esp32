#!/bin/sh
# Build the GPIO validation app with ESP-IDF (export.sh sourced): OUTDIR/flash.bin (4 MB,
# merged: flash it to a SuperMini at 0x0 as is) and OUTDIR/gpio-validate.elf
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=$(mkdir -p "$1" && cd "$1" && pwd)
B="$OUT/build"
(cd "$HERE" && idf.py -B "$B" -DSDKCONFIG="$B/sdkconfig" build)
(cd "$B" && python -m esptool --chip esp32s3 merge_bin --flash_mode dio --flash_size 4MB \
    --fill-flash-size 4MB -o "$OUT/flash.bin" @flash_args)
cp "$B/gpio_validate.elf" "$OUT/gpio-validate.elf"
