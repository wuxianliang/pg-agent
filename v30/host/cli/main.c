#include "local_io.h"

#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int report(uint8_t code) {
    static const char *const name[] = {"COMMITTED", "INVALID_REQUEST", "UNAVAILABLE", "CONFLICT",
        "POLICY_DENIED", "ARTIFACT_BLOCKED", "ACTIVE_RUN", "IN_DOUBT", "ABORTED"};
    if (code >= sizeof name / sizeof *name) code = K12_ABORTED;
    printf("{\"status\":\"%s\"}\n", name[code]);
    return code;
}

int main(int argc, char **argv) {
    /* pgagent SOCKET start SESSION KEY PROFILE MASK INPUT_FILE
       pgagent SOCKET status SESSION KEY */
    signal(SIGPIPE, SIG_IGN);
    if (argc != 5 && argc != 8) return report(K12_INVALID);
    bool start = argc == 8;
    if (strcmp(argv[2], start ? "start" : "status")) return report(K12_INVALID);
    uint8_t sid[16], profile[16];
    size_t key_size = strlen(argv[4]), input_size = 0;
    if (!k12_uuid_parse(argv[3], sid) || !k12_key_valid((const uint8_t *)argv[4], key_size)) return report(K12_INVALID);
    uint8_t *input = NULL;
    if (start) {
        if (!k12_uuid_parse(argv[5], profile) || strlen(argv[6]) != 1 || argv[6][0] < '0' || argv[6][0] > '3')
            return report(K12_INVALID);
        input = k12_read_file_at(AT_FDCWD, argv[7], K12_INPUT_MAX, false, &input_size);
        if (!input) return report(K12_INVALID);
    }
    struct sockaddr_un addr;
    struct stat st;
    if (!k12_socket_address(argv[1], &addr) || lstat(argv[1], &st) || !S_ISSOCK(st.st_mode) ||
        st.st_uid != geteuid() || (st.st_mode & 0077)) { free(input); return report(K12_UNAVAILABLE); }
    int sock = socket(AF_UNIX, SOCK_STREAM, 0);
    if (sock < 0 || !k12_timeouts(sock) || connect(sock, (struct sockaddr *)&addr, addr.sun_len) || !k12_peer(sock)) {
        if (sock >= 0) close(sock);
        free(input);
        return report(K12_UNAVAILABLE);
    }
    size_t off = 19 + key_size, n = off + (start ? 21 + input_size : 0);
    uint8_t *req = malloc(n);
    if (!req) { free(input); close(sock); return report(K12_ABORTED); }
    req[0] = K12_VERSION; req[1] = start ? K12_START : K12_STATUS;
    memcpy(req+2, sid, 16);
    req[18] = (uint8_t)key_size;
    memcpy(req+19, argv[4], key_size);
    if (start) {
        memcpy(req+off, profile, 16);
        req[off+16] = (uint8_t)(argv[6][0]-'0');
        k12_put_u32(req+off+17, (uint32_t)input_size);
        memcpy(req+off+21, input, input_size);
    }
    free(input);
    bool sent = k12_write_message(sock, req, n) && shutdown(sock, SHUT_WR) == 0;
    free(req);
    size_t response_size = 0;
    uint8_t *response = sent ? k12_read_message(sock, K12_REPLY, &response_size) : NULL;
    close(sock);
    if (!response || response_size < 2 || response[0] != K12_VERSION) {
        free(response);
        return report(start ? K12_IN_DOUBT : K12_ABORTED);
    }
    uint8_t code = response[1];
    if (code && response_size == 2 && code <= K12_ABORTED) {
        free(response);
        return report(code);
    }
    if (code || response_size != K12_REPLY || response[18] != 1) {
        free(response);
        return report(start ? K12_IN_DOUBT : K12_ABORTED);
    }
    char run[37], graph[65];
    k12_uuid_print(response + 2, run);
    k12_hex(response + 19, 32, graph);
    printf("{\"status\":\"COMMITTED\",\"run_id\":\"%s\",\"point_no\":1,\"pin_graph_sha256\":\"%s\"}\n", run, graph);
    free(response);
    return 0;
}
