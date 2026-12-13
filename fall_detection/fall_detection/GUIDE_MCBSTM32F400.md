> **Debugger note:** the kit's debug adapter is the Keil **ULINK-ME** (plugged into the board's 10-pin Cortex Debug connector).
> It is made for Keil uVision, not STM32CubeIDE. Build in CubeIDE and flash with uVision, or build everything in uVision
> (CubeMX: Project Manager > Toolchain = MDK-ARM). An ST-LINK/V2 is only needed if you want to debug inside CubeIDE.
> The USB-UART adapter is NOT needed: text goes over the USBFS port.

# Full step-by-step guide: Keil MCBSTM32F400 + MPU6500 (no USB-UART adapter)

Text output (data logging, messages) goes over the board's **USB FS connector** as a virtual COM port.
This guide replaces the Nucleo wiring/CubeMX sections of README.md.

## 0. Checked against the Keil MCBSTM32F200/F400 schematic (v1.1)
Confirmed in the schematic:
- STM32F407IG, 25 MHz crystal (Q1). JTAG header pins: 1 = 3V3, 7 = TMS/SWDIO (PA13), 9 = TCK/SWCLK (PA14), 13 = SWO (PB3),
  15 = nRESET, pins 4, 6, 8 ... 20 = GND.
- The LEDs (PG6, PG7, PG8, PH2, PH3, PH6, PH7, PI10) are driven through a 74LVC244 buffer that is only enabled when
  jumper **J18 LED_EN** is installed. WAKEUP button = PA0 (button to 3V3, pulled down: reads high when pressed).
- USB FS: D- = PA11, D+ = PA12, ID = PA10, VBUS sense = PA9 (micro-AB connector P4 and the USB-A connector share these lines).
- **PB8/PB9 (I2C1) are a shared bus** with on-board devices: audio codec CS42L52 (0x4A), camera (0x21), LIS3DH accelerometer (0x18),
  **L3G4200D gyro (0x68)**, STMPE811 touch controller (0x44), EEPROM (0x50), LCD touch (0x41).
  -> The MPU6500 must NOT use address 0x68. **Connect AD0 to 3V3 so the MPU6500 answers at 0x69** (the firmware now uses 0x69).
- **PB0 is not free**: it is wired to the USB-HS PHY (ULPI D1). The buzzer is now on **PF7**, which has no on-board device.
Still unchecked: whether the shared I2C bus has pull-ups on the board. Most MPU6500 breakouts have their own; if init fails add 4.7k to 3V3.

## 0b. Board jumpers (Keil user guide, J1-J8)
Install **J18 LED_EN** (otherwise LED7 never lights). Leave the others as they are, with this check: **J4 BOOT0** must be in the normal "boot from flash" position (BOOT0 low),
otherwise the board starts in the bootloader and your program does not run. J2 USBHS_EN is not needed (this project uses USB FS).
J5, J6, J7, J8, J9 are microphone/headphone jumpers, J1 is BAT/3V3, J16 is CAN termination, J17 is CAM_EN: not used. The J13/J14 jumpers (TX3/4-TX1, RX3/4-RX1) next to the DB9
COM connector are not used either. Do not change jumpers while the board is powered.

## 1. Shopping / materials list
| Item | Purpose |
|---|---|
| MCBSTM32F400 board | Microcontroller |
| MPU6500 breakout (pins soldered) | Sensor |
| ST-LINK/V2 (or J-Link) | Flash + debug from CubeIDE (board has no debugger) |
| 2 x micro-USB cables (data type) | One to the "Power" port, one to the **USBFS** port for the virtual COM port |
| Active buzzer | Alarm sound |
| Jumper wires (and 5-6 extra for the ST-LINK) | Wiring |
| 2 x 4.7 k resistors | I2C pull-ups, only if the sensor board has none |
| NPN transistor + 1 k resistor | Only if the buzzer draws > 8 mA |
| Velcro / belt pouch | Fix the sensor at the waist |
| Crash mat or thick cushions, a helper | Fall recordings |

No USB-UART adapter is needed.

## 2. PC software
1. Install **STM32CubeIDE** (includes CubeMX and the ST-LINK driver).
2. Install **Python 3**, then: `pip install pyserial pandas scikit-learn numpy joblib`
3. Unzip this project. Open a terminal inside the `fall_detection` folder for the later steps.
4. Optional: PuTTY or Tera Term to look at the serial text.

