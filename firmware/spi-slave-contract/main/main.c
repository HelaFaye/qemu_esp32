/*
 * spi-slave-contract: the ESP-IDF spi_slave driver's contract on the emulated ESP32-S3,
 * stage by stage, against a master outside the chip (QEMU's esp32s3.exi-host, patch 0044,
 * driven by firmware/spi-slave-contract/check.py).
 *
 * SPI2 is an ESP-IDF spi_slave on its IO_MUX pins, as firmware/exi-slave has it: CS GPIO10,
 * SCLK GPIO12, MOSI GPIO11, MISO GPIO13; mode 0, DMA. READY is GPIO14, open drain with the
 * internal pull-up, active low: post_setup_cb pulls it low once a transaction marked
 * READY is armed, post_trans_cb releases it.
 *
 * Each stage prints "contract: STAGE ready" when the host may act, and
 * "contract: STAGE key=value ..." with what the driver did. Values are what this firmware
 * saw, in virtual time on the emulator; check.py decides what passes. The contract, from
 * ESP-IDF v5.5's docs/en/api-reference/peripherals/spi_slave.rst and
 * components/esp_driver_spi/src/gpspi/spi_slave.c:
 *
 *   framing    CS defines a transaction: two CS frames are two transactions, never merged
 *   ready      a transfer before the slave is armed is not received; READY says when it is;
 *              a host waiting for READY times out when the slave never arms
 *   translen   trans_len for short, exact and overlong transfers. The docs say it saturates
 *              at length; on the S3 the HAL never gives the peripheral the length
 *              (spi_ll_slave_set_rx/tx_bitlen are empty), so that is the silicon's to
 *              show: check.py asserts the exact case and records the others
 *   align      v5.5: with DMA the rx buffer must be word aligned and a whole number of
 *              bytes (spi_slave_queue_trans: ESP_ERR_INVALID_ARG otherwise). v6.x drops that
 *              check: each buffer goes through spicommon_dma_setup_priv_buffer, which
 *              refuses one off the DMA alignment unless SPI_SLAVE_TRANS_DMA_BUFFER_ALIGN_AUTO
 *              is set (ESP_ERR_INVALID_STATE, which spi_slave_queue_trans reports as
 *              ESP_ERR_NO_MEM), and nothing checks whole bytes, so a 12-bit length is taken.
 *              A transaction taken here is completed by the host and its result collected
 *              (public API only) before the next case; check.py records what it got.
 *              Neither version checks that the length is a multiple of 4
 *              (v5.5's spi_slave.c says why), though the RX descriptor is rounded up to one
 *              (spi_common.c): check.py records what lands past a 6-byte buffer
 *   ownership  queued descriptors belong to the driver until get_trans_result returns
 *              them, the same pointers, in order; queue_size waiting plus the armed one,
 *              then ESP_ERR_TIMEOUT; a result not retrieved in time is dropped
 *   isrcore    the ISR, and so the callbacks, run on the core that initialized the slave,
 *              or on isr_cpu_id's; blocked interrupts on that core delay completion
 *   callbacks  post_setup_cb and post_trans_cb run in interrupt context; how long they take
 *   turnaround the CPU-driven response time, for a distribution (no deterministic claim)
 *
 * This program is free software; you can redistribute it and/or modify it under the terms
 * of the MIT licence.
 */
#include "esp_idf_version.h"
#include <stdio.h>
#include <string.h>
#include "driver/gpio.h"
#include "driver/spi_slave.h"
#include "esp_cpu.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "soc/gpio_struct.h"

#define PIN_CS      10
#define PIN_SCLK    12
#define PIN_MOSI    11
#define PIN_MISO    13
#define PIN_READY   14

#define BUF         64
#define CANARY      0xEE
#define WAIT        pdMS_TO_TICKS(10000)
#define READY_FLAG  ((void *)1)
#ifndef CONTRACT_CORE
#define CONTRACT_CORE 1
#endif

static uint8_t *rx[4], *tx[4];

/* What the callbacks saw */
static volatile int cb_count, cb_core_mask, cb_not_isr;
static volatile uint32_t cb_max_cycles;
static volatile int64_t cb_post_trans_us;

