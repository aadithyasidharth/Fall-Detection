/* Minimal fake of the CubeMX/HAL header, ONLY so make check-hal can type-check the
 * hardware files on a PC. The real HAL on the board replaces this. */
#ifndef STUB_MAIN_H
#define STUB_MAIN_H
#include <stdint.h>

typedef enum { HAL_OK = 0, HAL_ERROR, HAL_BUSY, HAL_TIMEOUT } HAL_StatusTypeDef;
typedef enum { GPIO_PIN_RESET = 0, GPIO_PIN_SET } GPIO_PinState;
typedef struct { int x; } I2C_HandleTypeDef, TIM_HandleTypeDef, UART_HandleTypeDef, GPIO_TypeDef;
#define I2C_MEMADD_SIZE_8BIT 1U
#define GPIOA ((GPIO_TypeDef *)1)
#define GPIOB ((GPIO_TypeDef *)2)
#define GPIOC ((GPIO_TypeDef *)3)
#define GPIOH ((GPIO_TypeDef *)8)
#define GPIOF ((GPIO_TypeDef *)6)
#define GPIO_PIN_0  ((uint16_t)0x0001)
#define GPIO_PIN_2  ((uint16_t)0x0004)
#define GPIO_PIN_5  ((uint16_t)0x0020)
#define GPIO_PIN_7  ((uint16_t)0x0080)
#define GPIO_PIN_13 ((uint16_t)0x2000)

HAL_StatusTypeDef HAL_I2C_Mem_Read(I2C_HandleTypeDef *, uint16_t, uint16_t, uint16_t, uint8_t *, uint16_t, uint32_t);
HAL_StatusTypeDef HAL_I2C_Mem_Write(I2C_HandleTypeDef *, uint16_t, uint16_t, uint16_t, uint8_t *, uint16_t, uint32_t);
HAL_StatusTypeDef HAL_I2C_Mem_Read_DMA(I2C_HandleTypeDef *, uint16_t, uint16_t, uint16_t, uint8_t *, uint16_t);
HAL_StatusTypeDef HAL_UART_Transmit(UART_HandleTypeDef *, uint8_t *, uint16_t, uint32_t);
HAL_StatusTypeDef HAL_TIM_Base_Start_IT(TIM_HandleTypeDef *);
void HAL_GPIO_WritePin(GPIO_TypeDef *, uint16_t, GPIO_PinState);
GPIO_PinState HAL_GPIO_ReadPin(GPIO_TypeDef *, uint16_t);
void HAL_GPIO_TogglePin(GPIO_TypeDef *, uint16_t);
void HAL_Delay(uint32_t);
uint32_t HAL_GetTick(void);
/* fake Cortex-M debug registers, used by APP_DEBUG_WINDOWS */
typedef struct { volatile uint32_t CTRL, CYCCNT; } DWT_Type;
typedef struct { volatile uint32_t DEMCR; } CoreDebug_Type;
extern DWT_Type *DWT; extern CoreDebug_Type *CoreDebug;
#define DWT_CTRL_CYCCNTENA_Msk 1U
#define CoreDebug_DEMCR_TRCENA_Msk (1U << 24)
extern uint32_t SystemCoreClock;
#endif
