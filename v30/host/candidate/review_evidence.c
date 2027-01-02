#include "review_evidence.h"
#include "start_contract.h"

#include <string.h>

/* Fixed K15 header and singleton K14Q body, followed by the exact K17V
 * ReviewOnly offer and candidate descriptor. No tool payload follows it. */
enum { SESSION=5, RUN=21, EFFECT=37, OWNER=53, POINT=69, ORDINAL=77,
       ATTEMPT=81, EPOCH=85, FENCE=93, LEASE=101, DIGEST=109, START=141,
       PUBLICATION=195, GRAPH=211, LEAVES=243, REQLEN=435, REQUEST=439,
       BODY=78, OFFER=5, DESC_LEN=5+K17_REVIEW_OFFER_SIZE,
       DESC=DESC_LEN+4, VERDICT=117 };

static uint64_t u64be(const uint8_t *p) {
    uint64_t n=0;
    for(unsigned i=0;i<8;i++) n=(n<<8)|p[i];
    return n;
}

bool k17_review_claim_read(const uint8_t *claim,size_t size,const uint8_t run[16],uint64_t now_ms,struct k17_candidate *out) {
    static const uint8_t zero[32]={0};
    const size_t fixed=REQUEST+BODY+DESC;
    if (!claim || !run || !out || size<fixed+76 || size>fixed+80 || !now_ms
        || memcmp(claim,"K15C\001",5) || !memcmp(run,zero,16) || memcmp(claim+RUN,run,16)
        || !memcmp(claim+SESSION,zero,16) || !memcmp(claim+EFFECT,zero,16) || !memcmp(claim+OWNER,zero,16)
        || !memcmp(claim+PUBLICATION,zero,16) || u64be(claim+POINT)!=4
        || k12_get_u32(claim+ORDINAL)!=1 || k12_get_u32(claim+ATTEMPT)!=1
        || !u64be(claim+EPOCH) || u64be(claim+EPOCH)>INT64_MAX || u64be(claim+FENCE)!=1
        || u64be(claim+LEASE)>INT64_MAX || now_ms>INT64_MAX/1000u || now_ms*1000u>=u64be(claim+LEASE)) return false;
    if (memcmp(claim+START,"\204\001\120",3) || memcmp(claim+START+19,"\130\040",2) || claim[START+53]!=3) return false;
    uint8_t profile[16],bundle[K12_BUNDLE],sha[32];
    k12_profile_id(claim+LEAVES,profile);
    k12_bundle_bytes(claim+START,claim+LEAVES,bundle); k12_sha(bundle,sizeof bundle,sha);
    if (memcmp(profile,claim+START+3,16) || memcmp(sha,claim+GRAPH,32)) return false;
    const uint8_t *request=claim+REQUEST, *body=request+BODY, *offer=body+OFFER, *descriptor=body+DESC;
    const size_t n=size-fixed;
    if (k12_get_u32(claim+REQLEN)!=size-REQUEST || memcmp(request,"K14Q\001",5) || request[69]!=0
        || k12_get_u32(request+70)!=1 || k12_get_u32(request+74)!=size-REQUEST-BODY
        || memcmp(body,"K17W\001",5) || k12_get_u32(body+DESC_LEN)!=n) return false;
    k12_sha(request,size-REQUEST,sha); if (memcmp(sha,claim+DIGEST,32)) return false;
    k12_sha(offer,K17_REVIEW_OFFER_SIZE,sha); if (memcmp(sha,request+37,32)) return false;
    k12_sha(descriptor,n,sha);
    if (memcmp(offer,"K17V\001",5) || k12_get_u32(offer+5)!=0 || offer[9]!=0 || offer[10]!=2 || u64be(offer+11)!=4
        || k12_get_u32(offer+19)!=sha[0] || memcmp(offer+23,claim+LEAVES+32,32) || memcmp(offer+55,sha,32)
        || !memcmp(offer+87,zero,32) || u64be(offer+119)<=now_ms || u64be(offer+119)>INT64_MAX || offer[127]>1) return false;
    struct k17_candidate id;
    if (!k17_candidate_decode(descriptor,n,&id) || id.epoch!=1 || memcmp(id.run,run,16)
        || !memcmp(id.source_effect,claim+EFFECT,16)) return false;
    *out=id;
    return true;
}

size_t k17_review_evidence_encode(const uint8_t *claim,size_t claim_size,const uint8_t *authorization,size_t authorization_size,
    const uint8_t *witness,size_t witness_size,const uint8_t run[16],uint64_t entered_ms,uint8_t verdict,
    uint8_t out[K17_REVIEW_KNOWN_SIZE]) {
    struct k17_candidate id;
    if (!out || (verdict!=2 && verdict!=3 && verdict!=4) || !authorization || !witness
        || authorization_size!=claim_size || witness_size!=claim_size || !k17_review_claim_read(claim,claim_size,run,entered_ms,&id)
        || memcmp(authorization,"K15A\001",5) || memcmp(claim+5,authorization+5,claim_size-5)
        || memcmp(authorization,witness,authorization_size)) return 0;
    uint8_t packet[K17_REVIEW_KNOWN_SIZE];
    memcpy(packet,verdict==3 ? "K16E\001" : "K17J\001",5);
    memcpy(packet+5,authorization+EFFECT,16);
    memcpy(packet+21,authorization+RUN,16);
    memcpy(packet+37,authorization+POINT,16);
    memcpy(packet+53,authorization+OWNER,16);
    memcpy(packet+69,authorization+EPOCH,16);
    memcpy(packet+85,authorization+DIGEST,32);
    packet[VERDICT]=verdict;
    if (verdict!=3) k12_sha(claim+REQUEST+BODY+DESC,claim_size-(REQUEST+BODY+DESC),packet+118);
    const size_t size=verdict==3 ? K17_ANSWER_UNKNOWN_SIZE : K17_REVIEW_KNOWN_SIZE;
    memcpy(out,packet,size);
    return size;
}