static void IRAM_ATTR note(uint32_t start)
{
    uint32_t spent = esp_cpu_get_cycle_count() - start;
    cb_count++;
    cb_core_mask |= 1 << esp_cpu_get_core_id();
    cb_not_isr += !xPortInIsrContext();
    if (spent > cb_max_cycles) {
        cb_max_cycles = spent;
    }
}

static void IRAM_ATTR post_setup(spi_slave_transaction_t *t)
{
    uint32_t start = esp_cpu_get_cycle_count();
    if (t->user == READY_FLAG) {
        GPIO.out_w1tc = 1u << PIN_READY;
    }
    note(start);
}

static void IRAM_ATTR post_trans(spi_slave_transaction_t *t)
{
    uint32_t start = esp_cpu_get_cycle_count();
    GPIO.out_w1ts = 1u << PIN_READY;
    cb_post_trans_us = esp_timer_get_time();
    note(start);
}

static void slave_up(int queue_size, esp_intr_cpu_affinity_t isr_cpu)
{
    spi_bus_config_t bus = {
        .mosi_io_num = PIN_MOSI, .miso_io_num = PIN_MISO, .sclk_io_num = PIN_SCLK,
        .quadwp_io_num = -1, .quadhd_io_num = -1, .max_transfer_sz = BUF,
        .isr_cpu_id = isr_cpu,
    };
    spi_slave_interface_config_t slv = {
        .spics_io_num = PIN_CS, .queue_size = queue_size, .mode = 0,
        .post_setup_cb = post_setup, .post_trans_cb = post_trans,
    };
    ESP_ERROR_CHECK(spi_slave_initialize(SPI2_HOST, &bus, &slv, SPI_DMA_CH_AUTO));
}

static void slave_down(void)
{
    ESP_ERROR_CHECK(spi_slave_free(SPI2_HOST));
}

static void fill(int k, uint8_t base)
{
    memset(rx[k], CANARY, BUF);
    for (int i = 0; i < BUF; i++) {
        tx[k][i] = (uint8_t)(base + i);
    }
}

static spi_slave_transaction_t trans(int k, size_t bits, void *user)
{
    spi_slave_transaction_t t = { .length = bits, .rx_buffer = rx[k], .tx_buffer = tx[k],
                                  .user = user };
    return t;
}

static void hex(const char *key, const uint8_t *p, int n)
{
    printf(" %s=", key);
    for (int i = 0; i < n; i++) {
        printf("%02x", p[i]);
    }
}

static int canary_intact(const uint8_t *p, int from)
{
    for (int i = from; i < BUF; i++) {
        if (p[i] != CANARY) {
            return 0;
        }
    }
    return 1;
}

/* CS defines a transaction: two 4-byte frames into two 8-byte descriptors */
static void stage_framing(void)
{
    fill(0, 0x10);
    fill(1, 0x20);
    spi_slave_transaction_t a = trans(0, 64, READY_FLAG), b = trans(1, 64, READY_FLAG), *r1, *r2;
    ESP_ERROR_CHECK(spi_slave_queue_trans(SPI2_HOST, &a, WAIT));
    ESP_ERROR_CHECK(spi_slave_queue_trans(SPI2_HOST, &b, WAIT));
    printf("contract: framing ready\n");
    esp_err_t e1 = spi_slave_get_trans_result(SPI2_HOST, &r1, WAIT);
    esp_err_t e2 = spi_slave_get_trans_result(SPI2_HOST, &r2, WAIT);
    printf("contract: framing e1=%d e2=%d len1=%u len2=%u", e1, e2,
           (unsigned)a.trans_len, (unsigned)b.trans_len);
    hex("rx1", rx[0], 8);
    hex("rx2", rx[1], 8);
    printf("\n");
}

