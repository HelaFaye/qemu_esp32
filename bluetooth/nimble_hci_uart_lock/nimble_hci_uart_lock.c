/*
 * One sender at a time into ESP-IDF's NimBLE UART HCI transport.
 *
 * For a firmware's QEMU build with the NimBLE host on a UART to vbt's virtual controller
 * (BT_CONTROLLER_DISABLED, BT_NIMBLE_TRANSPORT_UART: ../README.md). That transport
 * (nimble/transport/uart_ll/src/hci_uart.c) has room for one outbound packet: TX_Q_SIZE is BLE_TRANSPORT_ACL_FROM_HS_COUNT + 1, and
 * esp_nimble_cfg.h fixes that count at 0. ble_transport_to_ll_{cmd,acl}_impl() take the
 * slot, then drain it in the caller's own task through hal_uart_start_tx(), and assert(0)
 * if the slot is taken. NimBLE serializes its HCI commands, but not ACL data against
 * them: ble_gatts_notify_custom() sends from whatever task calls it. So an application
 * task's notification that meets a host-task command (for example the resolving-list and
 * advertising commands of pairing) finds the slot taken, and the firmware aborts:
 *   assert failed: ... hci_uart.c:208  (ble_transport_to_ll_acl_impl)
 * (ESP-IDF v5.4.1, and still so in esp-nimble nimble-1.10.0-idf on 2026-12-24.)
 * Two drains running at once would also interleave their bytes in the H4 stream, since
 * tx_char() advances the head packet outside the queue's critical section.
 *
 * Holding a mutex across each submission keeps the slot free on entry (the drain is
 * synchronous, so the slot is released before the mutex) and keeps H4 packets whole.
 * The firmware's own code and NimBLE's checks are unchanged. Use: copy this folder into
 * the project's components/ (or EXTRA_COMPONENT_DIRS); check.py FIRMWARE.elf confirms the
 * wrap is linked.
 */
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

struct os_mbuf;

int __real_ble_transport_to_ll_acl_impl(struct os_mbuf *om);
int __real_ble_transport_to_ll_cmd_impl(void *buf);

static StaticSemaphore_t s_lock_buf;
static SemaphoreHandle_t s_lock;

/* Before app_main, so before nimble_port_init() can send anything */
__attribute__((constructor)) static void hci_uart_lock_init(void)
{
    s_lock = xSemaphoreCreateMutexStatic(&s_lock_buf);
    configASSERT(s_lock != NULL);
}

int __wrap_ble_transport_to_ll_acl_impl(struct os_mbuf *om)
{
    xSemaphoreTake(s_lock, portMAX_DELAY);
    int rc = __real_ble_transport_to_ll_acl_impl(om);
    xSemaphoreGive(s_lock);
    return rc;
}

int __wrap_ble_transport_to_ll_cmd_impl(void *buf)
{
    xSemaphoreTake(s_lock, portMAX_DELAY);
    int rc = __real_ble_transport_to_ll_cmd_impl(buf);
    xSemaphoreGive(s_lock);
    return rc;
}
