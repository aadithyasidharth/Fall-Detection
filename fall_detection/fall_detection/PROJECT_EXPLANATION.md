# Wearable Fall Detection on an STM32F407: System Explanation

This document explains the whole fall detection system: the hardware pipeline, the signal processing, the machine learning model, how it was validated, how it fits in a small microcontroller, and what is still weak. Numbers come from the project's own results (`results/`, `MODEL_AND_DEPLOYMENT.md`, `README.md`). Where a number has not been measured on the real board, the text says so.

---

## 1. System Architecture and Hardware Pipeline

### 1.1 Overview

A wearable sensor measures body motion 100 times per second. A small classifier running on the microcontroller looks at the last 1.28 seconds of motion every 0.64 seconds and decides "fall" or "not a fall". On a fall, an LED and a buzzer alarm until the wearer presses a cancel button.

```
MPU6500 IMU --I2C1 (400 kHz, DMA)--> STM32F407 --> feature extraction --> Random Forest --> LED PH2 + buzzer PF7
                                         ^                                                       |
                              TIM2 @ 100 Hz trigger                        WAKEUP button PA0 <---+ (cancel)
                                         |
                              USB CDC virtual COM port (logging / debug)
```

### 1.2 The microcontroller and board

- **Board:** Keil MCBSTM32F400, with an STM32F407IGH (Arm Cortex-M4F, 168 MHz, hardware single-precision FPU, 1 MB flash, 192 KB RAM).
- **Clock:** 25 MHz crystal (HSE) multiplied by the PLL to 168 MHz. APB1 runs at 42 MHz (timers at 84 MHz) and the USB block gets 48 MHz.
- **Toolchain:** STM32CubeIDE with the HAL and `arm-none-eabi-gcc`, FPU set to FPv4-SP-D16 with the hard float ABI. Flashing needs an ST-LINK/V2, because the on-board ULINK-ME debugger works only with Keil uVision.

### 1.3 The sensor and the I2C link

- **Sensor:** MPU6500, a six-axis inertial measurement unit (3-axis accelerometer and 3-axis gyroscope). It is on a breakout board connected to I2C1 (PB8 = SCL, PB9 = SDA) at 400 kHz (Fast Mode).
- **Address 0x69, not 0x68.** The board already carries an L3G4200D gyroscope at 0x68 on the same bus. Tying the MPU6500's AD0 pin to 3.3 V moves it to 0x69 and avoids the clash. Other devices on this shared bus (codec, camera, EEPROM, touch controllers) use different addresses.
- **Configuration written at start-up:**
  - Reset, then wake the device with the PLL clock.
  - Internal sample-rate divider of 9, so the sensor itself produces 100 samples per second (1 kHz / (1 + 9)).
  - Built-in low-pass filters of about 41 Hz (gyro) and 44.8 Hz (accelerometer). These remove high-frequency noise and mean no software filter is needed.
  - Accelerometer range ±8 g (4096 counts per g) and gyroscope range ±1000 degrees per second (32.8 counts per dps).
- **Identity check:** the firmware reads the WHO_AM_I register and accepts the values 0x70, 0x71 or 0x73. If the sensor does not answer, or the ID is wrong, the LED fast-blinks and an error code is printed on the USB console, so wiring faults are visible immediately.
- **Pull-ups:** I2C needs pull-up resistors (about 4.7 kΩ). If the breakout board has none, add them.

### 1.4 Why TIM2 plus DMA gives deterministic 100 Hz sampling

Three mechanisms work together:

1. **The timer sets the pace, not the program.** TIM2 is configured from the 84 MHz timer clock with a prescaler of 8400 and a period of 100, giving exactly 100 interrupts per second (84 MHz / 8400 / 100). The interrupt fires at the same interval regardless of how busy the main loop is, so the samples are evenly spaced in time. Even spacing matters because the jerk and FFT features assume a fixed sample rate.
2. **The timer interrupt only starts a transfer.** It does not wait for the sensor. It asks the I2C peripheral to read 14 consecutive bytes (accelerometer, temperature and gyroscope registers in one burst) and returns immediately.
3. **DMA moves the bytes.** The DMA controller copies the bytes from the I2C peripheral into memory while the CPU does other work. A burst takes roughly 0.4 ms at 400 kHz, against a 10 ms sampling period, so the bus is idle most of the time. When the transfer completes, a short callback unpacks the bytes into six signed numbers and pushes them into an 8-slot queue.

The heavy mathematics (features and classification) runs in the main loop, not in an interrupt. If one window takes longer than expected, the queue (80 ms of samples) absorbs the delay, and a counter records any overrun so lost samples are detectable.

