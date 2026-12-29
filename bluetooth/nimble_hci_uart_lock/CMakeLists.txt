# NimBLE over BT_NIMBLE_TRANSPORT_UART (no controller on the chip): see nimble_hci_uart_lock.c
idf_component_register(SRCS "nimble_hci_uart_lock.c"
                       PRIV_REQUIRES bt freertos
                       WHOLE_ARCHIVE)
target_link_libraries(${COMPONENT_LIB} INTERFACE
    "-Wl,--wrap=ble_transport_to_ll_acl_impl"
    "-Wl,--wrap=ble_transport_to_ll_cmd_impl")
