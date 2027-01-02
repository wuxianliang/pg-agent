#include "answer_evidence.h"
#include "start_contract.h"

#include <string.h>

/* K15C/A use the frozen host/agentd payload. Use fixed widths and reject
 * trailing material, rather than interpreting caller-selected offsets. */
enum {
    SESSION=5, RUN=21, EFFECT=37, OWNER=53, POINT=69, ORDINAL=77,
    ATTEMPT=81, OWNER_EPOCH=85, FENCE=93, LEASE=101, REQUEST_DIGEST=109,
    START=141, PUBLICATION=195, GRAPH=211, LEAVES=243, REQUEST_LENGTH=435,
    REQUEST=439, BODY=78, OFFER=5, CONTEXT=5+K17_ANSWER_OFFER_SIZE,
    K17E_TAG=117, K17E_LENGTH=118, K17E_DESCRIPTOR=122
};

static uint64_t u64be(const uint8_t *bytes) {
    uint64_t v=0;
    for (unsigned i=0;i<8;i++) v=(v<<8)|bytes[i];
    return v;
}

bool k17_answer_claim_read(const uint8_t *claim,size_t claim_size,const uint8_t expected_run[16],
    uint64_t entered_ms,struct k17_answer_inputs *out) {
    static const uint8_t zeros[16]={0};
    if (!claim || !expected_run || !out || !entered_ms || claim_size!=K17_ANSWER_BOUNDARY_SIZE
        || memcmp(claim,"K15C\001",5)) return false;
    if (!memcmp(expected_run,zeros,16) || !memcmp(claim+SESSION,zeros,16) || memcmp(claim+RUN,expected_run,16)
        || !memcmp(claim+EFFECT,zeros,16) || !memcmp(claim+OWNER,zeros,16) || !memcmp(claim+PUBLICATION,zeros,16)) return false;
    if (u64be(claim+POINT)!=3 || k12_get_u32(claim+ORDINAL)!=1 || k12_get_u32(claim+ATTEMPT)!=1
        || !u64be(claim+OWNER_EPOCH) || u64be(claim+OWNER_EPOCH)>INT64_MAX || u64be(claim+FENCE)!=1
        || u64be(claim+LEASE)>INT64_MAX || entered_ms>INT64_MAX/1000 || entered_ms*1000>=u64be(claim+LEASE)) return false;
    if (memcmp(claim+START,"\204\001\120",3) || memcmp(claim+START+19,"\130\040",2) || claim[START+53]!=3) return false;
    uint8_t bundle[K12_BUNDLE],profile[16],actual[32];
    k12_profile_id(claim+LEAVES,profile);
    if (memcmp(profile,claim+START+3,16)) return false;
    k12_bundle_bytes(claim+START,claim+LEAVES,bundle); k12_sha(bundle,sizeof bundle,actual);
    if (memcmp(actual,claim+GRAPH,32) || k12_get_u32(claim+REQUEST_LENGTH)!=K17_ANSWER_REQUEST_SIZE) return false;
    const uint8_t *q=claim+REQUEST;
    if (memcmp(q,"K14Q\001",5) || q[69]!=0 || k12_get_u32(q+70)!=1 || k12_get_u32(q+74)!=K17_ANSWER_BODY_SIZE) return false;
    const uint8_t *body=q+BODY;
    if (memcmp(body,"K17Q\001",5)) return false;
    k12_sha(q,K17_ANSWER_REQUEST_SIZE,actual);
    if (memcmp(actual,claim+REQUEST_DIGEST,32)) return false;
    k12_sha(body+OFFER,K17_ANSWER_OFFER_SIZE,actual);
    if (memcmp(actual,q+37,32)) return false;
    /* The local ID is derived from the committed run and p3, independently
     * of the descriptor's echo. No caller-accessible override. */
    uint8_t local_offer[24]={0};
    memcpy(local_offer,claim+RUN,16); local_offer[23]=3;
    k12_sha(local_offer,sizeof local_offer,actual);
    return k17_answer_inputs_read(body+OFFER,K17_ANSWER_OFFER_SIZE,actual[0],body+CONTEXT,K17_TOOLS_CONTEXT_SIZE,
        claim+RUN,claim+LEAVES+32,entered_ms,out);
}

bool k17_answer_boundary_read(const uint8_t *claim,size_t claim_size,
    const uint8_t *authorization,size_t authorization_size,
    const uint8_t *witness,size_t witness_size,const uint8_t expected_run[16],
    uint64_t entered_ms,struct k17_answer_inputs *out) {
    if (!claim || !authorization || !witness || claim_size!=K17_ANSWER_BOUNDARY_SIZE
        || authorization_size!=claim_size || witness_size!=claim_size
        || memcmp(authorization,"K15A\001",5) || memcmp(claim+5,authorization+5,claim_size-5)
        || memcmp(authorization,witness,authorization_size)) return false;
    return k17_answer_claim_read(claim,claim_size,expected_run,entered_ms,out);
}

/* Reorder the already verified K15 tuple exactly as K16I, excluding
 * enrollment session and lease. Lease only gates owner invocation. */
static void identity_out(uint8_t *wire,const uint8_t *authorization) {
    memcpy(wire+5,authorization+EFFECT,16);
    memcpy(wire+21,authorization+RUN,16);
    memcpy(wire+37,authorization+POINT,16);
    memcpy(wire+53,authorization+OWNER,16);
    memcpy(wire+69,authorization+OWNER_EPOCH,16);
    memcpy(wire+85,authorization+REQUEST_DIGEST,32);
}

