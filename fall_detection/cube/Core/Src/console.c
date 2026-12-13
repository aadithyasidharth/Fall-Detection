/* console.c - text output to the PC.
 * CONSOLE_USB 1: USB CDC virtual COM port on the board's USB FS connector (no adapter).
 * CONSOLE_USB 0: USART2 at UART_BAUD (needs a 3.3 V USB-UART adapter). */
#include "console.h"
#include "config.h"
#include "main.h"
#include <string.h>

#if CONSOLE_USB

#include "usbd_cdc.h"
#include "usbd_cdc_if.h"
extern USBD_HandleTypeDef hUsbDeviceFS;      /* created by CubeMX (usb_device.c) */

#define BUF_SIZE 1024
static uint8_t  fill[BUF_SIZE];              /* text waiting to be sent */
static uint16_t fill_len;
static uint8_t  txb[BUF_SIZE];               /* copy being sent: must stay unchanged until USB is done */

void console_write(const char *s, uint16_t len)
{
    if ((uint32_t)fill_len + len > BUF_SIZE) return;   /* full: PC is not reading, drop */
    memcpy(&fill[fill_len], s, len);
    fill_len = (uint16_t)(fill_len + len);
}

void console_wait_ready(uint32_t timeout_ms)
{
    uint32_t t0 = HAL_GetTick();
    while (hUsbDeviceFS.dev_state != USBD_STATE_CONFIGURED && (HAL_GetTick() - t0) < timeout_ms) {
        HAL_Delay(5);                                /* USB enumeration runs in interrupts */
    }
}

void console_flush(void)
{
    if (fill_len == 0) return;
    if (hUsbDeviceFS.dev_state != USBD_STATE_CONFIGURED) {   /* no PC connected: discard */
        fill_len = 0;
        return;
    }
    USBD_CDC_HandleTypeDef *h = (USBD_CDC_HandleTypeDef *)hUsbDeviceFS.pClassData;
    if (h == NULL || h->TxState != 0) return;                /* previous transfer still running */
    memcpy(txb, fill, fill_len);
    if (CDC_Transmit_FS(txb, fill_len) == USBD_OK) fill_len = 0;
}

#else /* USART2 */

extern UART_HandleTypeDef huart2;

void console_write(const char *s, uint16_t len)
{
    HAL_UART_Transmit(&huart2, (uint8_t *)s, len, 50);
}

void console_flush(void) {}

void console_wait_ready(uint32_t timeout_ms) { (void)timeout_ms; }

#endif
