/* console.h - text output to the PC: USB virtual COM port (default) or USART2. */
#ifndef CONSOLE_H
#define CONSOLE_H

#include <stdint.h>

void console_write(const char *s, uint16_t len);  /* queue text (never blocks; drops if the PC is not reading) */
void console_flush(void);                         /* call often from the main loop: sends the queued text */
void console_wait_ready(uint32_t timeout_ms);     /* wait (max timeout) until the PC has enumerated the USB port */

#endif /* CONSOLE_H */
