/* Pure component test, deliberately not the K1.7 product gate. */
#include "tools_context.h"
#include "start_contract.h"

#include <stdio.h>
#include <string.h>

#define CHECK(ok) do { if(!(ok)) { fprintf(stderr,"K17 context check line %d failed\n",__LINE__); return 1; } } while(0)

static void digest_offer(uint8_t *offer,const uint8_t *ctx) {
    k12_sha(ctx,K17_TOOLS_CONTEXT_SIZE,offer+55);
}

int main(void) {
    uint8_t offer[K17_ANSWER_OFFER_SIZE]={0};
    uint8_t ctx[K17_TOOLS_CONTEXT_SIZE]={0};
    const uint8_t run[16]={0x2f},model[32]={0x42};
    memcpy(offer,"K17O\001",5); k12_put_u32(offer+5,37);
    offer[18]=3; k12_put_u32(offer+19,15); memcpy(offer+23,model,32); offer[94]=80;
    memcpy(ctx,"K17T\001",5); memcpy(ctx+5,run,16); ctx[28]=2; ctx[36]=15; ctx[40]=2;
    k12_put_u32(ctx+41,1); ctx[45]=3; ctx[46]=1; k12_put_u32(ctx+47,2); k12_put_u32(ctx+51,0x41003300u);
    k12_put_u32(ctx+119,2); ctx[123]=4; ctx[124]=2; k12_put_u32(ctx+125,9);
    /* Independent vectors carry nonzero identities but no draft bytes. */
    memset(ctx+55,0x87,64); memset(ctx+133,0x76,64); digest_offer(offer,ctx);

    struct k17_answer_inputs input={0};
    CHECK(k17_answer_inputs_read(offer,sizeof offer,37,ctx,sizeof ctx,run,model,79,&input));
    CHECK(input.fact_ref==15 && input.tool[0].slot==3 && input.tool[0].operand==2 && input.tool[0].value==0x41003300u);
    CHECK(input.tool[1].slot==4 && input.tool[1].outcome_class==2 && input.tool[1].operand==9 && input.tool[1].value==0);
    CHECK(!k17_answer_inputs_read(offer,sizeof offer,37,ctx,sizeof ctx,run,model,80,&input));
    CHECK(!k17_answer_inputs_read(offer,sizeof offer,38,ctx,sizeof ctx,run,model,79,&input));
    CHECK(!k17_answer_inputs_read(offer,sizeof offer,37,ctx,sizeof ctx-1,run,model,79,&input));
    const uint8_t other[16]={0x38},other_model[32]={0x41};
    CHECK(!k17_answer_inputs_read(offer,sizeof offer,37,ctx,sizeof ctx,other,model,79,&input));
    CHECK(!k17_answer_inputs_read(offer,sizeof offer,37,ctx,sizeof ctx,run,other_model,79,&input));
    ctx[105]^=1;
    CHECK(!k17_answer_inputs_read(offer,sizeof offer,37,ctx,sizeof ctx,run,model,79,&input));
    ctx[105]^=1;
    /* Rebind the digest for malformed projections: hash equality alone
       must not pass wrong ordinals or a made-up success. */
    ctx[122]=1; digest_offer(offer,ctx);
    CHECK(!k17_answer_inputs_read(offer,sizeof offer,37,ctx,sizeof ctx,run,model,79,&input)); ctx[122]=2;
    ctx[124]=1; digest_offer(offer,ctx);
    CHECK(!k17_answer_inputs_read(offer,sizeof offer,37,ctx,sizeof ctx,run,model,79,&input)); ctx[124]=2;
    ctx[36]=16; digest_offer(offer,ctx);
    CHECK(!k17_answer_inputs_read(offer,sizeof offer,37,ctx,sizeof ctx,run,model,79,&input));
    CHECK(input.fact_ref==15 && input.tool[0].value==0x41003300u && input.tool[1].outcome_class==2);
    puts("K17 context: exact bindings, ordinal order, known error slot, deadline verified");
    return 0;
}
