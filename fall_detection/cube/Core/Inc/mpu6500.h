/* mpu6500.h - sensor driver + timed DMA sampling (Ramesh, Loki). */
#ifndef MPU6500_H
#define MPU6500_H

#include <stdint.h>
#include "board.h"
#include "fall_features.h"

typedef struct { int16_t v[6]; } raw_t;   /* ax ay az gx gy gz, raw counts */

/* Configure the sensor (100 Hz, +-8 g, +-1000 dps, low-pass on). 0 = ok. */
int  mpu6500_init(I2C_HandleTypeDef *hi2c);

/* Call from the 100 Hz timer interrupt: starts a non-blocking DMA read. */
void mpu6500_trigger(void);

/* Main loop: get the next finished raw sample. Returns 1 if one was available. */
int  mpu6500_pop(raw_t *out);

/* Raw counts -> g and dps. */
void mpu6500_convert(const raw_t *r, sample_t *s);

uint32_t mpu6500_overruns(void);   /* samples lost because a read was still busy */

#endif /* MPU6500_H */
