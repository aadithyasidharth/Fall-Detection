/* config.h - settings shared by the firmware AND the Python tools.
 * The Python tools parse this file, so keep the "#define NAME value" format. */
#ifndef CONFIG_H
#define CONFIG_H

#define FS_HZ             100      /* sample rate (Hz), set by TIM2 */
#define WINDOW_SIZE       128      /* samples per window (must be a power of 2, FFT) */
#define HOP_SIZE          64       /* new samples between two windows (50% overlap) */

#define ACCEL_LSB_PER_G   4096.0f  /* MPU6500 accel range +-8 g */
#define GYRO_LSB_PER_DPS  32.8f    /* MPU6500 gyro range +-1000 dps */

#define NUM_FEATURES      10       /* must match fall_model.h */

#define APP_MODE_LOG      0        /* 1 = stream raw samples over UART (data collection)
                                      0 = run the fall detector */

#define CONSOLE_USB       1        /* 1 = log/messages over the board's USB port (virtual COM port,
                                      no USB-UART adapter needed). 0 = USART2 + adapter (NOT usable on the Keil MCBSTM32F400:
                                      PA2/PA3 are wired to Ethernet / USB-HS, keep this at 1). */
#define UART_BAUD         460800   /* only used when CONSOLE_USB is 0 (same value in CubeMX) */
#define ALARM_COOLDOWN_MS 3000     /* ignore new detections this long after a cancel */
#define ALARM_BLINK_MS    250      /* LED/buzzer toggle period while alarming */
#define BUTTON_DEBOUNCE_MS 40
#define APP_DEBUG_WINDOWS 0        /* 1 = in detect mode, print one line per window: key features,
                                      model output and inference time in us (first tests on the board) */

#endif /* CONFIG_H */
