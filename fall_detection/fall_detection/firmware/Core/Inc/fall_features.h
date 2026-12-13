/* fall_features.h - feature extraction on one window (Sidd).  No HAL, runs on a PC too. */
#ifndef FALL_FEATURES_H
#define FALL_FEATURES_H

#include "config.h"

/* One calibrated sample. Must stay 6 packed floats (Python reads it via ctypes). */
typedef struct {
    float ax, ay, az;   /* g   */
    float gx, gy, gz;   /* dps */
} sample_t;

/* Order of the features. fall_model.h uses the same order. */
extern const char *const FEATURE_NAMES[NUM_FEATURES];

/* w: WINDOW_SIZE samples, oldest first. out: NUM_FEATURES floats.
 *  0 sma          mean(|ax|+|ay|+|az|)                         g
 *  1 acc_max      max acceleration magnitude                    g
 *  2 acc_min      min acceleration magnitude (free-fall dip)    g
 *  3 acc_std      std of acceleration magnitude                 g
 *  4 jerk_max     max |change of magnitude| per second          g/s
 *  5 gyro_max     max rotation rate magnitude                   dps
 *  6 fft_dom_freq dominant frequency of acceleration magnitude  Hz
 *  7 fft_peak     amplitude at that frequency                   g
 *  8 tilt_change  angle between first and last quarter of the
 *                 window (posture change, any sensor mounting)  deg
 *  9 post_std     std of magnitude in last quarter (lying still) g */
void features_extract(const sample_t *w, float *out);

#endif /* FALL_FEATURES_H */
