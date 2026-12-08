/*
 * GPIO validation for the ESP32-S3 SuperMini: known waveforms on header pins, for a real
 * logic analyzer (PulseView) and the emulator's (la/) to capture and compare. See
 * firmware/gpio-validate/README.md for the channel map and the procedure.
 *
 * Every pass, once a second: before each segment a sync pulse on GPIO1 (D0): 5 us high,
 * then 20 us low. Segments, on D1-D9 (GPIO2-10):
 *   1 delays     GPIO2: high/low 1, 10, 100, 1000 us (esp_rom_delay_us: the CPU's
 *                cycle counter)
 *   2 burst      GPIO3: 16 toggles as fast as the CPU writes W1TS/W1TC
 *   3 interrupt  GPIO4 output, read back as an input with an any-edge interrupt (no
 *                jumper: the pad's input sees its own output); the handler copies the
 *                level to GPIO5. 4 pulses, 100 us high and low
 *   4 ledc       GPIO6: 10 kHz 25 % for 1 ms, 100 kHz 50 % for 200 us, 1 kHz 50 % for 3 ms
 *   5 rmt        GPIO7: a WS2812 frame, 0x12 0x34 0x56 (T0H 0.4, T1H 0.8 us, 1.3 us bits)
 *   6 uart       GPIO8: UART1 TX "U\x55Hi" at 115200, then at 1000000 baud
 *   7 spi        SPI2 mode 0, SCLK GPIO9, MOSI GPIO10, CS GPIO8: 0xA5 0x3C at 1 MHz,
 *                then at 4 MHz
 *   8 i2c        I2C0 SCL GPIO9, SDA GPIO10, internal pull-ups (add 4.7k to 3V3 on the
 *                board): a write of 0x00 0x11 to 0x50 at 100 kHz, then at 400 kHz (no
 *                device: the address is NACKed)
 *   9 pulls      GPIO2 input: pull-up 100 us, pull-down 100 us; GPIO3 open drain with
 *                pull-up: low 50 us, released 50 us, twice
 */
#include <stdio.h>
#include "esp_attr.h"
#include "esp_rom_sys.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "driver/gpio.h"
#include "driver/ledc.h"
#include "driver/uart.h"
#include "driver/spi_master.h"
#include "driver/i2c_master.h"
#include "driver/rmt_tx.h"
#include "soc/gpio_reg.h"

#define SYNC   1

static void sync_pulse(void)
{
    gpio_set_level(SYNC, 1);
    esp_rom_delay_us(5);
    gpio_set_level(SYNC, 0);
    esp_rom_delay_us(20);
}

static void out(int pin, int level)
{
    gpio_reset_pin(pin);
    gpio_set_direction(pin, GPIO_MODE_OUTPUT);
    gpio_set_level(pin, level);
}

static void seg_delays(void)
{
    static const uint32_t us[] = { 1, 10, 100, 1000 };
    for (int i = 0; i < 4; i++) {
        gpio_set_level(2, 1);
        esp_rom_delay_us(us[i]);
        gpio_set_level(2, 0);
        esp_rom_delay_us(us[i]);
    }
}

static void IRAM_ATTR seg_burst(void)
{
    for (int i = 0; i < 16; i++) {
        REG_WRITE(GPIO_OUT_W1TS_REG, BIT(3));
        REG_WRITE(GPIO_OUT_W1TC_REG, BIT(3));
    }
}

static void IRAM_ATTR on_edge(void *arg)
{
    if (REG_READ(GPIO_IN_REG) & BIT(4)) {
        REG_WRITE(GPIO_OUT_W1TS_REG, BIT(5));
    } else {
        REG_WRITE(GPIO_OUT_W1TC_REG, BIT(5));
    }
}

static void seg_interrupt(void)
{
    gpio_config_t c = {
        .pin_bit_mask = BIT64(4), .mode = GPIO_MODE_INPUT_OUTPUT, .intr_type = GPIO_INTR_ANYEDGE,
    };
    gpio_config(&c);
    gpio_set_level(4, 0);
    gpio_isr_handler_add(4, on_edge, NULL);
    for (int i = 0; i < 4; i++) {
        gpio_set_level(4, 1);
        esp_rom_delay_us(100);
        gpio_set_level(4, 0);
        esp_rom_delay_us(100);
    }
    gpio_isr_handler_remove(4);
    gpio_set_intr_type(4, GPIO_INTR_DISABLE);
}