### 1.5 Outputs and the cancel button

- **LED (PH2) and buzzer (PF7):** when the classifier reports a fall and the system is idle and not in a cooldown, it enters an alarm state. Both outputs toggle every 250 ms. (The LED needs the LED_EN jumper J18 fitted on this board.)
- **WAKEUP button (PA0):** pressing it (with a 40 ms debounce) stops the alarm and starts a 3-second cooldown during which new detections are ignored. This prevents the same fall from re-triggering immediately. The button's idle level is read at start-up, so the button must not be held during reset.
- **USB virtual COM port:** used to record training data and, optionally, to print one debug line per window. The board's USART2 pins are not usable because they are routed to other peripherals.

---

## 2. Signal Processing and Sliding Window Design

### 2.1 The sliding window

The sensor produces a continuous stream, but a classifier needs a fixed-size snippet. The firmware keeps the most recent **128 samples (1.28 s)** and classifies them every **64 new samples (0.64 s)**, so consecutive windows overlap by 50 %.

Why these values:

- **Length 1.28 s.** A fall has a short sequence: a brief free-fall dip, an impact spike, then a settling period. About 1.3 s is long enough to hold the whole sequence together with a little context before and after, and short enough to keep the response quick.
- **128 is a power of two.** The FFT used for the frequency features is a radix-2 algorithm, which needs exactly that. At 100 Hz it gives a frequency resolution of 100 / 128 = 0.78 Hz.
- **Hop 0.64 s, 50 % overlap.** Overlap guarantees that an impact is never stranded at a window edge. If an impact sits at position `p` inside one window (0 to 127), it sits at `p ± 64` in the neighbouring window. At least one of the two always puts it in the middle part (positions 32 to 95), where the context before and after it is complete. A smaller hop would cost more computation without improving this guarantee.
- **Latency.** The worst-case delay between impact and alarm is about one hop plus processing time, roughly 0.7 s. Replaying the eight recorded falls on a PC gave 0.02 to 0.58 s.
- **Training labels.** A training window counts as "fall" if the impact (the sample with the largest acceleration magnitude in a fall recording) lies between positions 16 and 112. Windows with the impact at the very edge are ambiguous and are dropped. Every window from non-fall recordings is labelled "not fall".

### 2.2 Notation

For each sample *i* in the window, with accelerometer axes (ax, ay, az) in g and gyroscope axes (gx, gy, gz) in degrees per second:

```
m[i] = sqrt( ax[i]^2 + ay[i]^2 + az[i]^2 )          acceleration magnitude (g)
w[i] = sqrt( gx[i]^2 + gy[i]^2 + gz[i]^2 )          angular speed magnitude (dps)
N = 128 (window length),  Fs = 100 Hz
```

The magnitude `m` does not depend on how the sensor is oriented on the body, which is why it is the basis of most features. At rest it is about 1 g, because gravity is the only acceleration.

### 2.3 The ten features

**1. SMA (signal magnitude area), the overall activity level.**

```
SMA = (1/N) * sum over i of ( |ax[i]| + |ay[i]| + |az[i]| )
```

Intuition: it is a single number for how vigorous the motion was. Standing still gives a small, steady value; walking is moderate; a fall adds a large, brief contribution.

**2. acc_max, the strongest impact.**

```
acc_max = max over i of m[i]
```

Intuition: a fall ends in an impact with the ground, which produces the biggest acceleration in the window. All eight recorded falls peaked at 10.5 to 13.9 g.

**3. acc_min, the free-fall dip.**

```
acc_min = min over i of m[i]
```

Intuition: during free-fall the body and sensor accelerate together, so the sensor reads close to 0 g. A sudden dip below 1 g just before a spike is typical of a fall. Normal walking stays near 1 g.

**4. acc_std, the spread of the acceleration.**

```
acc_std = sqrt( (1/N) * sum over i of ( m[i] - mean(m) )^2 )
```

Intuition: a fall window contains both a dip and a spike, so the signal varies a lot. Standing still gives a tiny spread.

**5. jerk_max, the sharpest change.**

```
jerk_max = Fs * max over i of | m[i] - m[i-1] |        (units: g per second)
```

Intuition: jerk is the rate of change of acceleration. An impact stops the body in a few milliseconds, so the acceleration jumps abruptly. Sitting down, even forcefully, is cushioned by the chair and muscles, so the change is slower. The trees use thresholds of roughly 160 to 610 g/s on this feature.