## 3. Wiring (board unpowered)
| MPU6500 | Board |
|---|---|
| VCC | 3V3 header pin (3.3 V, not 5 V) |
| GND | GND header pin |
| SCL | PB8 |
| SDA | PB9 |
| AD0 | **3V3** (I2C address 0x69, because the on-board gyro already uses 0x68) |
| INT | not connected |

| Part | Board |
|---|---|
| Buzzer + / - | PF7 / GND |
| LED | on-board LED driven by PH2 (needs jumper J18 LED_EN) |
| Cancel button | on-board WAKEUP (PA0) |

ST-LINK/V2 to the board's 20-pin JTAG header (standard ARM numbering, pin 1 is marked on the board):
pin 7 = SWDIO, pin 9 = SWCLK, pin 15 = nRESET, any even pin (e.g. 4) = GND. Pin 1 is the board's 3V3 output: connect it only if
your ST-LINK has a target-voltage input (VAPP/VTref); do not tie it to the ST-LINK's own 3.3 V output pin.
Plug the ST-LINK into the PC. Plug micro-USB #1 into the **Power** port. Leave USB #2 for step 7.

## 4. Create the CubeIDE project
File > New > STM32 Project > part **STM32F407IGHx** (check the chip marking says IGH6) > name it > Finish.
In the .ioc editor set:

**Pinout & Configuration**
1. System Core > **SYS** > Debug = **Serial Wire** (do this first, otherwise you can lock yourself out of debugging).
   Timebase Source = SysTick.
2. System Core > **RCC** > High Speed Clock = **Crystal/Ceramic Resonator**.
3. Connectivity > **I2C1**: I2C. Make sure the pins are PB8 = SCL, PB9 = SDA (click the pins on the chip picture if needed).
   Fast Mode, 400 kHz. DMA Settings > Add > **I2C1_RX** (Normal, Peripheral to Memory, byte, memory increment on).
   NVIC Settings: enable I2C1 event, I2C1 error (and the DMA interrupt is enabled automatically).
4. Timers > **TIM2**: Clock Source = Internal Clock. Prescaler **8399**, Counter Period **99**. NVIC: enable TIM2 global interrupt.
   (Needs the 84 MHz timer clock from step 6 below. 84 MHz / 8400 / 100 = 100 Hz.)
5. Connectivity > **USB_OTG_FS**: Mode = **Device_Only**. Leave VBUS sensing off.
6. Middleware > **USB_DEVICE**: Class For FS IP = **Communication Device Class (Virtual Port Com)**.
7. GPIO pins (click the pin on the chip picture):
   - **PH2** = GPIO_Output (LED7), default low.
   - **PF7** = GPIO_Output (buzzer), default low.
   - **PA0** = GPIO_Input, No pull (WAKEUP button). Not EXTI.

**Clock Configuration tab**
- Input frequency (HSE) = **25**, PLL Source = HSE, System Clock = PLLCLK, HCLK = **168 MHz**.
- APB1 prescaler **/4** (42 MHz), APB2 prescaler **/2** (84 MHz). Check "APB1 Timer clocks" shows **84**.
- "48 MHz clocks (USB)" must show **48** (PLLQ = 7). If CubeMX shows a red value, fix the PLL until HCLK = 168 and USB = 48.

Save (Ctrl+S) to generate code.

## 5. Add the project files
1. Copy everything in `firmware/Core/Inc` into the project's `Core/Inc`, and everything in `firmware/Core/Src` into `Core/Src`.
   Do not overwrite CubeMX's `main.c` / `main.h`. Right-click the project > Refresh.
2. Open `Core/Src/main.c` and add (inside the USER CODE markers):
   - `/* USER CODE BEGIN Includes */`  `#include "app.h"`  `/* USER CODE END Includes */`
   - `/* USER CODE BEGIN 2 */`  `app_init();`  `/* USER CODE END 2 */`   (after all the MX_..._Init() calls, including MX_USB_DEVICE_Init())
   - `/* USER CODE BEGIN 3 */`  `app_loop();`  `/* USER CODE END 3 */`   (inside `while (1)`)
3. If the build says `undefined reference to sqrtf / cosf / acosf`: Project > Properties > C/C++ Build > Settings >
   MCU GCC Linker > Libraries > add `m`.
4. Build (hammer icon). It must finish with 0 errors. Typical fix: a header not found means the file was not copied or the project was not refreshed.

## 6. First test: is the sensor and USB working? (log mode)
1. In `Core/Inc/config.h` confirm `APP_MODE_LOG 1` and `CONSOLE_USB 1`. Build.
2. Run > Debug (or Run) to flash with the ST-LINK. In debug mode press Resume (F8).
3. Plug micro-USB #2 into the **USBFS** port. A new serial port appears:
   Windows: Device Manager > Ports (COM & LPT) > "STMicroelectronics Virtual COM Port" (note the COM number).
   Linux: `/dev/ttyACM0`. Mac: `/dev/cu.usbmodem*`.
