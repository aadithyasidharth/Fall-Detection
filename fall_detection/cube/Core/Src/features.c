/* features.c - filtering-free time and frequency features for one window (Sidd).
 * The anti-alias low-pass filter runs inside the MPU6500 (see mpu6500.c).
 * Uses its own radix-2 FFT so there is no library dependency; the FFT can be
 * swapped for CMSIS-DSP arm_rfft_fast_f32 later if wanted. */
#include "fall_features.h"
#include <math.h>

#define PI_F 3.14159265358979f

const char *const FEATURE_NAMES[NUM_FEATURES] = {
    "sma", "acc_max", "acc_min", "acc_std", "jerk_max",
    "gyro_max", "fft_dom_freq", "fft_peak", "tilt_change", "post_std"
};

static void fft(float *re, float *im, int n)
{
    int j = 0;
    for (int i = 1; i < n; i++) {               /* bit-reversal permutation */
        int bit = n >> 1;
        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
        if (i < j) {
            float t = re[i]; re[i] = re[j]; re[j] = t;
            t = im[i]; im[i] = im[j]; im[j] = t;
        }
    }
    for (int len = 2; len <= n; len <<= 1) {
        float ang = -2.0f * PI_F / (float)len;
        float wr = cosf(ang), wi = sinf(ang);
        for (int i = 0; i < n; i += len) {
            float cr = 1.0f, ci = 0.0f;
            for (int k = 0; k < len / 2; k++) {
                int a = i + k, b = i + k + len / 2;
                float tr = re[b] * cr - im[b] * ci;
                float ti = re[b] * ci + im[b] * cr;
                re[b] = re[a] - tr; im[b] = im[a] - ti;
                re[a] += tr;        im[a] += ti;
                float ncr = cr * wr - ci * wi;
                ci = cr * wi + ci * wr;
                cr = ncr;
            }
        }
    }
}

static float std_range(const float *x, int from, int to)
{
    float m = 0.0f, v = 0.0f;
    int n = to - from;
    for (int i = from; i < to; i++) m += x[i];
    m /= (float)n;
    for (int i = from; i < to; i++) v += (x[i] - m) * (x[i] - m);
    return sqrtf(v / (float)n);
}

void features_extract(const sample_t *w, float *out)
{
    float mag[WINDOW_SIZE];
    float re[WINDOW_SIZE], im[WINDOW_SIZE];
    float sma = 0.0f, mean = 0.0f;
    float amax = -1e30f, amin = 1e30f, gmax = 0.0f, jmax = 0.0f;

    for (int i = 0; i < WINDOW_SIZE; i++) {
        const sample_t *s = &w[i];
        mag[i] = sqrtf(s->ax * s->ax + s->ay * s->ay + s->az * s->az);
        sma  += fabsf(s->ax) + fabsf(s->ay) + fabsf(s->az);
        mean += mag[i];
        if (mag[i] > amax) amax = mag[i];
        if (mag[i] < amin) amin = mag[i];
        float g = sqrtf(s->gx * s->gx + s->gy * s->gy + s->gz * s->gz);
        if (g > gmax) gmax = g;
        if (i > 0) {
            float j = fabsf(mag[i] - mag[i - 1]) * (float)FS_HZ;
            if (j > jmax) jmax = j;
        }
    }
    sma  /= (float)WINDOW_SIZE;
    mean /= (float)WINDOW_SIZE;
    float acc_std = std_range(mag, 0, WINDOW_SIZE);

    /* FFT of the mean-removed magnitude with a Hann window */
    for (int i = 0; i < WINDOW_SIZE; i++) {
        float hann = 0.5f - 0.5f * cosf(2.0f * PI_F * (float)i / (float)(WINDOW_SIZE - 1));
        re[i] = (mag[i] - mean) * hann;
        im[i] = 0.0f;
    }
    fft(re, im, WINDOW_SIZE);
    int kbest = 1;
    float pbest = 0.0f;
    for (int k = 1; k < WINDOW_SIZE / 2; k++) {
        float p = sqrtf(re[k] * re[k] + im[k] * im[k]);
        if (p > pbest) { pbest = p; kbest = k; }
    }
    float fft_freq = (float)kbest * (float)FS_HZ / (float)WINDOW_SIZE;
    float fft_peak = pbest / (float)WINDOW_SIZE;

    /* posture change: angle between mean acceleration vectors of first and last quarter */
    const int q = WINDOW_SIZE / 4;
    float v1[3] = {0, 0, 0}, v2[3] = {0, 0, 0};
    for (int i = 0; i < q; i++) {
        const sample_t *a = &w[i], *b = &w[WINDOW_SIZE - q + i];
        v1[0] += a->ax; v1[1] += a->ay; v1[2] += a->az;
        v2[0] += b->ax; v2[1] += b->ay; v2[2] += b->az;
    }
    float n1 = sqrtf(v1[0] * v1[0] + v1[1] * v1[1] + v1[2] * v1[2]);
    float n2 = sqrtf(v2[0] * v2[0] + v2[1] * v2[1] + v2[2] * v2[2]);
    float tilt = 0.0f;
    if (n1 > 1e-6f && n2 > 1e-6f) {
        float c = (v1[0] * v2[0] + v1[1] * v2[1] + v1[2] * v2[2]) / (n1 * n2);
        if (c > 1.0f) c = 1.0f;
        if (c < -1.0f) c = -1.0f;
        tilt = acosf(c) * 180.0f / PI_F;
    }

    out[0] = sma;
    out[1] = amax;
    out[2] = amin;
    out[3] = acc_std;
    out[4] = jmax;
    out[5] = gmax;
    out[6] = fft_freq;
    out[7] = fft_peak;
    out[8] = tilt;
    out[9] = std_range(mag, WINDOW_SIZE - q, WINDOW_SIZE);
}
