INC = ../firmware/Core/Inc
SRC = ../firmware/Core/Src
CFLAGS = -O2 -Wall -Wextra -std=gnu11 -I$(INC)

# firmware detector built for the PC, used by run_demo.sh
test_pipeline: test_pipeline.c $(SRC)/features.c $(SRC)/detector.c $(INC)/fall_model.h
	gcc $(CFLAGS) test_pipeline.c $(SRC)/features.c $(SRC)/detector.c -lm -o test_pipeline

# type-check the hardware files against a fake HAL (no hardware, no linking)
check-hal:
	gcc $(CFLAGS) -Istubs -fsyntax-only $(SRC)/mpu6500.c $(SRC)/app.c $(SRC)/console.c

clean:
	rm -f test_pipeline
