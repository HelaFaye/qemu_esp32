#include <inttypes.h>
#include <stdio.h>
#include <string.h>

#include "driver/gpio.h"
#include "driver/rmt_encoder.h"
#include "driver/rmt_rx.h"
#include "driver/rmt_tx.h"
#include "esp_chip_info.h"
#include "esp_event.h"
#include "esp_idf_version.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/task.h"

#define PIN_SYNC       GPIO_NUM_1
#define PIN_RMT_TX     GPIO_NUM_2
#define PIN_RMT_RX     GPIO_NUM_4
#define PIN_ISR_MARK   GPIO_NUM_5
#define PIN_TASK_MARK  GPIO_NUM_8
#define PIN_TEST_MARK  GPIO_NUM_9
#define PIN_TX1        GPIO_NUM_10
#define PIN_RX1        GPIO_NUM_11
#define PIN_ERROR      GPIO_NUM_12
#define PIN_SPARE      GPIO_NUM_13

#define RMT_RESOLUTION_HZ 1000000U
#define RX_DONE_BIT       BIT0
#define RX_TIMEOUT_MS     1000
#define RX_SYMBOL_CAP     128

static const char *TAG = "rmt-validate";
static EventGroupHandle_t rx_events;
static rmt_symbol_word_t rx_symbols[RX_SYMBOL_CAP];
static volatile size_t rx_symbol_count;

static const gpio_num_t marker_pins[] = {
    PIN_SYNC, PIN_ISR_MARK, PIN_TASK_MARK, PIN_TEST_MARK, PIN_ERROR, PIN_SPARE
};

