/*
 * exi-slave: an ESP32-S3 as a GameCube Serial Port 2 (EXI) slave, for emulation tests of
 * the framing in AllTheFish's architecture handoff (its section 4), protocol v2 of
 * AllTheFish's docs/engineering/sp2-p4-bridge-contract.md.
 *
 * SPI2 is an ESP-IDF spi_slave on its IO_MUX pins: CS GPIO10, SCLK GPIO12, data in (the
 * console's output) GPIO11, data out GPIO13; mode 0, DMA. INT is GPIO14, open drain with the
 * internal pull-up, active low.
 *
 * Protocol v2. Every chip-select session starts with an 8-byte exchange: the host clocks a
 * header (opcode, count, LBA big-endian, 2 pad bytes) while the slave sends its status: A7 F1,
 * a sequence number (counting sessions), the state, the last write's result (0 none yet, 1 its
 * bytes matched, 2 they did not or the payload was short), then 3 reserved bytes. Readiness
 * travels in that status, so a host can poll and never needs INT:
 *
 *   state 0 idle       OP_READ (0x10, count 1-2) asks for count x 512 bytes at LBA.
 *   state 1 preparing  the next status-only sessions; OP_POLL (0x00) headers count them, and
 *                      the payload is ready after READY_AFTER_POLLS of them.
 *   state 2 ready      the slave arms the 8 status bytes and the payload as one transaction,
 *                      and pulls INT low. A host that reads state 2 keeps CS low and clocks
 *                      the payload in the same session. A host that deselects after 8 bytes
 *                      has declined it (trans_len 64): the slave arms it again.
 *   state 3 receiving  after OP_WRITE (0x20, count 1-2, from idle): the slave arms the 8 status
 *                      bytes and room for count x 512 bytes as one transaction. A host that
 *                      reads state 3 keeps CS low and clocks the payload in the same session;
 *                      the slave checks it against the pattern and reports the result in byte
 *                      4 of every later status, back in state 0. A host that deselects after 8
 *                      bytes has declined it: the slave arms it again, the result unchanged.
 *
 * Between transactions the slave isn't armed and the host reads 0xFF: no A7 F1, try again.
 * The payload is synthetic: byte i of a read, and of the write the slave expects, is
 * (LBA * 31 + i * 7) & 0xFF. No SD card
 * and no Wi-Fi: this tests the SPI slave path, the polling and the turnaround, nothing else.
 *
 * This program is free software; you can redistribute it and/or modify it under the terms
 * of the MIT licence.
 */
#include <stdbool.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include "driver/gpio.h"
#include "driver/spi_slave.h"
#include "driver/uart.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "soc/gpio_struct.h"

#define PIN_CS      10
#define PIN_SCLK    12
#define PIN_IN      11      /* MOSI: the console's output */
#define PIN_OUT     13      /* MISO: to the console */
#define PIN_INT     14

#define OP_POLL         0x00
#define OP_READ         0x10
#define OP_WRITE        0x20
#define MAX_SECTORS     2
#define HEADER_LEN      8
#define READY_AFTER_POLLS 3

enum { STATE_IDLE = 0, STATE_PREPARING = 1, STATE_READY = 2, STATE_RECEIVING = 3 };
enum { WRITE_NONE = 0, WRITE_MATCHED = 1, WRITE_MISMATCHED = 2 };

static uint8_t *rx, *tx;

/* Reports ("exi-slave: ...") go to UART0, which blocks rather than drops: ESP-IDF's USB-Serial-
 * JTAG console drops all output while its SOF-based connection monitor judges the host gone,
 * on hardware as in QEMU, so a test that counts reports cannot rely on it. The console (USB)
 * keeps ESP-IDF's own boot and log output. UART0 TX is GPIO43. */
#define REPORT_UART     UART_NUM_0
#define REPORT_BAUD     115200

static void report(const char *fmt, ...)
{
    char line[160];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(line, sizeof(line), fmt, ap);
    va_end(ap);
    if (n < 0) {
        return;
    }
    if ((size_t)n >= sizeof(line)) {
        n = sizeof(line) - 1;
        line[n - 1] = '\n';
    }
    uart_write_bytes(REPORT_UART, line, n);    /* no TX ring buffer: blocks until in the FIFO */
}
static volatile int64_t armed_us;

/* After the driver arms a transaction: for the ready payload, INT goes low (data ready) */
static void IRAM_ATTR post_setup(spi_slave_transaction_t *t)
{
    if (t->user) {
        GPIO.out_w1tc = 1u << PIN_INT;
        armed_us = esp_timer_get_time();
    }
}