**6. gyro_max, the fastest rotation.**

```
gyro_max = max over i of w[i]                          (units: degrees per second)
```

Intuition: a falling body usually tumbles or pitches rapidly. Trees use thresholds of roughly 215 to 965 dps.

**7 and 8. FFT dominant frequency and FFT peak, the rhythm of the motion.**

The magnitude signal is prepared and transformed:

```
x[i] = ( m[i] - mean(m) ) * h[i]          with the Hann window  h[i] = 0.5 - 0.5 * cos( 2*pi*i / (N-1) )
X[k] = sum over i of x[i] * exp( -j * 2*pi * k * i / N )          k = 0 ... N/2
k*   = argmax over k = 1..63 of |X[k]|
fft_dom_freq = k* * Fs / N               (Hz)
fft_peak     = |X[k*]| / N
```

- Removing the mean takes out the constant 1 g from gravity so it does not dominate.
- The Hann window tapers the ends of the snippet to zero. Without it, cutting the signal abruptly smears energy across many frequencies ("spectral leakage").
- The search starts at bin 1, skipping the DC bin.
- Intuition: walking is rhythmic, with energy concentrated at about 1 to 2 Hz (steps) and modest amplitude. A fall is an impulse, a single sharp event whose energy spreads across many frequencies with a large peak amplitude. The benchmark found FFT to be the strongest single feature group.

**9. tilt_change, the change in body posture.**

Let **a**₁ be the mean accelerometer vector over the first quarter of the window and **a**₂ the mean over the last quarter. Both are dominated by gravity when the body is not accelerating, so they point "down" in the sensor frame.

```
tilt_change = arccos( (a1 . a2) / ( |a1| * |a2| ) )          (degrees)
```

Intuition: if the wearer goes from upright to lying, gravity rotates relative to the sensor. A large angle suggests a change of posture. In this dataset it is a weak feature on its own (see section 3).

**10. post_std, how still the body is afterwards.**

```
post_std = standard deviation of m[i] over the last quarter of the window (i = 96 ... 127)
```

Intuition: after a fall the person often lies still for a moment, so the signal calms down. Walking continues to vary.

---

## 3. Why Machine Learning Over Simple Thresholds

### 3.1 The obvious approach and its two failure modes

The simplest detector is "alarm if acceleration magnitude exceeds T g". It has two problems that pull in opposite directions:

- **Raise T to avoid false alarms, and soft falls are missed.** A fall onto a bed, a mattress or against a wall is cushioned, so its peak acceleration is much lower than a fall on a hard floor. A threshold set above the hardest non-fall activity would then ignore these.
- **Lower T to catch soft falls, and ordinary activity triggers it.** In the recorded data, the hardest sit-down (`sit_sit2`) peaks at **4.27 g**. A threshold low enough to catch cushioned falls will be crossed by an aggressive sit-down, a jump or a heavy step.

### 3.1.1 An honest note about this dataset

On the eight recorded falls the problem is easy. Every real fall peaks at 10.5 to 13.9 g and the hardest non-fall peaks at 4.3 g, so a single peak threshold between them would score 8/8 with no false alarms on the recorded data (`MODEL_AND_DEPLOYMENT.md`). The threshold failure above appears when falls are softer than those recorded. That is why the project tests on synthetically softened falls (section 4), and it is the real reason for using a learned model: to keep working when the peak alone stops being a reliable signal. The conclusion should be stated as "thresholds are brittle once falls get softer", not "thresholds fail on the current recordings".

### 3.2 What the Random Forest adds

A fall is characterised by several properties appearing together, not by size alone:

| Property | Feature | Fall | Hard sit-down |
|---|---|---|---|
| Abruptness of the impact | jerk_max | very high | lower (cushioned) |
| Broadband impulse versus smooth motion | fft_dom_freq, fft_peak | spread spectrum, large peak | lower peak |
| Free-fall before impact | acc_min | dips well below 1 g | stays near 1 g |
| Rotation | gyro_max | often large | smaller |
| Calm afterwards | post_std | low | varies |

A forest can learn rules such as "moderate peak, but very high jerk and a strong impulse in the spectrum means fall", which no single threshold can express.

### 3.3 How the forest works

- **Decision tree.** At each node the algorithm chooses one feature *j* and a threshold *t*, sending samples with `feature_j <= t` left and the rest right. It picks the split that most reduces the **Gini impurity**:

  ```
  G(S) = 1 - sum over classes c of p_c^2
  gain = G(S) - (|S_left|/|S|) * G(S_left) - (|S_right|/|S|) * G(S_right)
  ```

  where `p_c` is the fraction of class *c* in set *S*. A pure set has G = 0 and a 50/50 set has G = 0.5. Growth stops at depth 6, or when a leaf would hold fewer than 2 samples, which limits overfitting.