static void markers_init(void)
{
    gpio_config_t cfg = {
        .pin_bit_mask = (1ULL << PIN_SYNC) | (1ULL << PIN_ISR_MARK) |
                        (1ULL << PIN_TASK_MARK) | (1ULL << PIN_TEST_MARK) |
                        (1ULL << PIN_ERROR) | (1ULL << PIN_SPARE),
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_ERROR_CHECK(gpio_config(&cfg));
    for (size_t i = 0; i < sizeof(marker_pins) / sizeof(marker_pins[0]); ++i) {
        ESP_ERROR_CHECK(gpio_set_level(marker_pins[i], 0));
    }
}

static bool rx_done_callback(rmt_channel_handle_t channel,
                             const rmt_rx_done_event_data_t *edata,
                             void *user_ctx)
{
    (void)channel;
    (void)user_ctx;
    rx_symbol_count = edata->num_symbols;
    BaseType_t high_task_wakeup = pdFALSE;
    xEventGroupSetBitsFromISR(rx_events, RX_DONE_BIT, &high_task_wakeup);
    return high_task_wakeup == pdTRUE;
}

static void print_symbols(const rmt_symbol_word_t *symbols, size_t count)
{
    printf("{\"event\":\"rx_symbols\",\"count\":%u,\"symbols\":[",
           (unsigned)count);
    for (size_t i = 0; i < count; ++i) {
        printf("%s{\"l0\":%u,\"d0\":%u,\"l1\":%u,\"d1\":%u}",
               i ? "," : "",
               (unsigned)symbols[i].level0, (unsigned)symbols[i].duration0,
               (unsigned)symbols[i].level1, (unsigned)symbols[i].duration1);
    }
    puts("]}");
}

static esp_err_t run_rx_tx_case(rmt_channel_handle_t tx,
                                rmt_channel_handle_t rx,
                                rmt_encoder_handle_t encoder,
                                const char *test_id,
                                uint16_t low_duration)
{
    /* Two complete RMT symbols ensure the long low interval is bounded by edges. */
    rmt_symbol_word_t tx_data[] = {
        {.level0 = 1, .duration0 = 10, .level1 = 0, .duration1 = low_duration},
        {.level0 = 1, .duration0 = 10, .level1 = 0, .duration1 = 20},
    };
    rmt_receive_config_t rx_cfg = {
        .signal_range_min_ns = 1000,
        .signal_range_max_ns = 300000,
    };
    rmt_transmit_config_t tx_cfg = {
        .loop_count = 0,
        .flags.eot_level = 0,
    };

    xEventGroupClearBits(rx_events, RX_DONE_BIT);
    rx_symbol_count = 0;
    memset(rx_symbols, 0, sizeof(rx_symbols));

    gpio_set_level(PIN_TEST_MARK, 1);
    gpio_set_level(PIN_SYNC, 1);
    esp_rom_delay_us(5);
    gpio_set_level(PIN_SYNC, 0);

    esp_err_t err = rmt_receive(rx, rx_symbols, sizeof(rx_symbols), &rx_cfg);
    if (err != ESP_OK) {
        gpio_set_level(PIN_ERROR, 1);
        printf("{\"event\":\"test\",\"id\":\"%s\",\"stage\":\"arm_rx\",\"err\":%d}\n",
               test_id, (int)err);
        gpio_set_level(PIN_TEST_MARK, 0);
        return err;
    }

    const int64_t start_us = esp_timer_get_time();
    err = rmt_transmit(tx, encoder, tx_data, sizeof(tx_data), &tx_cfg);
    if (err == ESP_OK) {
        err = rmt_tx_wait_all_done(tx, RX_TIMEOUT_MS);
    }
    if (err != ESP_OK) {
        gpio_set_level(PIN_ERROR, 1);
        printf("{\"event\":\"test\",\"id\":\"%s\",\"stage\":\"tx\",\"err\":%d}\n",
               test_id, (int)err);
    }

    EventBits_t bits = xEventGroupWaitBits(rx_events, RX_DONE_BIT, pdTRUE,
                                           pdFALSE, pdMS_TO_TICKS(RX_TIMEOUT_MS));
    const int64_t elapsed_us = esp_timer_get_time() - start_us;
    if ((bits & RX_DONE_BIT) == 0) {
        gpio_set_level(PIN_ERROR, 1);
        printf("{\"event\":\"test\",\"id\":\"%s\",\"stage\":\"rx_timeout\","
               "\"requested_low_us\":%u,\"elapsed_us\":%" PRId64 "}\n",
               test_id, (unsigned)low_duration, elapsed_us);
        gpio_set_level(PIN_TEST_MARK, 0);
        return ESP_ERR_TIMEOUT;
    }

    gpio_set_level(PIN_TASK_MARK, 1);
    printf("{\"event\":\"test\",\"id\":\"%s\",\"requested_low_us\":%u,"
           "\"elapsed_us\":%" PRId64 ",\"rx_count\":%u}\n",
           test_id, (unsigned)low_duration, elapsed_us, (unsigned)rx_symbol_count);
    print_symbols(rx_symbols, rx_symbol_count);
    gpio_set_level(PIN_TASK_MARK, 0);
    gpio_set_level(PIN_TEST_MARK, 0);
    return err;
}

static void create_channels(rmt_channel_handle_t *tx,
                            rmt_channel_handle_t *rx,
                            rmt_encoder_handle_t *encoder)
{
    rmt_tx_channel_config_t tx_cfg = {
        .gpio_num = PIN_RMT_TX,
        .clk_src = RMT_CLK_SRC_DEFAULT,
        .resolution_hz = RMT_RESOLUTION_HZ,
        .mem_block_symbols = 64,
        .trans_queue_depth = 2,
        .flags.invert_out = false,
        .flags.with_dma = false,
        .flags.io_loop_back = false,
    };
    rmt_rx_channel_config_t rx_cfg = {
        .gpio_num = PIN_RMT_RX,
        .clk_src = RMT_CLK_SRC_DEFAULT,
        .resolution_hz = RMT_RESOLUTION_HZ,
        .mem_block_symbols = 64,
        .flags.invert_in = false,
        .flags.with_dma = false,
    };
    rmt_copy_encoder_config_t encoder_cfg = {};
    ESP_ERROR_CHECK(rmt_new_tx_channel(&tx_cfg, tx));
    ESP_ERROR_CHECK(rmt_new_rx_channel(&rx_cfg, rx));
    ESP_ERROR_CHECK(rmt_new_copy_encoder(&encoder_cfg, encoder));
    rmt_rx_event_callbacks_t callbacks = {.on_recv_done = rx_done_callback};
    ESP_ERROR_CHECK(rmt_rx_register_event_callbacks(*rx, &callbacks, NULL));
    ESP_ERROR_CHECK(rmt_enable(*tx));
    ESP_ERROR_CHECK(rmt_enable(*rx));
}

void app_main(void)
{
    esp_chip_info_t chip;
    esp_chip_info(&chip);
    rx_events = xEventGroupCreate();
    if (rx_events == NULL) {
        ESP_LOGE(TAG, "failed to create RX event group");
        return;
    }
    markers_init();

    printf("{\"event\":\"run_start\",\"schema\":1,"
           "\"board\":\"esp32-s3-supermini\",\"idf\":\"%s\","
           "\"chip_model\":%d,\"chip_revision\":%d,\"cores\":%d,"
           "\"rmt_resolution_hz\":%u,"
           "\"pins\":{\"sync\":1,\"tx0\":2,\"rx0\":4,\"isr\":5,"
           "\"task\":8,\"test\":9,\"tx1\":10,\"rx1\":11,"
           "\"error\":12,\"spare\":13}}\n",
           esp_get_idf_version(), (int)chip.model, chip.revision,
           chip.cores, RMT_RESOLUTION_HZ);

    rmt_channel_handle_t tx = NULL;
    rmt_channel_handle_t rx = NULL;
    rmt_encoder_handle_t encoder = NULL;
    create_channels(&tx, &rx, &encoder);

    const uint16_t boundaries[] = {59, 60, 61, 147, 148, 149, 200};
    for (size_t i = 0; i < sizeof(boundaries) / sizeof(boundaries[0]); ++i) {
        char id[24];
        snprintf(id, sizeof(id), "RMT-RX-%03u", (unsigned)(i + 1));
        esp_err_t err = run_rx_tx_case(tx, rx, encoder, id, boundaries[i]);
        printf("{\"event\":\"result\",\"id\":\"%s\",\"ok\":%s}\n",
               id, err == ESP_OK ? "true" : "false");
        vTaskDelay(pdMS_TO_TICKS(20));
    }

    ESP_ERROR_CHECK(rmt_disable(rx));
    ESP_ERROR_CHECK(rmt_disable(tx));
    ESP_ERROR_CHECK(rmt_del_channel(rx));
    ESP_ERROR_CHECK(rmt_del_channel(tx));
    ESP_ERROR_CHECK(rmt_del_encoder(encoder));

    printf("{\"event\":\"run_end\"}\n");
}
