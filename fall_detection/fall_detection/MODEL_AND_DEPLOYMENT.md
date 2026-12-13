# Model, benchmark and deployment (real data, 25 Nov 2026)

## 1. What was trained

**Deployed model: random forest, 10 trees, max depth 6, on the 10 features in `features.c`,
trained with soft-fall augmentation.** Exported as plain C in `firmware/Core/Inc/fall_model.h`
(168 tree nodes, majority vote). No library or runtime is needed on the STM32.

Data: 18 recordings from `data/raw/` (8 falls, 2 sit, 2 still, 6 walking, about 4 minutes of
non-fall activity). Sampling 100 Hz, window 128 samples (1.28 s), hop 64.

Evaluation is **leave-one-recording-out**: train on 17 recordings, test on the 18th, repeat 18 times.
No window of the tested recording is ever in training.

| Result (held-out, real data) | Value |
|---|---|
| Falls detected | 8 / 8 |
| False alarms (event level, firmware replay with 3 s cooldown) | 1 in ~4 min of non-fall data (a hard sit-down, 4.3 g peak) |
| Softened falls caught (synthetic, 60% / 40% / 25% of impact) | 8/8, 7/8, 0/8 |
| Flash (features + model, Cortex-M4F, -Os) | ~2.8 KB |
| RAM | ~6.2 KB static + ~1.5 KB stack |

## 2. Feature benchmark (SMA, jerk, FFT, tilt)

Run: `python3 tools/benchmark.py` (figure: `results/benchmark/benchmark.png`, tables: `results/benchmark/*.csv`).

Findings:

- **Your recorded falls are very easy to separate.** All 8 peak at 10-14 g; the strongest non-fall
  (a hard sit-down) peaks at 4.3 g. Peak acceleration alone, or a single threshold, scores 8/8 with no
  false alarms. So on this data the feature groups mostly differ in how many false alarms they add.
- Single groups: **FFT** is the strongest alone (AP 0.98, 1 FA), then jerk and SMA. **Tilt alone is
  the worst** (19 false alarms): sitting down also changes posture.
- Pairs/triples containing FFT plus SMA or jerk reach AP 1.0 with 0-1 false alarms.
- Ablation of the firmware set: removing FFT or tilt costs one fall; removing SMA, jerk or gyro changes nothing
  on this data.
- **Posture confirmation does not work here:** two real falls ended only 24-38° tilted, while sit-downs
  reached 41-54°. A "lying after the fall" check would miss real falls, so it is not used.
- Raw-signal MLP (no features) caught only 4/8: not enough data for learning features from scratch.
  Hand-made features are the right choice for this dataset size.

**Why augmentation:** without it every model learned "huge impact = fall" and caught only 0-3 of 8 falls
at 60% impact. A fall onto a bed or a slide down a wall is softer than your crash-mat falls. Adding
attenuated copies of the training falls (35/50/70% of impact) fixed that at the cost of one false alarm.

Honest limits to state in the report: one person (probably), 8 falls, no jumps, no stumbles, no fast
lying-down. The numbers will drop when those are tested. Also, the accelerometer saturates at ±8 g during
falls (all three axes clip at 13.9 g magnitude); ±16 g would avoid this but needs re-collection.

## 3. Retraining

```
python3 tools/train_final.py --raw data/raw --header firmware/Core/Inc/fall_model.h
```
This compares candidates, then trains the chosen model on all data and overwrites `fall_model.h` and
`results/results.json`. Pick another model with `--final "Decision tree d5"` (smaller, 17 nodes).
Run it again every time you add recordings (name them `<label>_<session>.csv`).

## 4. Check on the PC before flashing

```
make -C host test_pipeline && ./host/test_pipeline data/raw/*.csv
```
This runs the real `features.c` + `detector.c` + `fall_model.h` on the CSVs.
Output `file,windows,fall_windows`: falls should show 1-3 fall windows, everything else 0.

## 5. Deploy on the STM32F407 (MCBSTM32F400)

The CubeMX setup, wiring and flashing are in `GUIDE_MCBSTM32F400.md` (sections 4-6, 9). Summary:

1. Copy `firmware/Core/Inc/*` and `firmware/Core/Src/*` into the CubeIDE project (new `fall_model.h` included).
2. `config.h`: `APP_MODE_LOG 0` (detect mode). For the first test also set `APP_DEBUG_WINDOWS 1`.
3. Make sure the FPU is used: Project > Properties > C/C++ Build > Settings > MCU Settings:
   Floating-point unit `FPv4-SP-D16`, ABI `hard`. Link `libm` (`m`) if `sqrtf/cosf/acosf` are undefined.
4. Build, flash, open the USB virtual COM port. With `APP_DEBUG_WINDOWS 1` you see one line every 0.64 s:
   `w57 acc_max=1.02 jerk=9 gyro=12 tilt=1 fall=0 t=210us`
   - `t` is the time for features + model, measured with the DWT cycle counter (put this in the report).
   - Compare `acc_max`, `jerk`, `gyro` with the PC values for similar movements: they should look alike.
     If `acc_max` is ~0.25 when still, the accel range is wrong (must be ±8 g = 4096 LSB/g).
5. Set `APP_DEBUG_WINDOWS 0` for the demo.

## 6. How real-time inference works on the board

```
TIM2 100 Hz IRQ -> I2C DMA read (14 bytes) -> DMA-complete IRQ -> 8-slot queue
main loop: pop sample -> convert to g / dps -> detector_push()
  ring buffer of 128 samples; every 64 new samples:
     unroll window -> features_extract() (10 features, 128-pt FFT) -> fall_predict() (10 trees, vote)
  fall -> ST_ALARM: LED PH2 + buzzer PF7 blink 250 ms
  WAKEUP (PA0) pressed -> alarm off, detections ignored for 3 s
```
Latency from impact to alarm: at most one hop plus processing, about 0.7 s.
Interrupts only move bytes; all maths runs in the main loop, so a slow window never loses samples
(the 8-slot queue covers 80 ms; the classifier takes well under 1 ms).

## 7. Next data to record (most valuable first)

1. **Jumps** (10+), stamping, sitting down hard on a chair: the false-alarm risks.
2. **Softer falls**: onto a mattress, sliding down a wall, kneeling then falling sideways.
3. Falls and activities from 2-3 other team members (then test leave-one-person-out).
4. Lying down quickly on a bed, picking something up from the floor.
