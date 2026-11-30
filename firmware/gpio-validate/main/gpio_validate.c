#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "driver/gpio.h"
#include "esp_attr.h"
#include "esp_chip_info.h"
#include "esp_err.h"
#include "esp_idf_version.h"
#include "esp_intr_alloc.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#define PIN_SYNC       GPIO_NUM_1
#define PIN_GPIO_TX    GPIO_NUM_2
#define PIN_GPIO_RX    GPIO_NUM_4
#define PIN_ISR_MARK   GPIO_NUM_5
#define PIN_TEST_MARK  GPIO_NUM_7
#define PIN_ERROR      GPIO_NUM_10

static volatile uint32_t edge_count;

static void IRAM_ATTR input_isr(void *arg)
{
    (void)arg;
    edge_count++;
}

static void emit_result(const char *id, bool pass, uint32_t expected_edges,
                        uint32_t observed_edges, int64_t elapsed_us)
{
    printf("{\"event\":\"result\",\"id\":\"%s\",\"pass\":%s,"
           "\"expected_edges\":%" PRIu32 ",\"observed_edges\":%" PRIu32
           ",\"elapsed_us\":%" PRId64 "}\n",
           id, pass ? "true" : "false", expected_edges, observed_edges,
           elapsed_us);
}

static esp_err_t configure_pins(void)
{
    gpio_config_t outputs = {
        .pin_bit_mask = (1ULL << PIN_SYNC) | (1ULL << PIN_GPIO_TX) |
                        (1ULL << PIN_ISR_MARK) | (1ULL << PIN_TEST_MARK) |
                        (1ULL << PIN_ERROR),
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    esp_err_t err = gpio_config(&outputs);
    if (err != ESP_OK) return err;

    gpio_config_t input = {
        .pin_bit_mask = 1ULL << PIN_GPIO_RX,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_ANYEDGE,
    };
    err = gpio_config(&input);
    if (err != ESP_OK) return err;

    gpio_set_level(PIN_SYNC, 0);
    gpio_set_level(PIN_GPIO_TX, 0);
    gpio_set_level(PIN_ISR_MARK, 0);
    gpio_set_level(PIN_TEST_MARK, 0);
    gpio_set_level(PIN_ERROR, 0);

    err = gpio_install_isr_service(ESP_INTR_FLAG_IRAM);
    if (err != ESP_OK && err != ESP_ERR_INVALID_STATE) return err;
    return gpio_isr_handler_add(PIN_GPIO_RX, input_isr, NULL);
}

static void pulse_case(const char *id, uint32_t width_us)
{
    edge_count = 0;
    gpio_set_level(PIN_TEST_MARK, 1);
    gpio_set_level(PIN_SYNC, 1);
    esp_rom_delay_us(5);
    gpio_set_level(PIN_SYNC, 0);

    const int64_t start = esp_timer_get_time();
    gpio_set_level(PIN_GPIO_TX, 1);
    esp_rom_delay_us(width_us);
    gpio_set_level(PIN_GPIO_TX, 0);
    const int64_t elapsed = esp_timer_get_time() - start;

    /* Allow the GPIO interrupt to be serviced before taking the count. */
    vTaskDelay(pdMS_TO_TICKS(2));
    const uint32_t observed = edge_count;
    const bool pass = observed == 2;
    if (!pass) gpio_set_level(PIN_ERROR, 1);
    emit_result(id, pass, 2, observed, elapsed);
    gpio_set_level(PIN_TEST_MARK, 0);
    vTaskDelay(pdMS_TO_TICKS(10));
}

void app_main(void)
{
    esp_chip_info_t chip;
    esp_chip_info(&chip);
    esp_err_t err = configure_pins();
    if (err != ESP_OK) {
        printf("{\"event\":\"fatal\",\"stage\":\"configure\",\"err\":%d}\n",
               (int)err);
        return;
    }

    printf("{\"event\":\"run_start\",\"schema\":1,"
           "\"test_suite\":\"GPIO-001\",\"board\":\"esp32-s3-supermini\","
           "\"idf\":\"%s\",\"chip_model\":%d,\"chip_revision\":%d,"
           "\"pins\":{\"sync\":1,\"tx\":2,\"rx\":4,"
           "\"isr_marker\":5,\"test_marker\":7,\"error\":10},"
           "\"loopback\":\"GPIO2-to-GPIO4\"}\n",
           esp_get_idf_version(), (int)chip.model, chip.revision);

    const uint32_t widths_us[] = {1, 10, 100, 1000};
    unsigned passed = 0;
    for (size_t i = 0; i < sizeof(widths_us) / sizeof(widths_us[0]); ++i) {
        char id[24];
        snprintf(id, sizeof(id), "GPIO-PULSE-%03u", (unsigned)(i + 1));
        pulse_case(id, widths_us[i]);
        if (edge_count == 2) passed++;
    }

    printf("{\"event\":\"run_end\",\"suite\":\"GPIO-001\","
           "\"passed\":%u,\"total\":%u,\"status\":%s}\n",
           passed, (unsigned)(sizeof(widths_us) / sizeof(widths_us[0])),
           passed == sizeof(widths_us) / sizeof(widths_us[0]) ? "\"pass\"" : "\"fail\"");
}
