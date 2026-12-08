#!/bin/sh
# Build the GPIO validation app with ESP-IDF (export.sh sourced): OUTDIR/flash.bin (4 MB,
# merged: flash it to a SuperMini at 0x0 as is), OUTDIR/gpio-validate.elf, OUTDIR/parts
# (bootloader, partition table, app, flash_args) and OUTDIR/SHA256SUMS
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=$(mkdir -p "$1" && cd "$1" && pwd)
B="$OUT/build"
(cd "$HERE" && idf.py -B "$B" -DSDKCONFIG="$B/sdkconfig" build)
(cd "$B" && python -m esptool --chip esp32s3 merge_bin --flash_mode dio --flash_size 4MB \
    --fill-flash-size 4MB -o "$OUT/flash.bin" @flash_args)
cp "$B/gpio_validate.elf" "$OUT/gpio-validate.elf"
# The parts too, for esptool write_flash @flash_args (from OUTDIR/parts)
mkdir -p "$OUT/parts/bootloader" "$OUT/parts/partition_table"
cp "$B/flash_args" "$B/gpio_validate.bin" "$OUT/parts/"
cp "$B/bootloader/bootloader.bin" "$OUT/parts/bootloader/"
cp "$B/partition_table/partition-table.bin" "$OUT/parts/partition_table/"
(cd "$OUT" && sha256sum flash.bin gpio-validate.elf parts/gpio_validate.bin \
    parts/bootloader/bootloader.bin parts/partition_table/partition-table.bin > SHA256SUMS)
