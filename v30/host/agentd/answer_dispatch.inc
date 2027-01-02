/* Included only in the K17 generation of host.c, after the original PG and
 * permit helpers. This is one action branch of agentd, not a second loop. */
static bool k17_answer_selected(void) { return ctx.kind==5u; }

uint32_t k17_answer_arg(uint32_t index) {
    if (!k17_answer_selected() || !ctx.answer_entered || index>=6) return UINT32_MAX;
    const struct k17_tool_result *r=&ctx.answer_input.tool[index/3u];
    switch (index%3u) {
    case 0: return r->outcome_class;
    case 1: return r->operand;
    default: return r->value;
    }
}

uint32_t k17_answer_byte(uint32_t byte) {
    if (!k17_answer_selected() || !ctx.answer_entered || ctx.answer_record_started || byte>127u
        || ctx.answer_size>=sizeof ctx.answer_bytes) return DENIED;
    ctx.answer_bytes[ctx.answer_size++]=(uint8_t)byte;
    return NEW;
}

static bool k17_answer_witnessed(const struct row *witness) {
    if (ctx.kind==6u) {
        uint8_t precheck[K17_REVIEW_KNOWN_SIZE];
        return k17_review_evidence_encode(ctx.claimed.bytes,ctx.claimed.size,ctx.authorized.bytes,ctx.authorized.size,
            witness->bytes,witness->size,ctx.run_uuid,ctx.answer_entered_ms,3,precheck)==K17_ANSWER_UNKNOWN_SIZE;
    }
    struct k17_answer_inputs input;
    if (!k17_answer_boundary_read(ctx.claimed.bytes,ctx.claimed.size,ctx.authorized.bytes,ctx.authorized.size,
        witness->bytes,witness->size,ctx.run_uuid,ctx.answer_entered_ms,&input)) return false;
    ctx.answer_input=input;
    return true;
}

static uint32_t k17_answer_record_and_settle(const uint8_t *wire,size_t size,bool known) {
    struct k17_answer_db_scope scope;
    memcpy(scope.run,ctx.run_uuid,16);
    memcpy(scope.effect,ctx.claimed.bytes+EFFECT,16);
    struct k17_answer_db_reply reply;
    char record_key[37]="o17-",settle_key[37]="s17-";
    /* Same scoped effect, same original transport keys even after uncertainty.
     * A different result under that identity can only conflict, not rekey. */
    k12_hex(scope.effect,16,record_key+4);
    k12_hex(scope.effect,16,settle_key+4);
    if (!idle(ctx.observer) || !begin(ctx.writer,false)) { ctx.reason="ANSWER_RECORD_BEGIN"; return DENIED; }
    enum k17_answer_db_status saved=k17_answer_db_record(ctx.writer,wire,size,&scope,record_key,&reply);
    if (saved!=K17_ANSWER_DB_NEW) {
        rollback(ctx.writer);
        ctx.reason=saved==K17_ANSWER_DB_CONFLICT ? "ANSWER_RECORD_CONFLICT" : "ANSWER_RECORD_UNVERIFIED";
        return DENIED;
    }
    if (!commit(ctx.writer)) return UNCONFIRMED;
    if (!known) { ctx.reason="ANSWER_BLOCKED_UNKNOWN"; return DENIED; }

    if (!idle(ctx.observer) || !begin(ctx.writer,false)) { ctx.reason="ANSWER_SETTLE_BEGIN"; return DENIED; }
    enum k17_answer_db_status settled=k17_answer_db_settle(ctx.writer,wire,size,&scope,settle_key,&reply);
    if (settled!=K17_ANSWER_DB_NEW) {
        rollback(ctx.writer);
        ctx.reason=settled==K17_ANSWER_DB_CONFLICT ? "ANSWER_SETTLE_CONFLICT" : "ANSWER_SETTLE_UNVERIFIED";
        return DENIED;
    }
    bool confirmed=commit(ctx.writer);
#ifdef K15_TEST_GATE
    if (confirmed && fault("answer-hide-settle-ack")) confirmed=false;
#endif
    if (!confirmed) {
        /* Exact original key, no writer retry. Independent snapshot and
         * byte equality against the result seen before the uncertain COMMIT. */
        struct k17_answer_db_reply recheck;
        if (!begin(ctx.observer,true)) return UNCONFIRMED;
        if (k17_answer_db_settle_readback(ctx.observer,wire,size,&scope,settle_key,&recheck)!=K17_ANSWER_DB_REPLAY
            || recheck.size!=reply.size || memcmp(recheck.bytes,reply.bytes,reply.size)) {
            rollback(ctx.observer); return UNCONFIRMED;
        }
        if (!commit(ctx.observer)) return UNCONFIRMED;
        ctx.answer_ack_readback++;
    }
    ctx.answer_receipts++;
    ctx.reason=ctx.kind==6u ? (wire[117]==4 ? "REVIEW_DENIED" : "REVIEW_SETTLED") : "ANSWER_SETTLED";
    return NEW;
}

