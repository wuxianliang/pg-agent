#ifndef PGAGENT_K17_TOOLS_CONTEXT_H
#define PGAGENT_K17_TOOLS_CONTEXT_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define K17_TOOLS_CONTEXT_SIZE 197u
#define K17_ANSWER_OFFER_SIZE 95u

struct k17_tool_result {
    uint8_t slot;
    uint8_t outcome_class;
    uint32_t operand;
    uint32_t value;
};

struct k17_answer_inputs {
    uint32_t fact_ref;
    struct k17_tool_result tool[2];
};

/* Pure, bounded parse for the trusted host. Match the exact stored offer,
 * actual model pin, current run and local deadline. This does not authenticate
 * the DB or issue a permit. On failure output is left untouched. No text. */
bool k17_answer_inputs_read(const uint8_t *offer, size_t offer_size, uint32_t offer_id,
    const uint8_t *context, size_t context_size, const uint8_t run[16], const uint8_t model_digest[32],
    uint64_t now_ms, struct k17_answer_inputs *out);

#endif