size_t k17_candidate_evidence_put(int root,const uint8_t *claim,size_t claim_size,
    const uint8_t *authorization,size_t authorization_size,
    const uint8_t *witness,size_t witness_size,const uint8_t expected_run[16],
    uint64_t entered_ms,const uint8_t *actual,size_t actual_size,
    uint8_t out[K17_CANDIDATE_EVIDENCE_MAX]) {
    struct k17_answer_inputs input;
    if (!out || !actual || actual_size<1 || actual_size>K17_CANDIDATE_MAX ||
        !k17_answer_boundary_read(claim,claim_size,authorization,authorization_size,witness,witness_size,expected_run,entered_ms,&input)) return 0;
    struct k17_candidate id;
    if (!k17_candidate_put(root,authorization+RUN,1,authorization+EFFECT,actual,actual_size,&id)) return 0;
    uint8_t descriptor[K17_DESCRIPTOR_MAX];
    const size_t n=k17_candidate_encode(&id,descriptor);
    if (!n) return 0;
    uint8_t tmp[K17_CANDIDATE_EVIDENCE_MAX];
    memcpy(tmp,"K17E\001",5);
    identity_out(tmp,authorization);
    tmp[K17E_TAG]=1;
    k12_put_u32(tmp+K17E_LENGTH,(uint32_t)n);
    memcpy(tmp+K17E_DESCRIPTOR,descriptor,n);
    memcpy(out,tmp,K17E_DESCRIPTOR+n);
    return K17E_DESCRIPTOR+n;
}

bool k17_answer_unknown_evidence(const uint8_t *claim,size_t claim_size,
    const uint8_t *authorization,size_t authorization_size,
    const uint8_t *witness,size_t witness_size,const uint8_t expected_run[16],
    uint64_t entered_ms,uint8_t out[K17_ANSWER_UNKNOWN_SIZE]) {
    struct k17_answer_inputs input;
    if (!out || !k17_answer_boundary_read(claim,claim_size,authorization,authorization_size,
        witness,witness_size,expected_run,entered_ms,&input)) return false;
    uint8_t tmp[K17_ANSWER_UNKNOWN_SIZE];
    memcpy(tmp,"K16E\001",5);
    identity_out(tmp,authorization);
    tmp[K17E_TAG]=3;
    memcpy(out,tmp,sizeof tmp);
    return true;
}

uint8_t k17_answer_evidence_class(const uint8_t *wire,size_t size) {
    static const uint8_t zeros[16]={0};
    if (!wire || size<K17_ANSWER_UNKNOWN_SIZE || !memcmp(wire+5,zeros,16) || !memcmp(wire+21,zeros,16)
        || k12_get_u32(wire+45)!=1 || k12_get_u32(wire+49)!=1
        || !memcmp(wire+53,zeros,16) || !u64be(wire+69) || u64be(wire+69)>INT64_MAX || u64be(wire+77)!=1) return 0;
    uint64_t point=u64be(wire+37);
    if (point!=3 && point!=4) return 0;
    if (size==K17_ANSWER_UNKNOWN_SIZE) return !memcmp(wire,"K16E\001",5) && wire[K17E_TAG]==3 ? 3 : 0;
    if (point==4) {
        uint8_t verdict=wire[K17E_TAG];
        return size==150 && !memcmp(wire,"K17J\001",5) && (verdict==2 || verdict==4) ? verdict : 0;
    }
    if (size<K17E_DESCRIPTOR+76 || size>K17E_DESCRIPTOR+80 || memcmp(wire,"K17E\001",5) || wire[K17E_TAG]!=1
        || k12_get_u32(wire+K17E_LENGTH)!=size-K17E_DESCRIPTOR) return 0;
    struct k17_candidate id;
    if (!k17_candidate_decode(wire+K17E_DESCRIPTOR,size-K17E_DESCRIPTOR,&id) || id.epoch!=1
        || memcmp(id.source_effect,wire+5,16) || memcmp(id.run,wire+21,16)) return 0;
    return 1;
}

bool k17_answer_record_matches(const uint8_t *wire,size_t wire_size,const uint8_t *reply,size_t reply_size) {
    uint8_t tag=k17_answer_evidence_class(wire,wire_size), hash[32];
    if (!tag || !reply || reply_size!=K17_ANSWER_RECORD_SIZE || memcmp(reply,"K16O\001",5)
        || memcmp(reply+5,wire+5,112) || reply[117]!=tag) return false;
    k12_sha(wire,wire_size,hash);
    return !memcmp(reply+118,hash,sizeof hash);
}

bool k17_answer_settle_matches(const uint8_t *wire,size_t wire_size,const uint8_t *reply,size_t reply_size) {
    uint8_t tag=k17_answer_evidence_class(wire,wire_size),hash[32];
    if (!tag || tag==3 || !reply || reply_size!=K17_ANSWER_SETTLE_SIZE || memcmp(reply,"K16R\001",5)
        || memcmp(reply+5,wire+5,112)) return false;
    uint64_t seq=u64be(reply+149), next=u64be(reply+157);
    if (!seq || seq>INT64_MAX || (next!=0 && (tag==4 || next!=u64be(wire+37)+1))) return false;
    k12_sha(wire,wire_size,hash);
    return !memcmp(reply+117,hash,sizeof hash);
}
