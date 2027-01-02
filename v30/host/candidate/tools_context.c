#include "tools_context.h"
#include "start_contract.h"

#include <string.h>

static uint64_t u64be(const uint8_t *p) {
    uint64_t v=0;
    for(unsigned i=0;i<8;i++) v=(v<<8)|p[i];
    return v;
}

static bool item_read(const uint8_t *p,uint32_t ordinal,struct k17_tool_result *out) {
    const uint8_t slot=p[4],cls=p[5];
    const uint32_t operand=k12_get_u32(p+6),value=k12_get_u32(p+10);
    if(k12_get_u32(p)!=ordinal || slot!=ordinal+2 || operand>255) return false;
    if(operand>=4) {
        if(cls!=2 || value!=0) return false;
    } else {
        const uint32_t expected=slot==3 ? 0x41000000u+0x1100u*(operand+1) : 0x42000000u+0x1000u*(operand+1);
        if(cls!=1 || value!=expected) return false;
    }
    *out=(struct k17_tool_result){.slot=slot,.outcome_class=cls,.operand=operand,.value=value};
    return true;
}

bool k17_answer_inputs_read(const uint8_t *offer,size_t offer_size,uint32_t offer_id,
    const uint8_t *context,size_t context_size,const uint8_t run[16],const uint8_t model_digest[32],
    uint64_t now_ms,struct k17_answer_inputs *out) {
    static const uint8_t zero_run[16]={0};
    if(!offer || !context || !run || !model_digest || !out || offer_size!=K17_ANSWER_OFFER_SIZE
        || context_size!=K17_TOOLS_CONTEXT_SIZE || !memcmp(run,zero_run,16)) return false;
    if(memcmp(offer,"K17O\001",5) || k12_get_u32(offer+5)!=offer_id || offer[9]!=0 || offer[10]!=0
        || u64be(offer+11)!=3 || memcmp(offer+23,model_digest,32) || u64be(offer+87)>INT64_MAX
        || now_ms>=u64be(offer+87)) return false;
    if(memcmp(context,"K17T\001",5) || memcmp(context+5,run,16) || u64be(context+21)!=2
        || k12_get_u32(context+37)!=2) return false;
    const uint64_t fact=u64be(context+29);
    if(fact<3 || fact>UINT32_MAX || (uint32_t)fact!=k12_get_u32(offer+19)) return false;
    uint8_t digest[32]; k12_sha(context,context_size,digest);
    if(memcmp(digest,offer+55,32)) return false;
    struct k17_answer_inputs copy={.fact_ref=(uint32_t)fact};
    if(!item_read(context+41,1,&copy.tool[0]) || !item_read(context+119,2,&copy.tool[1])) return false;
    *out=copy;
    return true;
}
