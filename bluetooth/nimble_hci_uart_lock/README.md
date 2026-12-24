# nimble_hci_uart_lock

An ESP-IDF component for a firmware's QEMU build that runs the NimBLE host over
`CONFIG_BT_NIMBLE_TRANSPORT_UART` to vbt's virtual controller (`../README.md`). It holds a
mutex across NimBLE's two UART-transport submission functions, so only one sender is in
the transport at a time. `check.py FIRMWARE.elf` reads the linked image and fails unless
every call into the transport goes through the lock.

Use: copy this folder into the project's `components/` (or add it to
`EXTRA_COMPONENT_DIRS`). No code changes. `firmware/meshcore-bare/build.sh` does this for
its emulator flavor only.

## The defect

Found in the `meshcore-bare` job of `firmware.yml`. Run
[51494947981](https://github.com/HelaFaye/qemu_esp32/actions/runs/51494947981), attempt 1
(`feat/exi-slave-writes` at `f2b67d3`), failed; attempt 2 on the same commit passed. node0
printed:

```
I (30998) ble_companion: BLE TX length=119 code=0x88 handle=16 rc=0
I (30998) NimBLE: GAP procedure initiated: stop advertising.
I (30998) NimBLE: GATT procedure initiated: notify;
assert failed: 0x403841d1 <cached disabled>:208 (<cached disabled>)
```

The backtrace, decoded against a local `build.sh` ELF whose segment sizes match CI's boot
log exactly (IROM 0x509c0, IRAM 0x10bbc):

```
__assert_func                 newlib/assert.c:80
ble_transport_to_ll_acl_impl  bt/host/nimble/nimble/nimble/transport/uart_ll/src/hci_uart.c:208
ble_hs_tx_data                ble_hs.c:762
ble_hs_hci_acl_tx_now / ble_hs_hci_acl_tx / ble_l2cap_tx / ble_att_tx / ble_att_clt_tx_notify
ble_gatts_notify_custom       ble_gattc.c:4616
ble_companion_flush_pending   (the firmware) ble_companion.c:438
_runtime_task                 (the firmware) runtime.c:256
```

`hci_uart.c:208` is the `assert(0)` taken when `os_memblock_get(&pool_tx_q)` returns NULL.
In ESP-IDF v5.4.1 (PlatformIO espressif32 6.11.0, framework-espidf 3.50401.0):

- `TX_Q_SIZE` is `MYNEWT_VAL(BLE_TRANSPORT_ACL_FROM_HS_COUNT) + 1`, and
  `port/include/esp_nimble_cfg.h` defines that count as `0` with no Kconfig option. So the
  pool has **one** entry, shared by HCI commands and ACL data.
- `ble_transport_to_ll_{cmd,acl}_impl()` take the entry, queue it, and call
  `hal_uart_start_tx()`, which drains the queue **in the calling task**
  (`porting/nimble/src/hal_uart.c`: `tx_char()` then `uart_tx_chars()` per byte). The entry
  is freed when its last byte has been pulled.
- NimBLE sends ACL data under `ble_hs_lock` (`ble_att_tx()`), and HCI commands under
  `ble_hs_hci_lock` (`ble_hs_hci_cmd_tx()`), two different locks. One task can be sending ACL
  data while another sends a command, and the second one finds the entry taken.
- When two drains do run together, their bytes can interleave in the H4 stream:
  `tx_char()` advances the head packet's cursor outside the queue's critical section.
  esp-nimble's own newer comment in `hal_uart_start_tx()` says draining must be single-threaded.

In meshcore-bare that happens when a phone connects while a response is queued (here the log
of a LoRa packet heard while no phone was connected, a 0x88 push). The firmware's
`mesh_runtime` task sends it within 10 ms of the connection, while the host task is busy
pairing: LE Rand, LE Long Term Key Request Reply, the resolving list, advertising off and
on, all HCI commands. node0's HCI trace in the failed run shows the notification
(`...001b1000 88...`), then `LE Set Advertising Enable(0)`, `LE Add Device To Resolving
List` and `LE Set Privacy Mode`. Then node0 sends nothing until the rebooted firmware's
`HCI_Reset`.

This is not a QEMU model or harness fault. The race is between two firmware tasks inside
ESP-IDF's transport, and real UART hardware has the same window. The phone's
`GATT timeout for ATT_READ_BY_GROUP_TYPE_REQUEST` is a consequence: node0 had aborted. The
released image is not affected: it uses the S3's own controller (VHCI), not this transport.

Still present upstream on 2026-12-24: ESP-IDF `master`'s `esp_nimble_cfg.h` still defines
`BLE_TRANSPORT_ACL_FROM_HS_COUNT` as 0, and esp-nimble `nimble-1.10.0-idf`'s `uart_ll/hci_uart.c`
still has `TX_Q_SIZE = ACL_FROM_HS_COUNT + 1` and drains in the caller.

### Evidence that the fix works (local, 2026-12-24)

QEMU built from this repository's series (`patches/espressif-qemu/build.sh`, BASE
`7411393a`, 0001–0050); firmware from `firmware/meshcore-bare/build.sh` (meshcore-bare
`21dce4ab`, PlatformIO espressif32 6.11.0, ESP-IDF 5.4.1).

