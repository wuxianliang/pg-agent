#include "artifact_store.h"
#include "local_io.h"

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static bool verify_object(int dir, const uint8_t sha[32], const uint8_t *expected, size_t expected_len) {
    char name[65];
    k12_hex(sha, 32, name);
    struct stat st;
    if (fstatat(dir, name, &st, AT_SYMLINK_NOFOLLOW) || !S_ISREG(st.st_mode) || (st.st_mode & 0222)) return false;
    size_t size = 0;
    uint8_t *bytes = k12_read_file_at(dir, name, K12_INPUT_MAX, true, &size);
    if (!bytes) return false;
    uint8_t actual[32];
    k12_sha(bytes, size, actual);
    bool ok = memcmp(actual, sha, 32) == 0 &&
              (!expected || (size == expected_len && memcmp(bytes, expected, size) == 0));
    free(bytes);
    return ok;
}

bool k12_static_objects(int root, const struct k12_admission *a) {
    char profile[33];
    k12_hex(a->profile, 16, profile);
    int profiles = k12_private_directory_at(root, "profiles");
    if (profiles < 0) return false;
    int dir = k12_private_directory_at(profiles, profile);
    close(profiles);
    if (dir < 0) return false;
    bool ok = true;
    for (size_t i = 0; i < 6 && ok; ++i) ok = verify_object(dir, a->leaves + 32*i, NULL, 0);
    close(dir);
    return ok;
}

static bool publish_object(int dir, const char *subdir, const uint8_t *p, size_t n) {
    if (mkdirat(dir, subdir, 0700)) return false;
    int slot = k12_private_directory_at(dir, subdir);
    if (slot < 0) return false;
    uint8_t sha[32]; char name[65];
    k12_sha(p, n, sha);
    k12_hex(sha, 32, name);
    int fd = openat(slot, "pending", O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC, 0600);
    if (fd < 0) { close(slot); return false; }
    bool ok = k12_write_exact(fd, p, n) && fchmod(fd, 0400) == 0 && fsync(fd) == 0;
    if (close(fd) != 0) ok = false;
    if (ok) ok = renameatx_np(slot, "pending", slot, name, RENAME_EXCL) == 0 && fsync(slot) == 0;
    if (ok) ok = verify_object(slot, sha, p, n);
    close(slot);
    return ok;
}

bool k12_publish(int root, const struct k12_request *r, const uint8_t bundle[K12_BUNDLE], uint8_t publication[16]) {
    int pubs = k12_private_directory_at(root, "publications");
    if (pubs < 0) return false;
    char name[33];
    int batch = -1;
    for (unsigned i = 0; i < 4; ++i) {
        arc4random_buf(publication, 16);
        k12_hex(publication, 16, name);
        if (!memcmp(publication, (uint8_t[16]){0}, 16)) continue;
        if (mkdirat(pubs, name, 0700) == 0) {
            batch = k12_private_directory_at(pubs, name);
            break;
        }
        if (errno != EEXIST) break;
    }
    bool ok = batch >= 0 && publish_object(batch, "input", r->input, r->input_len) &&
              publish_object(batch, "bundle", bundle, K12_BUNDLE) && fsync(batch) == 0 &&
              fsync(pubs) == 0 && fsync(root) == 0;
    if (batch >= 0) close(batch);
    close(pubs);
    /* Deliberately retain any failed/zero-reference batch; never reuse it. */
    return ok;
}

bool k12_verify_publication(int root, const uint8_t publication[16], const uint8_t wire[K12_REQUEST],
                            const uint8_t leaves[192], const uint8_t graph[32]) {
    uint8_t bundle[K12_BUNDLE], sha[32];
    k12_bundle_bytes(wire, leaves, bundle);
    k12_sha(bundle, sizeof bundle, sha);
    if (memcmp(graph, sha, 32) || !memcmp(publication, (uint8_t[16]){0}, 16)) return false;
    char name[33];
    k12_hex(publication, 16, name);
    int pubs = k12_private_directory_at(root, "publications");
    if (pubs < 0) return false;
    int batch = k12_private_directory_at(pubs, name);
    close(pubs);
    if (batch < 0) return false;
    int input = k12_private_directory_at(batch, "input");
    int pinned = k12_private_directory_at(batch, "bundle");
    bool ok = input >= 0 && pinned >= 0 && verify_object(input, wire + 21, NULL, 0) &&
              verify_object(pinned, graph, bundle, sizeof bundle);
    if (input >= 0) close(input);
    if (pinned >= 0) close(pinned);
    close(batch);
    return ok;
}