- **Forest.** Ten trees are trained, each on a random resample of the training windows (bootstrap) and considering a random subset of features at each split. Because the trees differ, their individual errors partly cancel. The final decision is a majority vote: fall if more than 5 of 10 trees say fall.
- **Class weighting.** Falls are rare compared with non-fall windows, so each class is weighted by `n / (2 * n_c)`. Without this the model could score well by always answering "not a fall".

### 3.4 What the model still gets wrong

The deployed model does not fully separate the hardest sit-down. In leave-one-recording-out testing it produced three false-alarm windows. Two sit next to the real falls (they belong to the fall events themselves), and one comes from `sit_sit2`. After the 3-second cooldown this becomes one false-alarm event in about four minutes of non-fall data. Tilt, which sounds like a good posture cue, is the weakest single feature group (19 false alarms alone), because sitting down also changes posture. A "lying still after the fall" check was tested and rejected because two real falls ended only 24 to 38° tilted, while sit-downs reached 41 to 54°.

---

## 4. Soft-Fall Augmentation and Validation Results

### 4.1 The problem augmentation solves

All recorded falls were hard crashes onto a mat. A model trained only on them learns "huge impact means fall". When tested on weaker falls it caught only 0 to 3 of 8 at 60 % impact strength.

### 4.2 The augmentation formula

Each training fall is copied three times at reduced strength. Acceleration is split into a slow part (gravity and posture) and a fast part (the motion):

```
a_grav = moving average of a over about 0.5 s (50 samples)
a' = a_grav + k * ( a - a_grav )          with k = 0.35, 0.5, 0.7
gyro' = k * gyro
```

Why it preserves the physics:

- Gravity (about 1 g, pointing down) is kept untouched, so the sensor still reads 1 g at rest and the body orientation is unchanged. Scaling the raw signal by k would wrongly shrink gravity too and give an impossible 0.35 g at rest.
- Only the dynamic part (the impact, the free-fall dip and the shaking) is scaled. That matches what a softer landing does: less sudden deceleration, same gravity.
- The angular velocity is scaled by the same factor, since a gentler fall also rotates more slowly.

The augmentation applies to training data only. Test recordings are never touched, except in the separate stress test below.

### 4.3 Validation method: leave-one-recording-out (LORO)

There are 18 recordings. The model is trained on 17 and tested on the one left out, repeated 18 times, so the tested recording never contributes any window to training. This is stricter than splitting windows at random, because neighbouring windows of the same recording are nearly identical and a random split would leak information.

### 4.4 Results

| Test | Result |
|---|---|
| Real falls detected | **8 / 8** |
| Falls softened to 60 % of impact (k = 0.6) | **8 / 8** |
| Falls softened to 40 % of impact (k = 0.4) | **7 / 8** |
| Falls softened to 25 % of impact (k = 0.25) | 0 / 8 |
| False-alarm windows (real data) | 3 (two beside falls, one from `sit_sit2`) |
| False-alarm events after 3 s cooldown | 1 in about 4 min of non-fall data |

Augmentation matters: for the same 10-tree forest, softened-fall detection without augmentation was 1/8 at k = 0.6 and 0/8 at k = 0.4; with it, 8/8 and 7/8. The cost was three false-alarm windows instead of none. The model fails completely at 25 % strength, which marks the edge of what it can do. The soft-fall tests are synthetic, so they show robustness to weaker impacts but are not a substitute for real cushioned falls.

### 4.5 Sensor clipping at ±8 g

The accelerometer range is ±8 g **per axis**. The magnitude is the vector sum of the three axes, so it can exceed 8 g. If all three axes sit at the limit, the largest magnitude that can be reported is:

```
sqrt(8^2 + 8^2 + 8^2) = 13.86 g
```

The recorded falls reach exactly this ceiling (13.9 g), and seven of the eight clip on at least one axis.

**Why the model does not depend on the clipping.** The reason is visible in the trained trees: the highest `acc_max` threshold used by any tree is **4.67 g**, far below the 8 g clipping level, and no tree splits at or above 8 g. The trees decide using features that are unaffected by whether a spike is cut off (jerk, spectrum, gyro and others), so the same rules apply to an unclipped soft fall. The softened-fall tests, where peaks fall below the clipping level, also still pass at 60 % and 40 %.

