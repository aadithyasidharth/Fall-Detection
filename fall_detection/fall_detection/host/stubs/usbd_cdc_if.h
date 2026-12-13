/* fake USB CDC interface header, ONLY for make check-hal */
#ifndef STUB_USBD_CDC_IF_H
#define STUB_USBD_CDC_IF_H
#include <stdint.h>
#include "usbd_cdc.h"
#define USBD_OK 0
#define USBD_BUSY 1
uint8_t CDC_Transmit_FS(uint8_t *Buf, uint16_t Len);
#endif