void app_main(void)
{
    gpio_config_t io = {
        .pin_bit_mask = 1ull << PIN_INT,
        .mode = GPIO_MODE_OUTPUT_OD,
        .pull_up_en = GPIO_PULLUP_ENABLE,
    };
    gpio_config(&io);
    gpio_set_level(PIN_INT, 1);

    uart_config_t uc = {
        .baud_rate = REPORT_BAUD, .data_bits = UART_DATA_8_BITS, .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1, .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    };
    ESP_ERROR_CHECK(uart_driver_install(REPORT_UART, 256, 0, 0, NULL, 0));
    ESP_ERROR_CHECK(uart_param_config(REPORT_UART, &uc));

    const size_t max_len = HEADER_LEN + MAX_SECTORS * 512;
    spi_bus_config_t bus = {
        .mosi_io_num = PIN_IN, .miso_io_num = PIN_OUT, .sclk_io_num = PIN_SCLK,
        .quadwp_io_num = -1, .quadhd_io_num = -1,
        .max_transfer_sz = max_len,
    };
    spi_slave_interface_config_t slv = {
        .spics_io_num = PIN_CS, .queue_size = 2, .mode = 0, .post_setup_cb = post_setup,
    };
    ESP_ERROR_CHECK(spi_slave_initialize(SPI2_HOST, &bus, &slv, SPI_DMA_CH_AUTO));
    rx = heap_caps_malloc(max_len, MALLOC_CAP_DMA);
    tx = heap_caps_malloc(max_len, MALLOC_CAP_DMA);
    report("exi-slave: ready, protocol v2 (SPI2 slave mode 0, CS %d SCLK %d IN %d OUT %d, INT %d)\n",
           PIN_CS, PIN_SCLK, PIN_IN, PIN_OUT, PIN_INT);

    uint8_t seq = 0, state = STATE_IDLE, count = 0, write_result = WRITE_NONE;
    uint32_t lba = 0, polls = 0;
    int64_t header_us = 0;
    for (;;) {
        /* The status, and after it the payload once ready, or room for a write's */
        const bool receiving = state == STATE_RECEIVING;
        size_t n = (state == STATE_READY || receiving) ? (size_t)count * 512 : 0;
        memset(tx, 0, HEADER_LEN);
        tx[0] = 0xA7; tx[1] = 0xF1; tx[2] = seq; tx[3] = state;
        tx[4] = write_result;
        for (size_t i = 0; i < n; i++) {
            tx[HEADER_LEN + i] = receiving ? 0 : (uint8_t)(lba * 31 + i * 7);
        }
        spi_slave_transaction_t t = { .length = (HEADER_LEN + n) * 8, .rx_buffer = rx,
                                      .tx_buffer = tx,
                                      .user = (n && !receiving) ? (void *)1 : NULL };
        ESP_ERROR_CHECK(spi_slave_transmit(SPI2_HOST, &t, portMAX_DELAY));
        seq++;
        uint32_t bits = (uint32_t)t.trans_len;

        if (state == STATE_READY) {
            gpio_set_level(PIN_INT, 1);
            if (bits >= (HEADER_LEN + n) * 8) {
                report("exi-slave: read lba %lu x%u: %u bits out, armed %lld us after the header\n",
                       (unsigned long)lba, count, (unsigned)(bits - HEADER_LEN * 8),
                       armed_us - header_us);
                state = STATE_IDLE;
            } else {
                report("exi-slave: ready payload declined: %u bits\n", (unsigned)bits);
            }
            continue;
        }
        if (receiving) {
            if (bits == HEADER_LEN * 8) {
                report("exi-slave: write payload declined: %u bits\n", (unsigned)bits);
                continue;
            }
            size_t got = bits > HEADER_LEN * 8 ? (bits - HEADER_LEN * 8) / 8 : 0;
            size_t bad = n;
            for (size_t i = 0; i < n && i < got; i++) {
                if (rx[HEADER_LEN + i] != (uint8_t)(lba * 31 + i * 7)) {
                    bad = i;
                    break;
                }
            }
            write_result = (got >= n && bad == n) ? WRITE_MATCHED : WRITE_MISMATCHED;
            if (write_result == WRITE_MATCHED) {
                report("exi-slave: write lba %lu x%u: %u bits in, matched\n",
                       (unsigned long)lba, count, (unsigned)(bits - HEADER_LEN * 8));
            } else {
                report("exi-slave: write lba %lu x%u: %u bits in, mismatched (first at byte %u)\n",
                       (unsigned long)lba, count, (unsigned)(bits - HEADER_LEN * 8),
                       (unsigned)(got < n && bad == n ? got : bad));
            }
            state = STATE_IDLE;
            continue;
        }
        uint8_t op = rx[0], c = rx[1];
        uint32_t l = (uint32_t)rx[2] << 24 | rx[3] << 16 | rx[4] << 8 | rx[5];
        if (bits != HEADER_LEN * 8) {
            report("exi-slave: header ignored: %u bits\n", (unsigned)bits);
        } else if (op == OP_POLL) {
            if (state == STATE_PREPARING && ++polls >= READY_AFTER_POLLS) {
                state = STATE_READY;
            }
        } else if (op == OP_READ && state == STATE_IDLE && c >= 1 && c <= MAX_SECTORS) {
            count = c;
            lba = l;
            polls = 0;
            state = STATE_PREPARING;
            header_us = esp_timer_get_time();
        } else if (op == OP_WRITE && state == STATE_IDLE && c >= 1 && c <= MAX_SECTORS) {
            count = c;
            lba = l;
            state = STATE_RECEIVING;
        } else {
            report("exi-slave: header ignored: op %02x, count %u, state %u\n", op, c, state);
        }
    }
}