This evidence is indirect. The only direct fix is to re-record with a ±16 g range, which has not been done.

---

## 5. Embedded Memory and Real-Time Execution Footprint

### 5.1 From a trained forest to firmware

The forest is trained in Python (scikit-learn) on a PC. A generator script then reads every tree and writes it as plain nested "if the feature is at most this threshold, go left, otherwise go right" statements in a single header file, one function per tree. A final function adds up the ten votes and reports fall if more than half say so.

Consequences:

- **No machine-learning library, no interpreter and no dynamic memory** on the microcontroller. The model is ordinary compiled code.
- The thresholds are constants inside the instructions, so the model costs flash but almost no RAM.
- The model has **168 nodes** in total, so it is tiny. A single decision tree of depth 5 (17 nodes) is available as an even smaller alternative.
- The feature code is compiled on the PC as well and called by the training scripts, so training and firmware compute features with the same code. A compile-time check ensures the feature count in the model matches the firmware. The project reports that the C prediction matches the Python model on all 502 windows.

### 5.2 Memory

| Resource | Amount | Note |
|---|---|---|
| Flash | about 2.8 KB | features plus model, Cortex-M4F, `-Os` |
| RAM, static | about 6.2 KB | two 128-sample buffers of six floats each, plus the sample queue and DMA buffer |
| RAM, stack | about 1.5 KB | temporary arrays during feature extraction |
| Console buffers | about 1 KB | separate from the above |

These figures are the project's own estimates. They were **not** re-measured with an ARM build because the development PC had no ARM toolchain. The STM32F407 has 1 MB of flash and 192 KB of RAM, so the system uses well under 1 % of either. The design would also fit a much smaller microcontroller.

### 5.3 Speed

A Cortex-M4F has a hardware single-precision FPU, so floating-point multiply, add and square root run in one to a few cycles, rather than the hundreds that software emulation needs. Each classification does roughly:

- one pass over 128 samples for the magnitude and simple features,
- one 128-point FFT, about `N * log2(N) = 896` butterfly operations,
- ten trees with at most six comparisons each.

At 168 MHz this should take of the order of hundreds of microseconds to under a millisecond, far less than the 640 ms between windows. This is an estimate: the on-board timing has never been measured. The firmware includes a debug mode that prints the cycle-counter time for each window, and that measurement should be added to the final report.

---

## 6. Limitations and Future Improvements

### 6.1 Current limitations

- **Very small dataset.** 18 recordings in total: 8 falls, 6 walking, 2 sit-downs and 2 still. Only about 4 minutes of non-fall data and probably one person.
- **Only two sit-down recordings,** and one of them (`sit_sit2`, 4.27 g) is the source of the remaining false alarm. The false-alarm rate on a larger variety of activities is unknown.
- **Missing activities:** jumps, stumbles, stamping, fast lying down, bending to pick up objects, and falls onto soft surfaces.
- **Sensor saturation.** The ±8 g range clips seven of the eight falls, and the magnitude reaches the 13.86 g ceiling. The model appears not to depend on it, but this is not proven.
- **Soft-fall robustness is only synthetic,** and it fails at 25 % strength.
- **Nothing has run on the board.** The hardware files (sensor, DMA, console, main loop) were only type-checked against a fake HAL. Flash, RAM and inference time are estimates, and the latency figures come from PC replay.
- **No posture confirmation,** because it separated falls from sit-downs poorly in this data.

### 6.2 Next steps for the final demo

1. **Bring up the hardware.** Build in CubeIDE, flash with ST-LINK, check the WHO_AM_I result, confirm a still sensor reads about 1 g, and compare the debug values with the PC values for the same motion.
2. **Measure the real footprint.** Run `arm-none-eabi-size` for flash and RAM, and record the per-window inference time from the cycle counter for the report.
3. **Record more data, in this order:** jumps (10 or more), hard sit-downs and stamping; softer falls onto a mattress or sliding down a wall; and the same activities from two or three other people so the model can be tested by leaving a person out.
4. **Retrain.** Name new files `<label>_<session>.csv` and rerun the training script. It regenerates the model header and the results file. Then recheck the PC pipeline test before flashing.
5. **Consider ±16 g.** It removes the clipping, but all falls must be re-recorded because the scale changes.
6. **Prepare the demo.** Set the firmware to detect mode, disable the debug printing, and rehearse the cancel-button behaviour and the 3-second cooldown. State the limitations of section 6.1 when presenting the results.
7. **Later extensions.** Wireless alert (Bluetooth or GSM), battery and low-power operation, and a wearable enclosure.