static void ledc_run(uint32_t hz, uint32_t duty_of_1024, uint32_t us)
{
    const bool fast = hz > 50000;
    ledc_timer_config_t t = {
        .speed_mode = LEDC_LOW_SPEED_MODE, .timer_num = LEDC_TIMER_0,
        .duty_resolution = fast ? LEDC_TIMER_8_BIT : LEDC_TIMER_10_BIT,
        .freq_hz = hz, .clk_cfg = LEDC_AUTO_CLK,
    };
    ledc_timer_config(&t);
    ledc_channel_config_t ch = {
        .gpio_num = 6, .speed_mode = LEDC_LOW_SPEED_MODE, .channel = LEDC_CHANNEL_0,
        .timer_sel = LEDC_TIMER_0, .duty = fast ? duty_of_1024 / 4 : duty_of_1024,
    };
    ledc_channel_config(&ch);
    esp_rom_delay_us(us);
    ledc_stop(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0, 0);
}

static void seg_ledc(void)
{
    ledc_run(10000, 256, 1000);
    ledc_run(100000, 512, 200);
    ledc_run(1000, 512, 3000);
    out(6, 0);
}

static void seg_rmt(void)
{
    rmt_channel_handle_t ch = NULL;
    rmt_tx_channel_config_t cfg = {
        .gpio_num = 7, .clk_src = RMT_CLK_SRC_DEFAULT, .resolution_hz = 10000000,
        .mem_block_symbols = 48, .trans_queue_depth = 1,
    };
    rmt_new_tx_channel(&cfg, &ch);
    rmt_encoder_handle_t enc = NULL;
    rmt_bytes_encoder_config_t e = {
        .bit0 = { .level0 = 1, .duration0 = 4, .level1 = 0, .duration1 = 9 },
        .bit1 = { .level0 = 1, .duration0 = 8, .level1 = 0, .duration1 = 5 },
        .flags.msb_first = 1,
    };
    rmt_new_bytes_encoder(&e, &enc);
    rmt_enable(ch);
    static const uint8_t grb[3] = { 0x12, 0x34, 0x56 };
    rmt_transmit_config_t tx = { .loop_count = 0 };
    rmt_transmit(ch, enc, grb, sizeof grb, &tx);
    rmt_tx_wait_all_done(ch, 100);
    rmt_disable(ch);
    rmt_del_channel(ch);
    rmt_del_encoder(enc);
    out(7, 0);
}

static void seg_uart(void)
{
    uart_config_t c = {
        .baud_rate = 115200, .data_bits = UART_DATA_8_BITS, .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1, .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    };
    uart_driver_install(UART_NUM_1, 256, 256, 0, NULL, 0);
    uart_param_config(UART_NUM_1, &c);
    uart_set_pin(UART_NUM_1, 8, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE);
    static const char msg[] = "U\x55Hi";
    uart_write_bytes(UART_NUM_1, msg, 4);
    uart_wait_tx_done(UART_NUM_1, 100);
    esp_rom_delay_us(100);
    uart_set_baudrate(UART_NUM_1, 1000000);
    uart_write_bytes(UART_NUM_1, msg, 4);
    uart_wait_tx_done(UART_NUM_1, 100);
    uart_driver_delete(UART_NUM_1);
    out(8, 1);
}

static void seg_spi(void)
{
    spi_bus_config_t bus = {
        .mosi_io_num = 10, .miso_io_num = -1, .sclk_io_num = 9,
        .quadwp_io_num = -1, .quadhd_io_num = -1,
    };
    spi_bus_initialize(SPI2_HOST, &bus, SPI_DMA_DISABLED);
    static const uint32_t hz[2] = { 1000000, 4000000 };
    for (int i = 0; i < 2; i++) {
        spi_device_handle_t dev;
        spi_device_interface_config_t d = {
            .clock_speed_hz = hz[i], .mode = 0, .spics_io_num = 8, .queue_size = 1,
        };
        spi_bus_add_device(SPI2_HOST, &d, &dev);
        static const uint8_t bytes[2] = { 0xA5, 0x3C };
        spi_transaction_t t = { .length = 16, .tx_buffer = bytes };
        spi_device_polling_transmit(dev, &t);
        spi_bus_remove_device(dev);
        esp_rom_delay_us(50);
    }
    spi_bus_free(SPI2_HOST);
    out(8, 0);
    out(9, 0);
    out(10, 0);
}

