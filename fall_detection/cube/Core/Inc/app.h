/* app.h - glue between CubeMX main.c and this project. */
#ifndef APP_H
#define APP_H

void app_init(void);   /* call once in main(), after all MX_..._Init() */
void app_loop(void);   /* call inside while(1) in main() */

#endif /* APP_H */
