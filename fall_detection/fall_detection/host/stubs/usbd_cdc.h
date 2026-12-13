/* fake USB device header, ONLY for make check-hal */
#ifndef STUB_USBD_CDC_H
#define STUB_USBD_CDC_H
#include <stdint.h>
#define USBD_STATE_CONFIGURED 3U
typedef struct { uint8_t dev_state; void *pClassData; } USBD_HandleTypeDef;
typedef struct { volatile uint32_t TxState; } USBD_CDC_HandleTypeDef;
#endif
