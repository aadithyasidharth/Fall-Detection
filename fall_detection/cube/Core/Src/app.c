/* app.c - main flow: sample -> detect -> alarm / cancel (all team members). */
#include "app.h"
#include "config.h"
#include "board.h"
#include "mpu6500.h"
#include "detector.h"
#include "console.h"
#include <stdio.h>
#include <string.h>

extern I2C_HandleTypeDef  hi2c1;     /* created by CubeMX */
extern TIM_HandleTypeDef  htim2;     /* 100 Hz timer */

typedef enum { ST_IDLE, ST_ALARM } state_t;
static state_t   state = ST_IDLE;
static uint32_t  last_toggle, cooldown_until;
static uint8_t   blink;
static uint32_t  btn_last_change;
static uint8_t   btn_down;           /* debounced: 1 = pressed */
static GPIO_PinState btn_idle;       /* pin level when released, read at start-up */

static void outputs(uint8_t on)
{
    HAL_GPIO_WritePin(LED_PORT, LED_PIN, on ? GPIO_PIN_SET : GPIO_PIN_RESET);
    HAL_GPIO_WritePin(BUZZER_PORT, BUZZER_PIN, on ? GPIO_PIN_SET : GPIO_PIN_RESET);
}

static void uart_msg(const char *s)              /* text to the PC (USB virtual COM port) */
{
    console_write(s, (uint16_t)strlen(s));
}

/* 100 Hz timer interrupt: start one sensor read (Loki). */
void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *htim)
{
    if (htim == &htim2) mpu6500_trigger();
}

#if APP_DEBUG_WINDOWS
static void cycle_counter_init(void)        /* Cortex-M4 DWT cycle counter, 1 tick = 1 CPU clock */
{
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CYCCNT = 0;
    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
}

static void print_window(int fall, uint32_t cycles)
{
    const float *f = detector_last_features();
    char m[96];
    uint32_t us = cycles / (SystemCoreClock / 1000000U);
    /* integers only: newlib-nano printf has no %f unless -u _printf_float is linked */
    int n = snprintf(m, sizeof m, "w%u acc_max=%d.%02d jerk=%d gyro=%d tilt=%d fall=%d t=%luus\r\n",
                     detector_windows_done(), (int)f[1], (int)(f[1] * 100) % 100, (int)f[4],
                     (int)f[5], (int)f[8], fall, (unsigned long)us);
    console_write(m, (uint16_t)n);
}
#endif

void app_init(void)
{
    outputs(0);
    btn_idle = HAL_GPIO_ReadPin(BUTTON_PORT, BUTTON_PIN);   /* released level (do not press at reset) */
    int rc = mpu6500_init(&hi2c1);
    if (rc != 0) {                                   /* fast blink = sensor problem */
        char m[40];
        snprintf(m, sizeof m, "MPU6500 init failed: %d\r\n", rc);
        console_wait_ready(2000);                    /* let the PC finish enumerating the USB port */
        uint32_t n = 0;
        for (;;) {
            HAL_GPIO_TogglePin(LED_PORT, LED_PIN);
            if ((n++ % 10) == 0) uart_msg(m);        /* repeat every second so a terminal opened later sees it */
            console_flush();
            HAL_Delay(100);
        }
    }
    detector_init();
#if APP_DEBUG_WINDOWS
    cycle_counter_init();
#endif
    HAL_TIM_Base_Start_IT(&htim2);
    console_wait_ready(2000);                        /* so the first message is not lost */
    uart_msg(APP_MODE_LOG ? "mode: log\r\n" : "mode: detect\r\n");
}

static uint8_t button_pressed_event(uint32_t now)
{
    uint8_t raw = (HAL_GPIO_ReadPin(BUTTON_PORT, BUTTON_PIN) != btn_idle);   /* 1 = pressed */
    if (raw != btn_down && now - btn_last_change > BUTTON_DEBOUNCE_MS) {
        btn_down = raw;
        btn_last_change = now;
        if (raw) return 1;                           /* pressed */
    }
    return 0;
}

void app_loop(void)
{
    uint32_t now = HAL_GetTick();
    raw_t r;

    while (mpu6500_pop(&r)) {
#if APP_MODE_LOG
        char line[48];
        int n = snprintf(line, sizeof line, "%d,%d,%d,%d,%d,%d\n",
                         r.v[0], r.v[1], r.v[2], r.v[3], r.v[4], r.v[5]);
        console_write(line, (uint16_t)n);
#else
        sample_t s;
        mpu6500_convert(&r, &s);
#if APP_DEBUG_WINDOWS
        unsigned wins = detector_windows_done();
        uint32_t c0 = DWT->CYCCNT;
        int fall = detector_push(&s);
        uint32_t cyc = DWT->CYCCNT - c0;
        if (detector_windows_done() != wins) print_window(fall, cyc);
#else
        int fall = detector_push(&s);
#endif
        if (fall && state == ST_IDLE && now >= cooldown_until) {
            state = ST_ALARM;
            last_toggle = now;
            blink = 1;
            outputs(1);
            uart_msg("FALL detected\r\n");
        }
#endif
    }

    if (state == ST_ALARM) {
        if (now - last_toggle >= ALARM_BLINK_MS) {
            last_toggle = now;
            blink ^= 1;
            outputs(blink);
        }
        if (button_pressed_event(now)) {             /* cancel */
            state = ST_IDLE;
            outputs(0);
            cooldown_until = now + ALARM_COOLDOWN_MS;
            uart_msg("alarm cancelled\r\n");
        }
    } else {
        (void)button_pressed_event(now);             /* keep the debounce state current */
    }

    console_flush();                                 /* send queued text over USB */
}
