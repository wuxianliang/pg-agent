#ifndef PGAGENT_K12_IO_H
#define PGAGENT_K12_IO_H

#include "start_contract.h"
#include <sys/socket.h>
#include <sys/un.h>

bool k12_peer(int fd);
bool k12_socket_address(const char *path, struct sockaddr_un *address);
bool k12_timeouts(int fd);
bool k12_read_exact(int fd, void *buf, size_t size);
bool k12_write_exact(int fd, const void *buf, size_t size);
uint8_t *k12_read_message(int fd, size_t maximum, size_t *size);
bool k12_write_message(int fd, const void *buf, size_t size);
uint8_t *k12_read_file_at(int dir, const char *path, size_t max, bool private_file, size_t *size);
int k12_private_directory_at(int dir, const char *name);

#endif