static uint32_t k17_answer_missing(void) {
    if ((!k17_answer_selected() && ctx.kind!=6u) || !ctx.answer_entered || ctx.answer_record_started || k15_store_idle()!=NEW) return DENIED;
    ctx.answer_record_started=true;
    wipe(ctx.answer_bytes,sizeof ctx.answer_bytes);
    uint8_t wire[K17_REVIEW_KNOWN_SIZE];
    if (ctx.kind==6u) {
        const size_t n=k17_review_evidence_encode(ctx.claimed.bytes,ctx.claimed.size,ctx.authorized.bytes,ctx.authorized.size,
            ctx.answer_witness.bytes,ctx.answer_witness.size,ctx.run_uuid,ctx.answer_entered_ms,3,wire);
        return n==K17_ANSWER_UNKNOWN_SIZE ? k17_answer_record_and_settle(wire,n,false) : DENIED;
    }
    if (!k17_answer_unknown_evidence(ctx.claimed.bytes,ctx.claimed.size,ctx.authorized.bytes,ctx.authorized.size,
        ctx.answer_witness.bytes,ctx.answer_witness.size,ctx.run_uuid,ctx.answer_entered_ms,wire)) return DENIED;
    return k17_answer_record_and_settle(wire,K17_ANSWER_UNKNOWN_SIZE,false);
}

uint32_t k17_answer_done(uint32_t length) {
    if (!k17_answer_selected() || !ctx.answer_entered || ctx.answer_record_started || !length || length!=ctx.answer_size
        || ctx.sent!=ctx.applied+1 || k15_store_idle()!=NEW) return DENIED;
#ifdef K15_TEST_GATE
    if (fault("answer-unknown")) return k17_answer_missing();
#endif
    uint8_t wire[K17_CANDIDATE_EVIDENCE_MAX];
    ctx.answer_record_started=true;
    const size_t size=k17_candidate_evidence_put(ctx.store,ctx.claimed.bytes,ctx.claimed.size,ctx.authorized.bytes,ctx.authorized.size,
        ctx.answer_witness.bytes,ctx.answer_witness.size,ctx.run_uuid,ctx.answer_entered_ms,ctx.answer_bytes,ctx.answer_size,wire);
    wipe(ctx.answer_bytes,sizeof ctx.answer_bytes);
    if (!size) { ctx.reason="ANSWER_PRIVATE_WRITE_UNCONFIRMED"; return DENIED; }
    ctx.applied++;
    return k17_answer_record_and_settle(wire,size,true);
}

/* A single verified private read after the original permit. The Blood
 * reviewer gets only these bytes: no tool, caller-selected path or SQL port. */
uint32_t k17_review_read(void) {
    if (ctx.kind!=6u || !ctx.answer_entered || ctx.answer_record_started || ctx.answer_size || k15_store_idle()!=NEW) return 0;
    struct k17_candidate candidate;
    if (!k17_review_claim_read(ctx.claimed.bytes,ctx.claimed.size,ctx.run_uuid,ctx.answer_entered_ms,&candidate)
        || candidate.length>sizeof ctx.answer_bytes
        || !k17_candidate_get(ctx.store,&candidate,ctx.answer_bytes,sizeof ctx.answer_bytes)) return 0;
    struct timespec now={0};
    if (clock_gettime(CLOCK_REALTIME,&now) || now.tv_sec<0 || (uint64_t)now.tv_sec>UINT64_MAX/1000u-1
        || !k17_review_claim_read(ctx.claimed.bytes,ctx.claimed.size,ctx.run_uuid,
            (uint64_t)now.tv_sec*1000u+(uint64_t)now.tv_nsec/1000000u,&candidate)) {
        wipe(ctx.answer_bytes,sizeof ctx.answer_bytes);
        return 0;
    }
    ctx.answer_size=candidate.length;
    return candidate.length;
}

uint32_t k17_review_byte(uint32_t index) {
    if (ctx.kind!=6u || !ctx.answer_entered || ctx.answer_record_started || index>=ctx.answer_size) return UINT32_MAX;
    return ctx.answer_bytes[index];
}

uint32_t k17_review_done(uint32_t verdict) {
    if (ctx.kind!=6u || !ctx.answer_entered || ctx.answer_record_started || !ctx.answer_size
        || (verdict!=2 && verdict!=4) || ctx.sent!=ctx.applied+1 || k15_store_idle()!=NEW) return DENIED;
#ifdef K15_TEST_GATE
    if (fault("review-unknown")) return k17_answer_missing();
#endif
    uint8_t wire[K17_REVIEW_KNOWN_SIZE];
    size_t n=k17_review_evidence_encode(ctx.claimed.bytes,ctx.claimed.size,ctx.authorized.bytes,ctx.authorized.size,
        ctx.answer_witness.bytes,ctx.answer_witness.size,ctx.run_uuid,ctx.answer_entered_ms,(uint8_t)verdict,wire);
    wipe(ctx.answer_bytes,sizeof ctx.answer_bytes);
    if (n!=sizeof wire) return DENIED;
    ctx.answer_record_started=true;
    ctx.applied++;
    return k17_answer_record_and_settle(wire,n,true);
}
