#include <inttypes.h>
#include <stdio.h>
#include <string.h>

#include "esp_chip_info.h"
#include "esp_idf_version.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define LINE_CAP 128

static void print_help(void)
{
    puts("{\"event\":\"help\",\"commands\":[\"PING <token>\",\"STATS\",\"HELP\"]}");
}

void app_main(void)
{
    esp_chip_info_t chip;
    esp_chip_info(&chip);
    printf("{\"event\":\"run_start\",\"suite\":\"USB-001\","
           "\"transport\":\"usb-serial-jtag-console\",\"idf\":\"%s\","
           "\"chip_model\":%d,\"chip_revision\":%d}\n",
           esp_get_idf_version(), (int)chip.model, chip.revision);
    print_help();

    char line[LINE_CAP];
    uint32_t commands = 0;
    uint32_t malformed = 0;
    const int64_t start_us = esp_timer_get_time();

    while (fgets(line, sizeof(line), stdin) != NULL) {
        size_t n = strlen(line);
        while (n && (line[n - 1] == '\\n' || line[n - 1] == '\\r')) {
            line[--n] = '\\0';
        }
        if (n == 0) continue;
        commands++;

        if (strncmp(line, "PING ", 5) == 0 && line[5] != '\\0' &&
            strchr(line + 5, ' ') == NULL) {
            printf("{\"event\":\"pong\",\"token\":\"%s\","
                   "\"sequence\":%" PRIu32 "}\n", line + 5, commands);
        } else if (strcmp(line, "STATS") == 0) {
            printf("{\"event\":\"stats\",\"commands\":%" PRIu32
                   ",\"malformed\":%" PRIu32 ",\"uptime_us\":%" PRId64 "}\n",
                   commands, malformed, esp_timer_get_time() - start_us);
        } else if (strcmp(line, "HELP") == 0) {
            print_help();
        } else {
            malformed++;
            printf("{\"event\":\"error\",\"reason\":\"bad_command\","
                   "\"sequence\":%" PRIu32 "}\n", commands);
        }
        fflush(stdout);
    }

    printf("{\"event\":\"stdin_closed\",\"commands\":%" PRIu32
           ",\"malformed\":%" PRIu32 "}\n", commands, malformed);
    for (;;) vTaskDelay(portMAX_DELAY);
}
