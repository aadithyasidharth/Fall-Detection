/* mpu6500.c - register setup (Ramesh) and timer + DMA sampling (Loki). */
#include "mpu6500.h"
#include "config.h"

#define MPU_ADDR        (0x69 << 1)   /* AD0 pin to 3V3 -> 0x69. On the Keil MCBSTM32F400 the on-board gyro L3G4200D
                                         already uses 0x68 on the same I2C bus, so AD0 must NOT be tied to GND there. */
#define REG_SMPLRT_DIV  0x19
#define REG_CONFIG      0x1A
#define REG_GYRO_CFG    0x1B
#define REG_ACCEL_CFG   0x1C
#define REG_ACCEL_CFG2  0x1D
#define REG_ACCEL_XOUT  0x3B
#define REG_PWR_MGMT_1  0x6B
#define REG_WHO_AM_I    0x75

#define RB_SIZE 8                      /* small queue between ISR and main loop */

static I2C_HandleTypeDef *s_i2c;
static uint8_t dma_buf[14];            /* accel(6) temp(2) gyro(6), big-endian */
static raw_t rb[RB_SIZE];
static volatile uint8_t rb_head, rb_tail;
static volatile uint32_t overruns;

static int wr(uint8_t reg, uint8_t val)
{
    return HAL_I2C_Mem_Write(s_i2c, MPU_ADDR, reg, I2C_MEMADD_SIZE_8BIT, &val, 1, 100) == HAL_OK ? 0 : -1;
}

int mpu6500_init(I2C_HandleTypeDef *hi2c)
{
    uint8_t id = 0;
    s_i2c = hi2c;
    if (HAL_I2C_Mem_Read(s_i2c, MPU_ADDR, REG_WHO_AM_I, I2C_MEMADD_SIZE_8BIT, &id, 1, 100) != HAL_OK)
        return -1;                                   /* no answer: check wiring */
    if (id != 0x70 && id != 0x71 && id != 0x73)      /* 6500 / 9250 / 9255 */
        return -2;

    if (wr(REG_PWR_MGMT_1, 0x80)) return -3;         /* reset */
    HAL_Delay(100);
    if (wr(REG_PWR_MGMT_1, 0x01)) return -3;         /* wake up, gyro PLL clock */
    HAL_Delay(10);
    if (wr(REG_SMPLRT_DIV, 9)) return -3;            /* 1 kHz / (1+9) = 100 Hz internal rate */
    if (wr(REG_CONFIG, 0x03)) return -3;             /* gyro low-pass 41 Hz (anti-aliasing) */
    if (wr(REG_ACCEL_CFG2, 0x03)) return -3;         /* accel low-pass 44.8 Hz */
    if (wr(REG_GYRO_CFG, 0x10)) return -3;           /* +-1000 dps */
    if (wr(REG_ACCEL_CFG, 0x10)) return -3;          /* +-8 g */
    return 0;
}

void mpu6500_trigger(void)
{
    if (HAL_I2C_Mem_Read_DMA(s_i2c, MPU_ADDR, REG_ACCEL_XOUT, I2C_MEMADD_SIZE_8BIT,
                             dma_buf, sizeof dma_buf) != HAL_OK)
        overruns++;
}

/* HAL calls this when the DMA transfer has finished (interrupt context). */
void HAL_I2C_MemRxCpltCallback(I2C_HandleTypeDef *hi2c)
{
    if (hi2c != s_i2c) return;
    uint8_t next = (uint8_t)((rb_head + 1) % RB_SIZE);
    if (next == rb_tail) { overruns++; return; }     /* queue full */
    raw_t *r = &rb[rb_head];
    r->v[0] = (int16_t)((dma_buf[0]  << 8) | dma_buf[1]);
    r->v[1] = (int16_t)((dma_buf[2]  << 8) | dma_buf[3]);
    r->v[2] = (int16_t)((dma_buf[4]  << 8) | dma_buf[5]);
    r->v[3] = (int16_t)((dma_buf[8]  << 8) | dma_buf[9]);    /* skip temperature */
    r->v[4] = (int16_t)((dma_buf[10] << 8) | dma_buf[11]);
    r->v[5] = (int16_t)((dma_buf[12] << 8) | dma_buf[13]);
    rb_head = next;
}

void HAL_I2C_ErrorCallback(I2C_HandleTypeDef *hi2c)
{
    if (hi2c == s_i2c) overruns++;                   /* HAL resets the bus state itself */
}

int mpu6500_pop(raw_t *out)
{
    if (rb_tail == rb_head) return 0;
    *out = rb[rb_tail];
    rb_tail = (uint8_t)((rb_tail + 1) % RB_SIZE);
    return 1;
}

void mpu6500_convert(const raw_t *r, sample_t *s)
{
    s->ax = (float)r->v[0] / ACCEL_LSB_PER_G;
    s->ay = (float)r->v[1] / ACCEL_LSB_PER_G;
    s->az = (float)r->v[2] / ACCEL_LSB_PER_G;
    s->gx = (float)r->v[3] / GYRO_LSB_PER_DPS;
    s->gy = (float)r->v[4] / GYRO_LSB_PER_DPS;
    s->gz = (float)r->v[5] / GYRO_LSB_PER_DPS;
}

uint32_t mpu6500_overruns(void) { return overruns; }
