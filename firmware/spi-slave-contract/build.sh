#!/bin/sh
# Build the SPI-slave contract test app with ESP-IDF (export.sh sourced): OUTDIR/flash.bin (4 MB,
# merged: flash it to a SuperMini at 0x0 as is), OUTDIR/spi-slave-contract.elf, OUTDIR/parts
# (bootloader, partition table, app, flash_args) and OUTDIR/SHA256SUMS
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=$(mkdir -p "$1" && cd "$1" && pwd)
B="$OUT/build"
(cd "$HERE" && idf.py -B "$B" -DIDF_TARGET=esp32s3 -DSDKCONFIG="$B/sdkconfig" build)
# The image is for an ESP32-S3 with 4 MB of flash and its console on UART0: refuse anything
# else (a build without sdkconfig.defaults gave an ESP32 image with 2 MB)
for want in 'CONFIG_IDF_TARGET="esp32s3"' CONFIG_ESPTOOLPY_FLASHSIZE_4MB=y \
            CONFIG_ESP_CONSOLE_UART_DEFAULT=y CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ_240=y; do
    grep -qx "$want" "$B/sdkconfig" || { echo "build.sh: $want missing from the build's sdkconfig" >&2; exit 1; }
done
grep -q '^0x0 bootloader/bootloader.bin$' "$B/flash_args" || { echo "build.sh: not an ESP32-S3 layout" >&2; exit 1; }
(cd "$B" && python -m esptool --chip esp32s3 merge_bin --flash_mode dio --flash_size 4MB \
    --fill-flash-size 4MB -o "$OUT/flash.bin" @flash_args)
cp "$B/spi_slave_contract.elf" "$OUT/spi-slave-contract.elf"
# The parts too, for esptool write_flash @flash_args (from OUTDIR/parts)
mkdir -p "$OUT/parts/bootloader" "$OUT/parts/partition_table"
cp "$B/flash_args" "$B/spi_slave_contract.bin" "$OUT/parts/"
cp "$B/bootloader/bootloader.bin" "$OUT/parts/bootloader/"
cp "$B/partition_table/partition-table.bin" "$OUT/parts/partition_table/"
(cd "$OUT" && sha256sum flash.bin spi-slave-contract.elf parts/spi_slave_contract.bin \
    parts/bootloader/bootloader.bin parts/partition_table/partition-table.bin > SHA256SUMS)
