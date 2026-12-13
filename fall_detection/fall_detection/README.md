# Real-time fall detection on the Keil MCBSTM32F400 (STM32F407IG)

An MPU6500 accelerometer/gyroscope is sampled at 100 Hz, a Random Forest running on the STM32
decides "fall / no fall", and a fall raises an LED + buzzer alarm that the WAKEUP button cancels.
Everything runs on the microcontroller. The PC is only needed for logging, training and debugging text.

> **Status, read first.** The feature code, windowing, model and detector are tested on a PC against the
> 18 real recordings. The hardware files (`mpu6500.c`, `app.c`, `console.c`) have only been **type-checked
> against a fake HAL** (`make -C host check-hal`). **They have not been run on a board yet**, so expect small
> fixes on first flash. Numbers marked *(not measured on the board)* below come from PC replay or from
> `MODEL_AND_DEPLOYMENT.md`.

Other documents in this folder:

| File | Content |
|---|---|
| `GUIDE_MCBSTM32F400.md` | Board-level detail: schematic checks, jumpers, full CubeMX settings |
| `MODEL_AND_DEPLOYMENT.md` | Model benchmark, ablations, honest limits of the data |
| `tools/`, `host/` | Python pipeline and the PC build of the firmware detector |

Contents: [1 Overview](#1-project-overview--architecture) · [2 Wiring](#2-hardware-pinout--wiring) ·
[3 Deployment](#3-step-by-step-stm32cubeide-deployment) · [4 Live testing](#4-live-board-testing--serial-verification) ·
[5 New data and retraining](#5-collecting-new-data--retraining-the-model) · [6 Troubleshooting](#6-troubleshooting)

---

## 1. Project overview & architecture

### Data flow

```
TIM2 (100 Hz IRQ) -> HAL_I2C_Mem_Read_DMA, 14 bytes from MPU6500 (accel, temp, gyro)
   -> DMA-complete IRQ -> 8-slot queue (raw int16)            [mpu6500.c]
main loop: pop sample -> convert to g / dps                   [app.c]
   -> ring buffer, 128-sample window, a new window every 64 samples (50 % overlap)   [detector.c]
   -> features_extract(): 10 features, 128-point FFT          [features.c]
   -> fall_predict(): 10 trees, majority vote                 [fall_model.h, generated]
   -> fall and idle and past cooldown? -> ST_ALARM: LED PH2 + buzzer PF7 blink every 250 ms
   -> WAKEUP (PA0) pressed -> alarm off, detections ignored for 3 s
```

Interrupts only move bytes. All maths runs in the main loop, so a slow window cannot lose samples
(the 8-slot queue covers 80 ms). Lost samples are counted in `mpu6500_overruns()`.

### Parameters (all in `firmware/Core/Inc/config.h`, which the Python tools also parse)

| Item | Value |
|---|---|
| Sample rate | `FS_HZ` 100 Hz (TIM2: prescaler 8399, period 99 at an 84 MHz timer clock) |
| Sensor range | accel ±8 g (`ACCEL_LSB_PER_G` 4096), gyro ±1000 dps (`GYRO_LSB_PER_DPS` 32.8) |
| Sensor filter | accel low-pass 44.8 Hz, gyro low-pass 41 Hz, inside the MPU6500 |
| Window | `WINDOW_SIZE` 128 samples = 1.28 s (must be a power of 2, for the FFT) |
| Hop | `HOP_SIZE` 64 samples = 0.64 s, so one classification every 0.64 s |
| Alarm | `ALARM_BLINK_MS` 250, `ALARM_COOLDOWN_MS` 3000, `BUTTON_DEBOUNCE_MS` 40 |

### The 10 features (order is fixed; `fall_model.h` uses the same indices)

| # | Name | Meaning |
|---|---|---|
| 0 | `sma` | mean of \|ax\|+\|ay\|+\|az\| (g) |
| 1 | `acc_max` | max acceleration magnitude (g) |
| 2 | `acc_min` | min magnitude, the free-fall dip (g) |
| 3 | `acc_std` | std of magnitude (g) |
| 4 | `jerk_max` | max change of magnitude per second (g/s) |
| 5 | `gyro_max` | max rotation rate (dps) |
| 6 | `fft_dom_freq` | dominant frequency of the magnitude (Hz) |
| 7 | `fft_peak` | amplitude at that frequency (g) |
| 8 | `tilt_change` | angle between mean gravity of the first and last quarter of the window (deg) |
| 9 | `post_std` | std of magnitude in the last quarter, i.e. lying still (g) |

Magnitude and tilt angle do not depend on how the sensor is mounted.

### Model

Random Forest, **10 trees, max depth 6**, trained with soft-fall augmentation (training falls are also
added at 35 / 50 / 70 % of the impact). It is exported by `tools/train_final.py` as plain C
(`fall_tree_0..9` plus a vote `2*votes > 10`) in `firmware/Core/Inc/fall_model.h`: 168 nodes, no library on the MCU.

### Results on the 18 recordings in `data/raw/` (8 falls, 2 sit, 2 still, 6 walking, about 4 min non-fall)

Leave-one-recording-out (each file is tested by a model trained on the other 17), reproduced with the
scripts in this repo:

| Result | Value |
|---|---|
| Real falls detected | 8 / 8 |
| Soft falls (synthetic, impact scaled to 60 % / 40 %) | 8 / 8 and 7 / 8 (`fall_trial4` missed at 40 %) |
| False-alarm windows | 3, in 2 events around the falls (the window before `fall_trial1`'s impact and after `fall_trial8`'s) plus 1 non-fall event: `sit_sit2`, a hard sit-down peaking at 4.27 g |
| C `fall_predict()` vs the Python `results/fall_model.joblib` | identical on all 502 windows |
| C features vs an independent float64 numpy version | max difference about 6e-5 (`tilt_change` up to 0.02° near 0°, float32 `acosf`) |

Limits (see `MODEL_AND_DEPLOYMENT.md` section 2): about one person, 8 falls, no jumps or stumbles.
All 8 falls peak at 10.5 to 13.9 g and the hardest sit-down at 4.3 g, so the data is easy to separate.
The sensor clips at ±8 g per axis in 7 of the 8 falls. No tree splits at or above 8 g (the highest
`acc_max` threshold is 4.67 g), so the model does not rely on the clipping ceiling.
Real performance will drop once jumps, soft falls and other people are recorded (section 5).

### Latency and footprint

| Item | Value |
|---|---|
| Impact to alarm | one window must finish after the impact. On the 8 recorded falls, replayed on the PC, the first triggering window ended **0.02 to 0.58 s** after the impact. Worst case is about one hop (0.64 s) plus compute, or about 1.3 s if only the next window triggers. *(PC replay)* |
| Inference time | `t=` in the debug lines (section 4), measured with the DWT cycle counter. `MODEL_AND_DEPLOYMENT.md` expects well under 1 ms. *(not measured on the board)* |
| Flash (features + model, Cortex-M4F, `-Os`) | about 2.8 KB, from `MODEL_AND_DEPLOYMENT.md` *(no ARM toolchain on the PC used for this README, not re-measured)* |
| RAM | about 6.2 KB static (ring buffer and linear window, 128 samples x 24 bytes each, are 6 KB) plus about 1.5 KB stack (`mag`, `re`, `im` arrays in `features_extract`) |

### Source layout

```
firmware/Core/Inc   app.h board.h config.h console.h detector.h fall_features.h fall_model.h mpu6500.h
firmware/Core/Src   app.c console.c detector.c features.c mpu6500.c
tools/              collect.py build_features.py train_final.py train_fall_model.py benchmark.py common.py ...
host/               Makefile test_pipeline.c   (the firmware detector built for the PC)
data/raw/           labelled recordings <label>_<session>.csv   (same 18 files as csv/)
results/            fall_model.joblib results.json benchmark/
```

---

## 2. Hardware pinout & wiring

Board unpowered while wiring. Pin choices are defined in `firmware/Core/Inc/board.h` (LED, buzzer, button)
and `firmware/Core/Src/mpu6500.c` (I2C address). Wiring details were checked against the Keil MCBSTM32F200/F400
schematic v1.1 (see `GUIDE_MCBSTM32F400.md` section 0).

### MPU6500 breakout

| MPU6500 | Board | Note |
|---|---|---|
| VCC | 3V3 header pin | 3.3 V, not 5 V |
| GND | GND header pin | |
| SCL | **PB8** (I2C1_SCL) | |
| SDA | **PB9** (I2C1_SDA) | |
| AD0 | **3V3** | I2C address **0x69** (`MPU_ADDR (0x69 << 1)`) |
| INT | not connected | |

**Why AD0 goes to 3V3:** PB8/PB9 are a shared I2C bus with on-board devices, among them the **L3G4200D gyro at 0x68**
(also the codec 0x4A, camera 0x21, LIS3DH 0x18, touch 0x44, EEPROM 0x50, LCD touch 0x41). With AD0 on GND the
MPU6500 would collide with the L3G4200D.
Whether the board has I2C pull-ups is unchecked. Most MPU6500 breakouts carry their own; if init fails, add 4.7 k to 3V3 on SCL and SDA.
The firmware accepts WHO_AM_I values 0x70, 0x71 and 0x73.

### Outputs and inputs

| Function | Pin | Detail |
|---|---|---|
| Status LED | **PH2** = on-board LED7 | Needs jumper **J18 LED_EN** installed (the LEDs go through a 74LVC244 buffer) |
| Buzzer | **PF7** | Active buzzer, `+` to PF7, `-` to GND. If it draws more than about 8 mA use an NPN transistor and a 1 k base resistor. PB0 is **not** usable (goes to the USB-HS PHY) |
| Cancel button | **PA0** = on-board WAKEUP | Button to 3V3 with pull-down, reads high when pressed. The firmware reads the idle level at start-up, so do not hold it during reset |
| Console | **USB FS** connector (PA11 D-, PA12 D+) | Virtual COM port, no USB-UART adapter needed. Use the **USBFS** port, not USBHS |

### Power, debugger and jumpers

- Micro-USB #1 into the **Power** port. Micro-USB #2 into **USBFS** for the serial console (optional once running).
- Debugger: the kit's **ULINK-ME** works with Keil uVision, not CubeIDE. To flash from CubeIDE use an ST-LINK/V2
  on the 20-pin JTAG header: pin 7 = SWDIO, pin 9 = SWCLK, pin 15 = nRESET, an even pin (e.g. 4) = GND.
  Pin 1 is the board's 3V3 output: connect it only to a target-voltage input (VTref/VAPP) of the probe.
- Jumpers: install **J18** (LED_EN). **J4 BOOT0** must be in the "boot from flash" position, otherwise the board
  starts in the bootloader. Leave J2 and the others unchanged. Do not change jumpers while powered.

---

## 3. Step-by-step STM32CubeIDE deployment

Software on the PC: STM32CubeIDE (includes CubeMX and the ST-LINK driver). Open a terminal in the project root for later steps.

### 3.1 Create the project

File > New > STM32 Project > part **STM32F407IGHx**. In the `.ioc` editor:

| Area | Setting |
|---|---|
| System Core > SYS | Debug = **Serial Wire** (set first), Timebase Source = SysTick |
| System Core > RCC | High Speed Clock = Crystal/Ceramic Resonator |
| Clock Configuration | HSE **25 MHz**, PLL source HSE, HCLK **168 MHz**, APB1 prescaler **/4**, APB2 **/2**; "APB1 Timer clocks" must read **84**, "48 MHz clocks (USB)" must read **48** |
| Connectivity > I2C1 | PB8 = SCL, PB9 = SDA, Fast Mode 400 kHz. DMA Settings: add **I2C1_RX** (Normal, peripheral to memory, byte, memory increment on). NVIC: enable I2C1 event and error interrupts |
| Timers > TIM2 | Clock Source = Internal Clock, Prescaler **8399**, Counter Period **99**, NVIC: TIM2 global interrupt on |
| Connectivity > USB_OTG_FS | Mode = **Device_Only**, VBUS sensing off |
| Middleware > USB_DEVICE | Class for FS IP = **Communication Device Class (Virtual Port Com)** |
| GPIO | **PH2** output (low), **PF7** output (low), **PA0** input, no pull, not EXTI |
| Project Manager | Minimum Heap Size 0x400, Minimum Stack Size 0x800 (avoids hard faults) |

Save (Ctrl+S) to generate code.

### 3.2 Copy the firmware files

```
cp firmware/Core/Inc/*  <your_cubeide_project>/Core/Inc/
cp firmware/Core/Src/*  <your_cubeide_project>/Core/Src/
```
Copy the files from `firmware/`. CubeMX's own `main.c` and `main.h` are not part of this project, so do not overwrite them.
Then right-click the project > Refresh. Edit `Core/Src/main.c` inside the USER CODE markers:

```c
/* USER CODE BEGIN Includes */
#include "app.h"
/* USER CODE END Includes */
...
/* USER CODE BEGIN 2 */
app_init();            /* after all MX_..._Init() calls, including MX_USB_DEVICE_Init() */
/* USER CODE END 2 */
while (1) {
  /* USER CODE BEGIN 3 */
  app_loop();
  /* USER CODE END 3 */
}
```

`app.c` expects the CubeMX handles `hi2c1`, `htim2` and `hUsbDeviceFS`; keep those names.

### 3.3 Choose the mode in `Core/Inc/config.h`

| Define | First sensor test | Detector bring-up | Demo |
|---|---|---|---|
| `APP_MODE_LOG` | **1** (stream raw samples) | 0 | 0 |
| `APP_DEBUG_WINDOWS` | 0 | **1** (one debug line per window) | 0 |
| `CONSOLE_USB` | 1 | 1 | 1 |

Leave `CONSOLE_USB` at 1 on this board: USART2's pins PA2/PA3 are wired to Ethernet / USB-HS.
The `#define NAME value` format must stay as is, the Python tools parse this file.

### 3.4 Enable the FPU

Project > Properties > C/C++ Build > Settings > MCU Settings: **Floating-point unit = FPv4-SP-D16**,
**Floating-point ABI = hard**. Without it `sqrtf`, `cosf` and the FFT run in software and are much slower.
If the linker reports `undefined reference to sqrtf / cosf / acosf`, add `m` under MCU GCC Linker > Libraries.

### 3.5 Build and flash

1. Build with the hammer icon. It must finish with 0 errors. A "header not found" error usually means a file was not copied or the project was not refreshed.
2. Flash: Run > Debug (or Run) with an ST-LINK, then Resume (F8). With the ULINK-ME, build in CubeIDE and flash from uVision instead.
3. Reset the board without touching WAKEUP.

---

## 4. Live board testing & serial verification

### 4.1 Connect to the USB COM port

Plug micro-USB #2 into **USBFS**. Port names: Windows `COMx` (Device Manager > Ports > "STMicroelectronics Virtual COM Port"),
Linux `/dev/ttyACM0`, Mac `/dev/cu.usbmodem*`. Open it with PuTTY, Tera Term or
`python3 -m serial.tools.miniterm /dev/ttyACM0` (the baud rate is ignored for USB CDC).
Only one program can hold the port. Reset the board after opening it so you see the first message:
`mode: log` or `mode: detect`.

### 4.2 Sensor check (log mode, `APP_MODE_LOG 1`)

You should see about 100 lines per second of `ax,ay,az,gx,gy,gz` raw counts.
- Sensor flat and still: `az` about 4096 (±150), `ax` and `ay` near 0.
- Tilt it: the 4096 moves to the axis pointing up. Spin it: the last three numbers jump.
- About 0.25 g instead of 1 g at rest means the accel range is not ±8 g.

### 4.3 Debug telemetry (detect mode, `APP_MODE_LOG 0`, `APP_DEBUG_WINDOWS 1`)

One line per window, every 0.64 s (every `HOP_SIZE` = 64 samples):

```
w57 acc_max=1.02 jerk=9 gyro=12 tilt=1 fall=0 t=210us
```

| Field | Meaning |
|---|---|
| `wN` | window counter (`detector_windows_done()`) |
| `acc_max` | `acc_max` feature in g (integers only, no `%f`, so newlib-nano needs no float printf) |
| `jerk`, `gyro`, `tilt` | features 4, 5 and 8 |
| `fall` | raw model output for this window (before cooldown and state logic) |
| `t` | microseconds for `features_extract()` + `fall_predict()`, from the DWT cycle counter (`CYCCNT` / (`SystemCoreClock` / 10^6)) |

The `t=210us` above is only an example of the format. **Record your own `t` values for the report**, I could not measure them without the board.
Checks: standing still, `acc_max` about 1.0 and `gyro` small; walking, `acc_max` roughly 1.3 to 2.3 (the PC data gives
`acc_max` of 1.3 to 2.3 for walking); the pipeline's PC values for the same movements should look alike.

### 4.4 Mat falls

Crash mat only, a helper next to you, no falls on hard floor. Wear the sensor firmly at the waist.
1. Walk, sit down normally, stand: `fall=0`, no alarm.
2. Fall onto the mat. The debug lines show `acc_max` of several g with a large `jerk`/`gyro`, then
   `fall=1` (typically 1 to 3 windows, as in the PC replay), followed by `FALL detected`.
   LED PH2 and the buzzer blink every 250 ms.
3. Expect the alarm up to about one hop (0.64 s) after the impact, or a little longer if the second window fires.

### 4.5 Cancel and 3-second cooldown

1. Press WAKEUP. The console prints `alarm cancelled`; LED and buzzer go off.
2. For the next 3 s (`ALARM_COOLDOWN_MS`) new detections are ignored: with debug on you may still see `fall=1` lines, but no
   `FALL detected` and no alarm.
3. After 3 s a new fall triggers the alarm again. While the alarm is active, further detections are ignored too.

### 4.6 PC check before (or after) flashing

```
make -C host test_pipeline && ./host/test_pipeline data/raw/*.csv
```
Output is `file,windows,fall_windows`. All 8 `fall_*.csv` show 2 to 3 fall windows (e.g. `fall_trial1.csv` gives `14,2`) and every other file shows 0.
It runs the real `features.c`, `detector.c` and `fall_model.h`. `make -C host check-hal` type-checks the hardware files against a fake HAL.

---

## 5. Collecting new data & retraining the model

The most valuable new data (from `MODEL_AND_DEPLOYMENT.md` section 7): **jumps** and **hard sit-downs** (the false-alarm risks),
**soft falls onto a mattress**, other people, and quick lying-down or picking something up from the floor.

### 5.1 Python environment (`.venv`)

There is no `.venv` in the project yet. Create it once in the project root:

```
python3 -m venv .venv
.venv/bin/pip install numpy pandas scipy scikit-learn joblib pyserial
```
`train_final.py` needs numpy, pandas, scipy, scikit-learn and joblib; `collect.py` needs pyserial; both need `gcc`
(`tools/common.py` compiles `features.c` into `tools/_build/libfeatures.so`). On a Python without pip/ensurepip,
create the venv with `python3 -m venv --without-pip .venv` and bootstrap pip with `get-pip.py` from pypa.io.
On Windows use `.venv\Scripts\python` and `.venv\Scripts\pip`.

### 5.2 Log raw data

1. `config.h`: `APP_MODE_LOG 1`, rebuild, flash. Close PuTTY.
2. Record one file per run (counts down 3 s, then records 20 s by default, `--seconds` changes it):

```
.venv/bin/python tools/collect.py --port /dev/ttyACM0 --label jump --session p1_01
.venv/bin/python tools/collect.py --port /dev/ttyACM0 --label sit  --session hard01
.venv/bin/python tools/collect.py --port /dev/ttyACM0 --label fall --session mattress01
```

Files are written to `data/raw/<label>_<session>.csv` with the header `ax,ay,az,gx,gy,gz` (raw int16 counts). Rules that matter for training:
- The label is the part before the first `_`, and must not contain `_`. `fall` means fall; **every other label counts as non-fall**
  (`still`, `walking`, `sit`, `jump`, or your own). A soft mattress fall is still `--label fall`; put the description in `--session`.
- Use a unique `--session` each time (it names the file and is the cross-validation group).
- **Each `fall` recording must contain exactly one fall.** The impact is taken as the sample with the largest acceleration magnitude;
  windows containing it (away from the window edges) are labelled "fall", windows with it near the edge are dropped.
  Stand still about 5 s, fall, then lie still.
- A `jump` file with a hard landing is a good negative: it is exactly what the model must not call a fall.
- Aim for 30+ falls over several people and falls of different kinds (forward, backward, sideways, soft), plus plenty of `sit` and `jump`.
- The sensor clips at ±8 g (4096 LSB/g). All 8 present falls hit this limit. A ±16 g range would avoid it but needs
  `ACCEL_LSB_PER_G` 2048, the accel range register in `mpu6500.c`, and a full re-collection.

### 5.3 Retrain and re-export `fall_model.h`

```
.venv/bin/python tools/train_final.py --raw data/raw --header firmware/Core/Inc/fall_model.h
```

It builds features with the real `features.c`, runs leave-one-recording-out for four candidates with and without augmentation,
writes `results/benchmark/final_candidates.csv`, trains the final **Random forest 10x d6 (augmented)** on all data, and overwrites:
`firmware/Core/Inc/fall_model.h`, `results/fall_model.joblib` and `results/results.json`.
It prints the per-candidate table (real falls caught, false alarms, soft k = 0.6 / 0.4 / 0.25) and the feature importances.
Use another model with `--final "Decision tree d5"` (smaller, 17 nodes). Old `fall_model.h` is overwritten, so keep a copy if you want it.

Then verify and redeploy:
1. `make -C host test_pipeline && ./host/test_pipeline data/raw/*.csv` (falls show 1 or more fall windows, others 0).
2. Look at `results/results.json` for real falls, soft-fall counts and false alarms (also check the new files individually).
3. In `config.h` set `APP_MODE_LOG 0`, rebuild and flash.

If you change `WINDOW_SIZE`, `HOP_SIZE`, `FS_HZ` or the feature list in `config.h`, features change: re-run training.
Keep `NUM_FEATURES` equal to the model's (a `_Static_assert` in `detector.c` enforces it).

---

## 6. Troubleshooting

### MPU6500 init failure (fast blink)

If `mpu6500_init()` fails, `app_init()` never starts sampling. The LED on PH2 blinks fast (toggles every 100 ms, so about
5 Hz; the alarm blinks slower, 250 ms, and also drives the buzzer) and the console repeats `MPU6500 init failed: <code>` once per second.
**The blink does not encode the error; the code is in the text**, so open the serial port (a terminal opened late still sees it):

| Code | Meaning | Fix |
|---|---|---|
| `-1` | no I2C response at 0x69 | Check SCL = PB8, SDA = PB9, 3.3 V, GND, **AD0 = 3V3**; add 4.7 k pull-ups if the breakout has none |
| `-2` | device answers but WHO_AM_I is not 0x70 / 0x71 / 0x73 | Wrong chip (e.g. MPU6050) or a clone; check the board label |
| `-3` | a register write failed | Loose wire or bus noise; check the connections and power-cycle |

No LED at all while init fails: install J18. No text and no blink: check that `app_init()` is called after all `MX_..._Init()`.

### USB CDC enumeration delay

`console_wait_ready(2000)` waits up to 2 s for the PC to enumerate the port. If the PC is slower (or no cable is connected), start-up continues and
text sent before enumeration is **discarded** (and output is dropped if 1 KB is queued while the PC is not reading).
- Open the terminal first, then press reset. If `mode: detect` is missing, press reset again.
- No COM port at all: cable must be a data cable in the **USBFS** port, CDC class enabled, USB clock must be exactly 48 MHz.
- Port shows up but no text: close other programs holding the port, check `CONSOLE_USB 1` and that `app_loop()` runs.
- Linux: add yourself to the `dialout` group if `/dev/ttyACM0` gives a permission error.

### Other board problems

| Symptom | Fix |
|---|---|
| Fewer than 100 samples per second | TIM2 PSC 8399 / ARR 99, APB1 timer clock 84 MHz, HCLK 168 MHz. `mpu6500_overruns()` counts lost samples |
| Alarm never stops or stops by itself | Button polarity is read at start-up: reset again without touching WAKEUP |
| LED never lights | Install J18 LED_EN |
| Buzzer silent but LED works | Check PF7 wiring and polarity (active buzzer), or add a transistor |
| Hard fault after flashing | Heap 0x400 and stack 0x800 minimum, FPU settings from 3.4 |
| ST-LINK cannot connect | Check pins 7, 9, 15 and GND, SYS debug = Serial Wire, use "connect under reset" |
| Board does not run the program | J4 BOOT0 in the flash position |

### False-alarm tuning

1. Look at the `fall=1` lines in debug mode and note `acc_max`, `jerk`, `gyro`, `tilt` of the false window.
   The current model's tree thresholds are around `acc_max` 3.6 to 4.7 g, `jerk_max` 160 to 610 g/s, `gyro_max` 215 to 965 dps; a hard sit-down
   (`sit_sit2`, 4.27 g) already fired once in cross-validation, so it is the first thing to expect.
2. **Record that event** as `--label sit` (or `jump`) with a few repeats, then retrain (section 5). More negatives of the kind that fires
   fix this better than any threshold edit; there is no threshold constant in the firmware to tweak, the thresholds live in the generated `fall_model.h`.
3. If one fall produces a pair of alarms, that is the window before and after the impact. The 3 s cooldown (`ALARM_COOLDOWN_MS`) already merges them after a cancel.
4. Missed soft falls (cross-validation: `fall_trial4` at 40 % impact): record real soft falls and retrain. Add a deeper model only after more data
   (`--final "Random forest 20x d8"`, more nodes and flash).
5. After any retrain, rerun `./host/test_pipeline data/raw/*.csv` before flashing.

---

## Who owns what

| Person | Stage | Files |
|---|---|---|
| Ramesh | Sensor interfacing | `firmware/Core/Src/mpu6500.c` (init, registers), wiring |
| Loki | Sampling and data collection | `mpu6500.c` (timer + DMA read), `app.c` (`APP_MODE_LOG`), `tools/collect.py` |
| Sidd | Feature extraction | `firmware/Core/Src/features.c`, `tools/build_features.py` |
| Sutej | ML | `tools/train_fall_model.py`, `tools/train_final.py` |
| Mukesh | Deploy and inference | `firmware/Core/Src/detector.c`, generated `fall_model.h`, `app.c` |

## Demo checklist

Fall on the mat, alarm (LED PH2 + buzzer PF7 blink), press WAKEUP, alarm stops, a fall within 3 s is ignored, a fall after 3 s alarms again.
Do not quote the simulated-data numbers from `tools/simulate_data.py` or `tools/run_demo.sh` in the report: use the real-data results in section 1.
Do not run `tools/run_demo.sh` in this folder: it adds simulated `*_sim1xNN.csv` files to `data/raw/` (next to the real ones, which would then be trained on)
and overwrites `fall_model.h` and `results/results.json` with a simulated-data model.
