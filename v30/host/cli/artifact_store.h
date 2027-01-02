#ifndef PGAGENT_K12_ARTIFACTS_H
#define PGAGENT_K12_ARTIFACTS_H

#include "start_contract.h"

bool k12_static_objects(int root, const struct k12_admission *);
bool k12_publish(int root, const struct k12_request *, const uint8_t bundle[K12_BUNDLE],
                 uint8_t publication[16]);
bool k12_verify_publication(int root, const uint8_t publication[16], const uint8_t wire[K12_REQUEST],
                            const uint8_t leaves[192], const uint8_t graph[32]);

#endif
