/* test_pipeline.c - runs the real firmware detector (windowing + features + model)
 * on recorded CSV files on a PC. Prints: file,windows,fall_windows
 *   ./test_pipeline file1.csv file2.csv ... */
#include <stdio.h>
#include <string.h>
#include "config.h"
#include "fall_features.h"
#include "detector.h"

int main(int argc, char **argv)
{
    for (int a = 1; a < argc; a++) {
        FILE *fp = fopen(argv[a], "r");
        if (!fp) { fprintf(stderr, "cannot open %s\n", argv[a]); return 1; }
        char line[128];
        int falls = 0;
        detector_init();
        if (!fgets(line, sizeof line, fp)) { fclose(fp); continue; }       /* header */
        while (fgets(line, sizeof line, fp)) {
            int v[6];
            if (sscanf(line, "%d,%d,%d,%d,%d,%d", &v[0], &v[1], &v[2], &v[3], &v[4], &v[5]) != 6) continue;
            sample_t s = { v[0] / ACCEL_LSB_PER_G, v[1] / ACCEL_LSB_PER_G, v[2] / ACCEL_LSB_PER_G,
                           v[3] / GYRO_LSB_PER_DPS, v[4] / GYRO_LSB_PER_DPS, v[5] / GYRO_LSB_PER_DPS };
            falls += detector_push(&s);
        }
        fclose(fp);
        printf("%s,%u,%d\n", argv[a], detector_windows_done(), falls);
    }
    return 0;
}
