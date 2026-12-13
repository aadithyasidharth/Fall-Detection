/* board.h - pin map for the Keil MCBSTM32F400 (STM32F407IG).
 * Change the pins here if you use another board. */
#ifndef BOARD_H
#define BOARD_H

#include "main.h"            /* CubeMX-generated, pulls in the HAL */

#define LED_PORT      GPIOH  /* PH2  = on-board LED7 (confirmed in Arm AN307 and the schematic; it drives the LED through a
                                buffer, so jumper J18 LED_EN must be installed) */
#define LED_PIN       GPIO_PIN_2
#define BUZZER_PORT   GPIOF  /* PF7  = external active buzzer (+ to PF7, - to GND). Checked in the Keil schematic:
                                PF7 has no on-board device (PB0 is NOT free: it goes to the USB-HS PHY) */
#define BUZZER_PIN    GPIO_PIN_7
#define BUTTON_PORT   GPIOA  /* PA0  = on-board WAKEUP button (confirmed in Arm AN307).
                                The pressed level is detected automatically at start-up
                                (do not hold the button while the board resets). */
#define BUTTON_PIN    GPIO_PIN_0

#endif /* BOARD_H */
