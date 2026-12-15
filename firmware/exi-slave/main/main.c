/*
 * exi-slave: an ESP32-S3 as a GameCube Serial Port 2 (EXI) slave, for emulation tests of
 * the two-phase framing in AllTheFish's architecture handoff (its section 4).
 *
 * SPI2 is an ESP-IDF spi_slave on its IO_MUX pins: CS GPIO10, SCLK GPIO12, data in (the
 * console's output) GPIO11, data out GPIO13; mode 0, DMA. INT is GPIO14, open drain with the
 * internal pull-up, active low.
 *
 *   Phase A: the host clocks an 8-byte header: opcode, count, LBA (big-endian), 2 pad
 *            bytes. It reads back a status: A7 F1, a sequence number, the state.
 *   Then:    for OP_READ_PREP (0x10) the slave fills count x 512 bytes, arms them, and pulls
 *            INT low.
 *   Phase B: the host clocks the payload out; the slave releases INT and re-arms phase A.
 *
 * The payload is synthetic: byte i of the read is (LBA * 31 + i * 7) & 0xFF. No SD card
 * and no Wi-Fi: this tests the SPI slave path and the turnaround, nothing else.
 *
 * This program is free software; you can redistribute it and/or modify it under the terms
 * of the MIT licence.
 */
#include <stdio.h>
#include <string.h>
#include "driver/gpio.h"
#include "driver/spi_slave.h"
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

#define OP_READ_PREP    0x10
#define MAX_SECTORS     2
#define HEADER_LEN      8

static uint8_t *hdr_rx, *hdr_tx, *pay_rx, *pay_tx;
static volatile int64_t armed_us;

/* After the driver arms a transaction: for the payload, INT goes low (data ready) */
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

    spi_bus_config_t bus = {
        .mosi_io_num = PIN_IN, .miso_io_num = PIN_OUT, .sclk_io_num = PIN_SCLK,
        .quadwp_io_num = -1, .quadhd_io_num = -1,
        .max_transfer_sz = MAX_SECTORS * 512,
    };
    spi_slave_interface_config_t slv = {
        .spics_io_num = PIN_CS, .queue_size = 2, .mode = 0, .post_setup_cb = post_setup,
    };
    ESP_ERROR_CHECK(spi_slave_initialize(SPI2_HOST, &bus, &slv, SPI_DMA_CH_AUTO));
    hdr_rx = heap_caps_malloc(HEADER_LEN, MALLOC_CAP_DMA);
    hdr_tx = heap_caps_malloc(HEADER_LEN, MALLOC_CAP_DMA);
    pay_rx = heap_caps_malloc(MAX_SECTORS * 512, MALLOC_CAP_DMA);
    pay_tx = heap_caps_malloc(MAX_SECTORS * 512, MALLOC_CAP_DMA);
    printf("exi-slave: ready (SPI2 slave mode 0, CS %d SCLK %d IN %d OUT %d, INT %d)\n",
           PIN_CS, PIN_SCLK, PIN_IN, PIN_OUT, PIN_INT);

    uint8_t seq = 0;
    for (;;) {
        /* Phase A */
        memset(hdr_tx, 0, HEADER_LEN);
        hdr_tx[0] = 0xA7; hdr_tx[1] = 0xF1; hdr_tx[2] = seq; hdr_tx[3] = 0;
        spi_slave_transaction_t a = { .length = HEADER_LEN * 8, .rx_buffer = hdr_rx,
                                      .tx_buffer = hdr_tx, .user = NULL };
        ESP_ERROR_CHECK(spi_slave_transmit(SPI2_HOST, &a, portMAX_DELAY));
        int64_t header_us = esp_timer_get_time();
        uint8_t op = hdr_rx[0], count = hdr_rx[1];
        uint32_t lba = (uint32_t)hdr_rx[2] << 24 | hdr_rx[3] << 16 | hdr_rx[4] << 8 | hdr_rx[5];
        seq++;
        if (a.trans_len != HEADER_LEN * 8 || op != OP_READ_PREP || count == 0 || count > MAX_SECTORS) {
            printf("exi-slave: header ignored: %u bits, op %02x, count %u\n",
                   (unsigned)a.trans_len, op, count);
            continue;
        }

        /* The payload, armed; post_setup pulls INT low */
        size_t n = count * 512;
        for (size_t i = 0; i < n; i++) {
            pay_tx[i] = (uint8_t)(lba * 31 + i * 7);
        }
        spi_slave_transaction_t b = { .length = n * 8, .rx_buffer = pay_rx, .tx_buffer = pay_tx,
                                      .user = (void *)1 };
        ESP_ERROR_CHECK(spi_slave_queue_trans(SPI2_HOST, &b, portMAX_DELAY));
        spi_slave_transaction_t *done;
        ESP_ERROR_CHECK(spi_slave_get_trans_result(SPI2_HOST, &done, portMAX_DELAY));
        gpio_set_level(PIN_INT, 1);
        printf("exi-slave: read lba %lu x%u: %u bits out, armed %lld us after the header\n",
               (unsigned long)lba, count, (unsigned)done->trans_len, armed_us - header_us);
    }
}