| image | test | result |
|---|---|---|
| without the lock | `two_nodes.py`, 12 runs | 1 abort (run 7): `hci_uart.c:208`, the CI backtrace, on node1 |
| without the lock | `stress_hci.py`, 30 cycles, 6 runs | 6 aborts, at cycles 5–15: four at `:208` (ACL), two at `:180` (`ble_transport_to_ll_cmd_impl`: the host's LE Read Remote Version finding the slot taken by the notification) |
| with the lock | `stress_hci.py`, 30 cycles, 16 runs | 16 passes: 480 pairings, each with the 119-byte push sent during it |
| with the lock | `two_nodes.py`, 30 runs | 30 passes |
| with the lock | `check.py` | passes; on the image without the lock it reports `ble_hs_tx_data` and `ble_hs_hci_cmd_transport` calling the transport directly |

These runs show the abort is gone at local timing. They don't prove the race can never
happen: the stress test's hit rate depends on host timing. `check.py` is the deterministic
part.

## Report for espressif/esp-nimble (ESP-IDF's NimBLE port)

Not filed yet. Text ready to file:

> **NimBLE UART HCI transport (`uart_ll`) asserts at `hci_uart.c:208` when ACL data and an HCI command are sent from different tasks**
>
> ESP-IDF v5.4.1, also in `master` / esp-nimble `nimble-1.10.0-idf`. `CONFIG_BT_CONTROLLER_DISABLED=y`, `CONFIG_BT_NIMBLE_TRANSPORT_UART=y`.
>
> `nimble/transport/uart_ll/src/hci_uart.c` sizes its TX queue pool as `BLE_TRANSPORT_ACL_FROM_HS_COUNT + 1`, and `port/include/esp_nimble_cfg.h` fixes that count at 0 (no Kconfig option), so the pool has one entry for commands and ACL together. `ble_transport_to_ll_{cmd,acl}_impl()` take it and drain it in the calling task through `hal_uart_start_tx()`. The NimBLE host sends ACL under `ble_hs_lock` and commands under `ble_hs_hci_lock`. So `ble_gatts_notify_custom()` from an application task, while the host task issues a command (pairing's LE Rand / LTK Request Reply, resolving-list updates, advertising enable), finds the pool empty and hits `assert(0)` at line 208 (`ble_transport_to_ll_acl_impl`). Without asserts it would return `-ENOMEM`, and two concurrent drains can also interleave bytes, because `tx_char()` advances the head packet outside the critical section.
>
> Reproduction: a peripheral that calls `ble_gatts_notify_custom()` from its own task as soon as `BLE_GAP_EVENT_CONNECT` arrives, while the central pairs (legacy, MITM, bonding). Seen with NimBLE on an ESP32-S3 against a virtual controller over UART at 921600 baud. The window is microseconds wide, so it is intermittent.
>
> Suggested fix: serialize `ble_transport_to_ll_cmd_impl()` / `ble_transport_to_ll_acl_impl()` (a mutex across take and drain), or size the pool for the controller's ACL buffers plus one command and drain from a single task. Separately, `hal_uart_start_tx()` ignores `uart_tx_chars()`'s return value, so a byte is lost when the hardware FIFO is full. Newer esp-nimble writes through `uart_write_bytes()` only under `BLE_CHANNEL_SOUNDING`.