/* Readiness: an early transfer is not received; READY low once armed; never armed: timeout */
static void stage_ready(void)
{
    fill(0, 0x30);
    printf("contract: ready early\n");             /* not armed: the host's transfer now is lost */
    vTaskDelay(pdMS_TO_TICKS(2000));
    spi_slave_transaction_t a = trans(0, 32, READY_FLAG), *r, *none;
    ESP_ERROR_CHECK(spi_slave_queue_trans(SPI2_HOST, &a, WAIT));
    printf("contract: ready armed\n");
    esp_err_t e = spi_slave_get_trans_result(SPI2_HOST, &r, WAIT);
    esp_err_t extra = spi_slave_get_trans_result(SPI2_HOST, &none, 0);
    printf("contract: ready e=%d len=%u extra=%d", e, (unsigned)a.trans_len, extra);
    hex("rx", rx[0], 4);
    printf("\n");
    printf("contract: ready never\n");             /* nothing armed: the host's wait times out */
    vTaskDelay(pdMS_TO_TICKS(1000));
    printf("contract: ready never-done\n");
}

/* trans_len: short, exact and overlong against a 64-bit descriptor */
static void stage_translen(void)
{
    spi_slave_transaction_t t[3];
    for (int k = 0; k < 3; k++) {
        fill(k, (uint8_t)(0x40 + 0x10 * k));
        t[k] = trans(k, 64, READY_FLAG);
        ESP_ERROR_CHECK(spi_slave_queue_trans(SPI2_HOST, &t[k], WAIT));
    }
    printf("contract: translen ready\n");
    spi_slave_transaction_t *r;
    for (int k = 0; k < 3; k++) {
        ESP_ERROR_CHECK(spi_slave_get_trans_result(SPI2_HOST, &r, WAIT));
    }
    printf("contract: translen short=%u exact=%u over=%u canary=%d%d%d",
           (unsigned)t[0].trans_len, (unsigned)t[1].trans_len, (unsigned)t[2].trans_len,
           canary_intact(rx[0], 4), canary_intact(rx[1], 8), canary_intact(rx[2], 8));
    hex("rx_over", rx[2], 12);
    printf("\n");
}

/* DMA buffer rules: what the driver refuses, and what it takes */
static void stage_align(void)
{
    fill(0, 0x60);
    fill(1, 0x70);
    /* READY-marked: a version that takes one lets the host complete it */
    spi_slave_transaction_t odd_addr = { .length = 64, .rx_buffer = rx[0] + 1, .tx_buffer = tx[0],
                                         .user = READY_FLAG };
    spi_slave_transaction_t odd_bits = { .length = 12, .rx_buffer = rx[0], .tx_buffer = tx[0],
                                         .user = READY_FLAG };
    esp_err_t e_addr = spi_slave_queue_trans(SPI2_HOST, &odd_addr, 0);
    esp_err_t e_bits = spi_slave_queue_trans(SPI2_HOST, &odd_bits, 0);
    /* v6.x takes the 12-bit one. The host completes whatever was taken (check.py sends one
     * transfer each), and its result is collected here, or it would take the next case's */
    int taken = (e_addr == ESP_OK) + (e_bits == ESP_OK);
    printf("contract: align_taken n=%d\n", taken);
    unsigned bits_len = 0;
    int bits_done = -1;
    for (int k = 0; k < taken; k++) {
        spi_slave_transaction_t *got;
        esp_err_t eg = spi_slave_get_trans_result(SPI2_HOST, &got, WAIT);
        if (eg == ESP_OK && got == &odd_bits) {
            bits_done = 0;
            bits_len = (unsigned)odd_bits.trans_len;
        }
    }
    if (taken) {
        printf("contract: align_drained bits_done=%d bits_len=%u", bits_done, bits_len);
        hex("rx", rx[0], 8);
        printf("\n");
        fill(0, 0x60);
    }
    /* six bytes (not a multiple of 4: taken), and a tx buffer off its word */
    spi_slave_transaction_t six = { .length = 48, .rx_buffer = rx[0], .tx_buffer = tx[1] + 1,
                                    .user = READY_FLAG };
    esp_err_t e_six = spi_slave_queue_trans(SPI2_HOST, &six, WAIT);
    printf("contract: align ready\n");
    spi_slave_transaction_t *r;
    esp_err_t e = e_six == ESP_OK ? spi_slave_get_trans_result(SPI2_HOST, &r, WAIT) : e_six;
    printf("contract: align idf=%d.%d odd_addr=%d odd_bits=%d taken=%d six=%d done=%d len=%u canary=%d",
           ESP_IDF_VERSION_MAJOR, ESP_IDF_VERSION_MINOR, e_addr, e_bits, taken, e_six, e,
           (unsigned)six.trans_len, canary_intact(rx[0], 6));
    hex("rx", rx[0], 8);
    printf("\n");
}

