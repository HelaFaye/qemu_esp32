# spi-slave-contract — ESP-IDF's spi_slave driver contract on the emulated ESP32-S3

An ESP-IDF app that runs the `spi_slave` driver through each rule of its contract, against a
master outside the chip: QEMU's `esp32s3.exi-host` (patch 0044), driven by `check.py`. It
shares `firmware/exi-slave`'s pins (SPI2 on its IO_MUX pins, CS 10, SCLK 12, MOSI 11, MISO 13,
mode 0, DMA) and uses GPIO14 as READY (open drain, active low: `post_setup_cb` pulls it low
when a transaction marked READY is armed, `post_trans_cb` releases it). The contract task runs
on core 1, so "the core that initialized the slave" is not the default.

```sh
firmware/spi-slave-contract/build.sh out                     # ESP-IDF v5.5.6 or v6.1.1 sourced
firmware/spi-slave-contract/check.py out/flash.bin run       # no -icount: see below
```

## What is checked

The contract comes from ESP-IDF v5.5.6: `docs/en/api-reference/peripherals/spi_slave.rst`,
`components/esp_driver_spi/src/gpspi/spi_slave.c`, `spi_common.c` and
`components/hal/spi_slave_hal_iram.c`.

| Driver behavior | Stage | Asserted |
|---|---|---|
| CS defines an atomic transaction | framing | two 4-byte CS frames into two 8-byte descriptors are two transactions, each with its own bytes and the same length; not merged |
| The host must wait for readiness | ready | before the slave is armed READY is high and a transfer is not taken; once armed READY goes low and the next transfer is; only it completes; a host waiting for READY when the slave never arms times out |
| `trans_len` against the descriptor | translen | an exact transfer reports `length`; short, exact and overlong transfers write nothing past the descriptor; an overlong one delivers its first `length` bits |
| DMA buffer rules | align | by ESP-IDF major version, and an unreviewed one fails. **v5.x**: an rx buffer off its word, or a length that is not whole bytes, is refused by `spi_slave_queue_trans` (`ESP_ERR_INVALID_ARG`). **v6.x**: that check is gone; each buffer goes through `spicommon_dma_setup_priv_buffer`, which refuses one off the DMA alignment unless `SPI_SLAVE_TRANS_DMA_BUFFER_ALIGN_AUTO` is set (`ESP_ERR_INVALID_STATE`, reported as `ESP_ERR_NO_MEM`), and a 12-bit length is taken; the host completes it and it comes back as itself (its `trans_len` and bytes are recorded, not asserted). Both: a 6-byte rx length and a tx buffer off its word are taken, the 6 bytes arrive, and MISO comes from the odd tx address |
| Queued descriptors belong to the driver | ownership | `queue_size` 2 takes two waiting plus the armed one and refuses a fourth (`ESP_ERR_TIMEOUT`); no result before a transfer; results are the queued descriptors, the same pointers, in order; a result not retrieved while the `queue_size`-deep result queue was full is dropped (the ISR does not check its `xQueueSendFromISR`); once retrieved, the queue takes more |
| The ISR runs on the core that initialized the slave | isrcore | callbacks on core 1 with the default affinity (init on core 1), on core 0 with `isr_cpu_id` 0; with interrupts off on the ISR's core for 1.5 s, a transfer still happens (armed before) but its completion waits until they are on |
| Callbacks run in interrupt context | callbacks | `post_setup_cb` and `post_trans_cb` ran in interrupt context every time |
| CPU-driven responses are not real-time | turnaround | 30 header/READY/payload exchanges, each payload right; the turnaround (header CS high to READY low) is printed as a distribution, with no bound asserted |

## Recorded, not asserted (the silicon decides)

- **`trans_len` for short and overlong transfers.** The docs say an overlong transfer's
  `trans_len` is `length`. In DMA mode the driver reports the peripheral's
  `SLAVE1.DATA_BITLEN` (corrected by one only when it reads `length - 1`), and on the S3 the
  HAL never gives the peripheral the descriptor's length (`spi_ll_slave_set_rx_bitlen` and
  `_tx_bitlen` are empty: "This is not used in esp32s3"), so saturation is the silicon's to
  show. The HAL's comment also says a short transfer counts its bits, not one less. The model
  (0044) stores the bits received less one: short 4 bytes reads 31, overlong 12 bytes 95.
- **Past a 6-byte rx buffer.** v5.5 takes a length that is not a multiple of 4 (spi_slave.c
  says why) and rounds the RX DMA descriptor up to one (`spi_common.c`,
  `spicommon_dma_desc_setup_link`); spi_slave.c says the peripheral stops the DMA anyway. On
  the model the DMA writes the rounded 8 bytes. Keep rx lengths multiples of 4, as the docs say.
- **Callback durations.** Without `-icount`, CCOUNT includes the host's scheduling.

## Limits

- No `-icount`: two stages time the firmware against the host (the early transfer before the
  slave arms, the transfer while interrupts are off), so virtual time follows real time. The
  turnaround figures are virtual time, not a real ESP32-S3's.
- The console is UART0. On the emulator the USB Serial/JTAG console lost lines written back to
  back (the driver's error line and the next stage's `ready`); `exi-slave` keeps USB.
- The interrupt watchdog is off (the isrcore stage's 1.5 s without interrupts).
- Espressif specifies slave operation up to 60 MHz under its stated clock conditions; nothing
  here shows a board is electrically reliable at 27 or 32 MHz. That is a logic analyzer's and a
  real host's to show.

## ESP-IDF v6.1.1 (2026-12-24)

Under v6.1.1 the `align` stage failed 4 checks while v5.5.6 passed. The cause was the driver,
not the model. v6.x removed `spi_slave_queue_trans`'s check that a DMA rx buffer is
word-aligned and a whole number of bytes. Each buffer now goes through
`spicommon_dma_setup_priv_buffer` (`esp_driver_spi/src/gpspi/spi_common.c`). Two differences
follow:
- a buffer off the DMA alignment is refused with `ESP_ERR_NO_MEM`, which is
  `spi_slave_queue_trans`'s `SPI_CHECK` wrapping the setup's `ESP_ERR_INVALID_STATE`;
- a 12-bit length is accepted.

The accepted 12-bit transaction then took the host's next transfer, in place of the six-byte
case's. That caused the other two failures.

The stage now:
- asserts each version's rules;
- has the host complete any transaction a version accepted, collecting its result through the
  public API. `spi_slave_queue_reset` is private (`esp_private/spi_slave_internal.h`), so it
  isn't used.

Recorded, not asserted, under both versions: the model writes up to the next 4-byte boundary
past an rx length. That's 2 bytes past a 6-byte buffer, and 4 bytes for the 12-bit
transaction, which reports `trans_len` 15. Firmware should size DMA rx buffers to a multiple of
4 bytes whatever the version; the silicon's behaviour past the length is unmeasured.