static void seg_i2c(void)
{
    i2c_master_bus_config_t b = {
        .i2c_port = 0, .sda_io_num = 10, .scl_io_num = 9,
        .clk_source = I2C_CLK_SRC_DEFAULT, .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = 1,
    };
    i2c_master_bus_handle_t bus;
    i2c_new_master_bus(&b, &bus);
    static const uint32_t hz[2] = { 100000, 400000 };
    for (int i = 0; i < 2; i++) {
        i2c_device_config_t d = {
            .dev_addr_length = I2C_ADDR_BIT_LEN_7, .device_address = 0x50, .scl_speed_hz = hz[i],
        };
        i2c_master_dev_handle_t dev;
        i2c_master_bus_add_device(bus, &d, &dev);
        static const uint8_t w[2] = { 0x00, 0x11 };
        i2c_master_transmit(dev, w, sizeof w, 10);      /* NACKed: no device */
        i2c_master_bus_rm_device(dev);
        esp_rom_delay_us(100);
    }
    i2c_del_master_bus(bus);
    out(9, 0);
    out(10, 0);
}

static void seg_pulls(void)
{
    gpio_reset_pin(2);
    gpio_set_direction(2, GPIO_MODE_INPUT);
    gpio_set_pull_mode(2, GPIO_PULLUP_ONLY);
    esp_rom_delay_us(100);
    gpio_set_pull_mode(2, GPIO_PULLDOWN_ONLY);
    esp_rom_delay_us(100);
    gpio_set_pull_mode(2, GPIO_FLOATING);
    out(2, 0);

    gpio_reset_pin(3);
    gpio_set_direction(3, GPIO_MODE_OUTPUT_OD);
    gpio_set_pull_mode(3, GPIO_PULLUP_ONLY);
    for (int i = 0; i < 2; i++) {
        gpio_set_level(3, 0);
        esp_rom_delay_us(50);
        gpio_set_level(3, 1);
        esp_rom_delay_us(50);
    }
    out(3, 0);
}

/* The wiring the README gives: analyzer channel Dn on GPIO n + 1 */
static void print_pin_map(void)
{
    static const char *const carries[10] = {
        "sync pulse before each segment",
        "1 delays; 9 pull-up, pull-down",
        "2 toggle burst; 9 open drain",
        "3 interrupt source (reads its own output)",
        "3 the interrupt handler's copy of GPIO4",
        "4 LEDC",
        "5 RMT WS2812",
        "6 UART1 TX; 7 SPI CS",
        "7 SPI SCLK; 8 I2C SCL",
        "8 SPI MOSI; 8 I2C SDA",
    };
    printf("gpio-validate: pin map (analyzer channel = firmware GPIO: segments)\n");
    for (int d = 0; d < 10; d++) {
        printf("gpio-validate:   D%d = GPIO%d: %s\n", d, d + 1, carries[d]);
    }
}

void app_main(void)
{
    print_pin_map();
    for (int p = 1; p <= 10; p++) {
        out(p, 0);
    }
    gpio_install_isr_service(ESP_INTR_FLAG_IRAM);
    void (*const seg[])(void) = { seg_delays, seg_burst, seg_interrupt, seg_ledc, seg_rmt,
                                  seg_uart, seg_spi, seg_i2c, seg_pulls };
    for (unsigned pass = 0;; pass++) {
        printf("gpio-validate: pass %u\n", pass);
        for (unsigned s = 0; s < sizeof seg / sizeof seg[0]; s++) {
            sync_pulse();
            seg[s]();
            esp_rom_delay_us(200);
        }
        printf("gpio-validate: pass %u done\n", pass);
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}