/* Ownership: the driver holds queue_size waiting descriptors plus the one armed, and refuses
 * more; results come back as the same descriptors, in order; and they must be retrieved: the
 * result queue is queue_size deep too, and the ISR drops a result that finds it full
 * (spi_slave.c's xQueueSendFromISR(host->ret_queue, ...) is not checked) */
static void stage_ownership(void)
{
    slave_down();
    slave_up(2, ESP_INTR_CPU_AFFINITY_AUTO);
    spi_slave_transaction_t t[4];
    for (int k = 0; k < 4; k++) {
        fill(k, (uint8_t)(0x80 + 0x10 * k));
        t[k] = trans(k, 32, READY_FLAG);
    }
    spi_slave_transaction_t *r[3] = { NULL, NULL, NULL }, *r0 = NULL;
    esp_err_t qa = spi_slave_queue_trans(SPI2_HOST, &t[0], 0);     /* armed at once */
    esp_err_t qb = spi_slave_queue_trans(SPI2_HOST, &t[1], 0);
    esp_err_t qc = spi_slave_queue_trans(SPI2_HOST, &t[2], 0);
    esp_err_t qd = spi_slave_queue_trans(SPI2_HOST, &t[3], 0);     /* 2 waiting: refused */
    esp_err_t g0 = spi_slave_get_trans_result(SPI2_HOST, &r0, 0);  /* nothing done yet */
    printf("contract: ownership ready\n");
    vTaskDelay(pdMS_TO_TICKS(3000));         /* the host completes all three meanwhile */
    esp_err_t g[3];
    for (int k = 0; k < 3; k++) {
        g[k] = spi_slave_get_trans_result(SPI2_HOST, &r[k], pdMS_TO_TICKS(500));
    }
    printf("contract: ownership qa=%d qb=%d qc=%d qd_full=%d g0=%d g1=%d g2=%d g3_lost=%d"
           " first_is_a=%d second_is_b=%d",
           qa, qb, qc, qd, g0, g[0], g[1], g[2], r[0] == &t[0], r[1] == &t[1]);
    hex("rx1", rx[0], 4);
    hex("rx2", rx[1], 4);
    hex("rx3", rx[2], 4);
    printf("\n");
    /* Room again: d goes in, and completes as itself, retrieved this time */
    esp_err_t qd2 = spi_slave_queue_trans(SPI2_HOST, &t[3], 0);
    printf("contract: ownership-again ready\n");
    spi_slave_transaction_t *r3 = NULL;
    esp_err_t g4 = spi_slave_get_trans_result(SPI2_HOST, &r3, WAIT);
    printf("contract: ownership-again qd=%d g=%d is_d=%d\n", qd2, g4, g4 == ESP_OK && r3 == &t[3]);
    slave_down();
    slave_up(4, ESP_INTR_CPU_AFFINITY_AUTO);
}

/* Which core runs the ISR (and the callbacks); blocked interrupts there delay completion */
static void isrcore_once(const char *name, esp_intr_cpu_affinity_t affinity)
{
    slave_down();
    slave_up(4, affinity);
    cb_core_mask = 0;
    fill(0, 0xB0);
    spi_slave_transaction_t a = trans(0, 32, READY_FLAG), *r;
    ESP_ERROR_CHECK(spi_slave_queue_trans(SPI2_HOST, &a, WAIT));
    printf("contract: isrcore %s ready\n", name);
    esp_err_t e = spi_slave_get_trans_result(SPI2_HOST, &r, WAIT);
    printf("contract: isrcore %s e=%d task_core=%d cb_cores=%d\n", name, e,
           esp_cpu_get_core_id(), cb_core_mask);
}

