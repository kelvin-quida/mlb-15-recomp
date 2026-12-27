#pragma once

/*
 * MLB 15: The Show (BCUS00236) -- local online / Diamond Dynasty HLE bridge.
 *
 * Opt-in via MLB15_LOCAL_SERVER=1 (or --online CLI flag in main.cpp).
 * When disabled, registers nothing so offline behavior is completely unchanged.
 *
 * Environment variables:
 *   MLB15_LOCAL_SERVER=1        Enable loopback online mode
 *   MLB15_SERVER_HOST=127.0.0.1 Target host for redirected cellHttp requests
 *   MLB15_SERVER_PORT=10215     Target TCP port for redirected cellHttp requests
 *   MLB15_ONLINE_TRACE=1        Verbose logging of HTTP/NP calls
 *   PS3_NP_ONLINE_ID=PS3Player  Local PSN online ID (max 16 chars)
 */

#ifdef __cplusplus
extern "C" {
#endif

int  mlb15_online_is_enabled(void);
void mlb15_online_ensure_local_server(const char* data_dir);
void mlb15_online_register_hle(void);
void mlb15_online_post_arena_player(unsigned int player_ea, unsigned int xml_ea);

#ifdef __cplusplus
}
#endif
