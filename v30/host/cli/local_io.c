#include "local_io.h"

#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <unistd.h>

bool k12_peer(int fd) {
    uid_t uid;
    gid_t gid;
    return getpeereid(fd, &uid, &gid) == 0 && uid == geteuid();
}

bool k12_socket_address(const char *path, struct sockaddr_un *out) {
    char parent[sizeof out->sun_path], canonical[PATH_MAX];
    const char *sep = strrchr(path, '/');
    size_t n = strlen(path);
    if (path[0] != '/' || !sep || sep == path || !sep[1] || n >= sizeof out->sun_path ||
        !strcmp(sep+1,".") || !strcmp(sep+1,"..")) return false;
    memcpy(parent, path, (size_t)(sep - path));
    parent[sep - path] = '\0';
    if (!realpath(parent, canonical) || strcmp(parent, canonical)) return false;
    int fd = k12_private_directory_at(AT_FDCWD, parent);
    if (fd < 0) return false;
    close(fd);
    memset(out, 0, sizeof *out);
    out->sun_family = AF_UNIX;
    out->sun_len = (uint8_t)(offsetof(struct sockaddr_un, sun_path) + n + 1);
    memcpy(out->sun_path, path, n + 1);
    return true;
}

bool k12_timeouts(int fd) {
    struct timeval t = {.tv_sec=8};
    return setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &t, sizeof t) == 0 &&
           setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &t, sizeof t) == 0;
}

bool k12_read_exact(int fd, void *out, size_t size) {
    uint8_t *p = out;
    while (size) {
        ssize_t n = read(fd, p, size);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return false;
        p += (size_t)n;
        size -= (size_t)n;
    }
    return true;
}

bool k12_write_exact(int fd, const void *in, size_t size) {
    const uint8_t *p = in;
    while (size) {
        ssize_t n = write(fd, p, size);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return false;
        p += (size_t)n;
        size -= (size_t)n;
    }
    return true;
}

static bool exact_eof(int fd) {
    uint8_t byte;
    ssize_t n;
    do n = read(fd, &byte, 1); while (n < 0 && errno == EINTR);
    return n == 0;
}

uint8_t *k12_read_message(int fd, size_t maximum, size_t *size) {
    uint8_t hdr[4];
    if (!k12_read_exact(fd, hdr, sizeof hdr)) return NULL;
    size_t n = k12_get_u32(hdr);
    if (!n || n > maximum) return NULL;
    uint8_t *p = malloc(n);
    if (!p) return NULL;
    if (!k12_read_exact(fd, p, n) || !exact_eof(fd)) {
        free(p);
        return NULL;
    }
    *size = n;
    return p;
}

bool k12_write_message(int fd, const void *p, size_t size) {
    if (!size || size > K12_WIRE_MAX) return false;
    uint8_t hdr[4];
    k12_put_u32(hdr, (uint32_t)size);
    return k12_write_exact(fd, hdr, sizeof hdr) && k12_write_exact(fd, p, size);
}

uint8_t *k12_read_file_at(int dir, const char *path, size_t max, bool private_file, size_t *size) {
    int fd = openat(dir, path, O_RDONLY|O_NOFOLLOW|O_NONBLOCK|O_CLOEXEC);
    if (fd < 0) return NULL;
    struct stat st;
    uint8_t *p = NULL;
    if (!fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_size >= 0 && (uintmax_t)st.st_size <= max &&
        (!private_file || (st.st_uid == geteuid() && !(st.st_mode & 0077) && st.st_nlink == 1))) {
        size_t n = (size_t)st.st_size;
        p = malloc(n ? n : 1);
        if (p && !(k12_read_exact(fd, p, n) && exact_eof(fd))) { free(p); p = NULL; }
        if (p) *size = n;
    }
    close(fd);
    return p;
}

int k12_private_directory_at(int dir, const char *name) {
    int fd = openat(dir, name, O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);
    if (fd < 0) return -1;
    struct stat st;
    if (fstat(fd, &st) || !S_ISDIR(st.st_mode) || st.st_uid != geteuid() || (st.st_mode & 0777) != 0700) {
        close(fd);
        return -1;
    }
    return fd;
}
