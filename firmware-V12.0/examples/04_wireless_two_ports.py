# Both radio links must already be configured at the selected baudrate.
from smartcar import WIRELESS_UART
import time

links = []
try:
    for uart_id in (3, 7):
        links.append(WIRELESS_UART(460800, uart=uart_id))
    buf = bytearray(64)
    links[0].send_str("UART3 ready\r\n")
    links[1].send_str("UART7 ready\r\n")
    start = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), start) < 10000:
        for link in links:
            n = link.receive_bytearray(buf, len(buf))
            if n:
                print("UART", link.uart(), "RX", bytes(buf[:n]))
        time.sleep_ms(10)
finally:
    for link in links:
        link.deinit()