4. Open PuTTY on that port (any baud rate works, e.g. 115200). Reset the board.
   You should see `mode: log` and then six comma-separated numbers per line, about 100 lines per second.
5. Checks:
   - Sensor flat and still: third number (az) about 4096 (+/-150), first two near 0.
   - Tilt the sensor: the 4096 moves to the axis pointing up.
   - Spin the sensor: the last three numbers jump.
   - LED off during normal logging. LED blinking fast = sensor not found (see troubleshooting).
6. Close PuTTY before running Python (only one program can use the port).

## 7. Collect real data (milestone 3)
Wear the sensor firmly at the waist. For every recording:
```
python3 tools/collect.py --port COM5 --label walking --session p1_01
```
(change COM5 to your port). It counts down 3 seconds, then records 20 s into `data/raw/<label>_<session>.csv`.
Labels: `still`, `walking`, `sit`, `jump`, `fall`.
- `fall`: stand still ~5 s, fall onto the crash mat, lie still. Include forward, backward and sideways falls.
- Aim for **30+ falls**, plus many `sit` and `jump` (these cause false alarms), plus `walking` and `still`.
- Use at least 3 different people and different days if possible. Use a unique `--session` name each time.
Safety: crash mat only, a helper next to you, no falls on hard floor.

## 8. Build features and train (milestones 4 and 5)
```
python3 tools/build_features.py --raw data/raw --out data/features.csv
python3 tools/train_fall_model.py --csv data/features.csv --header firmware/Core/Inc/fall_model.h
```
Read the printed sensitivity, specificity, false-alarm rate and the confusion matrix. This also overwrites the placeholder
`fall_model.h` (the one shipped was trained on simulated data). Try `--model forest --depth 5 --trees 5` and compare.
If results are poor, see "If results are poor" in README.md.
Optional PC test before flashing: `make -C host test_pipeline && ./host/test_pipeline data/raw/*.csv`.

## 9. Deploy and run the real detector (milestones 6 and 7)
1. In `config.h` set `APP_MODE_LOG 0`. Rebuild and flash.
2. Power the board from the Power port only (USB #2 is optional; it shows `mode: detect`, `FALL detected`, `alarm cancelled`).
3. Do **not** hold the WAKEUP button while the board resets (the firmware reads its idle level at start-up).
4. Test: walk, sit, jump (no alarm expected), then a fall on the mat. The LED and the buzzer blink every 250 ms.
   Press WAKEUP: the alarm stops, and new detections are ignored for 3 s.
5. For a standalone demo, power the board from a power bank on the Power port. No PC needed.

## 10. Test, results and report (milestone 8)
- Run each activity several times and note false alarms and missed falls.
- Report: confusion matrix, sensitivity, specificity, false-alarm rate (from step 8, real data only), block diagram,
  wiring table, causes of false alarms, and the demo (fall > alarm > button > alarm stops).
- Do not quote the simulated-data numbers.

## Troubleshooting
| Problem | Fix |
|---|---|
| ST-LINK cannot connect | Check pins 1, 7, 9, 15 and GND, the board is powered, SYS debug is Serial Wire, and try "connect under reset". |
| No COM port appears | USB #2 must be in the USBFS port (not USBHS), data cable, J2 (USBHS_EN) is irrelevant, CDC class enabled, USB clock = 48 MHz. |
| COM port appears but no text | Close other programs using the port, press reset, check `CONSOLE_USB 1`, check `app_loop()` is called. |
| LED7 blinks fast, no text | Sensor not found: check SCL/SDA, 3.3 V, GND, **AD0 = 3V3 (address 0x69)**, pull-ups. If your module reports 0x70/0x71/0x73 it is accepted; any other ID is rejected. |
| Samples well below 100 per second | TIM2 PSC 8399 / ARR 99, APB1 timer clock 84 MHz, HCLK 168 MHz. |
| LED never lights | Install jumper J18 LED_EN. |
| Alarm never stops / stops by itself | Button polarity is read at start-up: reset again without touching WAKEUP. |
| Buzzer silent but LED works | Check PF7 wiring and polarity (active buzzer), or add a transistor if it draws more than about 8 mA. |
| Hard fault after flashing | Heap/stack too small: Project Manager tab > Minimum Heap Size 0x400, Minimum Stack Size 0x800. |
