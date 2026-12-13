/* detector.h - sliding window + features + ML model (Mukesh). No HAL. */
#ifndef DETECTOR_H
#define DETECTOR_H

#include "fall_features.h"

void detector_init(void);

/* Push one sample. Returns 1 when a completed window is classified as a fall. */
int detector_push(const sample_t *s);

unsigned detector_windows_done(void);          /* windows classified so far */
const float *detector_last_features(void);     /* features of the last window */

#endif /* DETECTOR_H */