static void stage_isrcore(void)
{
    isrcore_once("auto", ESP_INTR_CPU_AFFINITY_AUTO);
    isrcore_once("core0", ESP_INTR_CPU_AFFINITY_0);

    /* Starvation: this core (the ISR's, with AUTO) keeps interrupts off for 1.5 s while the
     * host's transfer happens; the completion callback can only run afterwards */
    slave_down();
    slave_up(4, ESP_INTR_CPU_AFFINITY_AUTO);
    fill(0, 0xC0);
    spi_slave_transaction_t a = trans(0, 32, NULL), *r;
    ESP_ERROR_CHECK(spi_slave_queue_trans(SPI2_HOST, &a, WAIT));
    cb_post_trans_us = 0;
    static portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
    printf("contract: isrcore starve ready\n");
    vTaskDelay(pdMS_TO_TICKS(100));                 /* the line goes out before interrupts stop */
    int64_t off = esp_timer_get_time();
    portENTER_CRITICAL(&mux);
    while (esp_timer_get_time() - off < 1500000) {
    }
    int64_t on = esp_timer_get_time();
    int64_t seen_while_off = cb_post_trans_us;
    portEXIT_CRITICAL(&mux);
    esp_err_t e = spi_slave_get_trans_result(SPI2_HOST, &r, WAIT);
    printf("contract: isrcore starve e=%d while_off=%d after_on_us=%lld\n", e,
           seen_while_off != 0, (long long)(cb_post_trans_us - on));
}

/* The callbacks: interrupt context, and how long they took */
static void stage_callbacks(void)
{
    printf("contract: callbacks count=%d not_isr=%d max_cycles=%u\n", cb_count, cb_not_isr,
           (unsigned)cb_max_cycles);
}

/* Turnaround: header in, payload armed with READY; the host times CS high to READY low */
static void stage_turnaround(void)
{
    printf("contract: turnaround ready\n");
    for (int k = 0; k < 30; k++) {
        fill(0, 0);
        fill(1, (uint8_t)k);
        spi_slave_transaction_t h = trans(0, 64, NULL), p = trans(1, 32 * 8, READY_FLAG), *r;   /* the host polls for h, waits READY for p */
        ESP_ERROR_CHECK(spi_slave_transmit(SPI2_HOST, &h, WAIT));
        ESP_ERROR_CHECK(spi_slave_queue_trans(SPI2_HOST, &p, WAIT));
        ESP_ERROR_CHECK(spi_slave_get_trans_result(SPI2_HOST, &r, WAIT));
    }
    printf("contract: turnaround done\n");
}

static void contract(void *arg)
{
    for (int k = 0; k < 4; k++) {
        rx[k] = heap_caps_aligned_alloc(4, BUF, MALLOC_CAP_DMA);
        tx[k] = heap_caps_aligned_alloc(4, BUF, MALLOC_CAP_DMA);
    }
    gpio_config_t io = { .pin_bit_mask = 1ull << PIN_READY, .mode = GPIO_MODE_OUTPUT_OD,
                         .pull_up_en = GPIO_PULLUP_ENABLE };
    gpio_config(&io);
    gpio_set_level(PIN_READY, 1);
    slave_up(4, ESP_INTR_CPU_AFFINITY_AUTO);
    printf("contract: start (SPI2 slave mode 0 DMA, CS %d SCLK %d MOSI %d MISO %d READY %d,"
           " task on core %d) ready_level=%d out=%08lx enable=%08lx\n", PIN_CS, PIN_SCLK,
           PIN_MOSI, PIN_MISO, PIN_READY, esp_cpu_get_core_id(), gpio_get_level(PIN_READY),
           (unsigned long)GPIO.out, (unsigned long)GPIO.enable);
    stage_framing();
    stage_ready();
    stage_translen();
    stage_align();
    stage_ownership();
    stage_isrcore();
    stage_callbacks();
    stage_turnaround();
    printf("contract: end\n");
    vTaskDelete(NULL);
}

void app_main(void)
{
    /* On core 1, so "the core that initialized the slave" is not the default core 0 */
    xTaskCreatePinnedToCore(contract, "contract", 4096, NULL, 5, NULL, CONTRACT_CORE);
}
