/* Private-fixture component test; no database, real owner, or external I/O. */
#include "answer_evidence.h"
#include "answer_store_port.h"
#include "review_evidence.h"
#include "local_io.h"

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#define CHECK(ok) do { if(!(ok)) { fprintf(stderr,"K17 candidate evidence check line %d failed\n",__LINE__); return 1; } } while(0)

static void u64write(uint8_t *buf,uint64_t n) {
    for(size_t i=8;i>0;i--) { buf[i-1]=(uint8_t)n; n>>=8; }
}

static void boundary(uint8_t *p,const uint8_t run[16]) {
    memcpy(p,"K15C\001",5); p[5]=1; memcpy(p+21,run,16); p[37]=3; p[53]=4;
    u64write(p+69,3); k12_put_u32(p+77,1); k12_put_u32(p+81,1); u64write(p+85,7);
    u64write(p+93,1); u64write(p+101,80000); p[195]=5;
    memset(p+243,0x42,192);
    uint8_t profile[16],input[32],bundle[K12_BUNDLE],local_offer[24]={0},sha[32];
    k12_profile_id(p+243,profile); memset(input,0x43,32);
    struct k12_request start={.mask=3}; memcpy(start.profile,profile,16);
    k12_request_bytes(&start,input,p+141); k12_bundle_bytes(p+141,p+243,bundle); k12_sha(bundle,sizeof bundle,p+211);
    uint8_t *q=p+439, *body=q+78, *offer=body+5,*context=offer+K17_ANSWER_OFFER_SIZE;
    k12_put_u32(p+435,K17_ANSWER_REQUEST_SIZE);
    memcpy(q,"K14Q\001",5); memset(q+5,0x87,32); k12_put_u32(q+70,1); k12_put_u32(q+74,K17_ANSWER_BODY_SIZE);
    memcpy(body,"K17Q\001",5); memcpy(offer,"K17O\001",5); memcpy(context,"K17T\001",5);
    memcpy(local_offer,run,16); local_offer[23]=3; k12_sha(local_offer,sizeof local_offer,sha); k12_put_u32(offer+5,sha[0]);
    u64write(offer+11,3); k12_put_u32(offer+19,8); memcpy(offer+23,p+275,32); u64write(offer+87,120);
    memcpy(context+5,run,16); u64write(context+21,2); u64write(context+29,8); k12_put_u32(context+37,2);
    k12_put_u32(context+41,1); context[45]=3; context[46]=1; k12_put_u32(context+47,0); k12_put_u32(context+51,0x41001100);
    k12_put_u32(context+119,2); context[123]=4; context[124]=2; k12_put_u32(context+125,4); k12_put_u32(context+129,0);
    memset(context+55,0x31,64); memset(context+133,0x32,64);
    k12_sha(context,K17_TOOLS_CONTEXT_SIZE,offer+55); k12_sha(offer,K17_ANSWER_OFFER_SIZE,q+37);
    k12_sha(q,K17_ANSWER_REQUEST_SIZE,p+109);
}

int main(int argc,char **argv) {
    if(argc!=2) return 2;
    int root=k12_private_directory_at(AT_FDCWD,argv[1]);
    CHECK(root>=0 && faccessat(root,"candidates-v1",F_OK,AT_SYMLINK_NOFOLLOW)<0 && errno==ENOENT);
    const uint8_t run[16]={2},other_run[16]={8},actual[]="K17 private canary draft\n";
    uint8_t claim[K17_ANSWER_BOUNDARY_SIZE]={0},auth[K17_ANSWER_BOUNDARY_SIZE],ro[K17_ANSWER_BOUNDARY_SIZE];
    uint8_t evidence[K17_CANDIDATE_EVIDENCE_MAX],again[K17_CANDIDATE_EVIDENCE_MAX],opened[sizeof actual];
    memset(evidence,0x19,sizeof evidence); memset(again,0x19,sizeof again);
    boundary(claim,run); memcpy(auth,claim,sizeof auth); auth[3]='A'; memcpy(ro,auth,sizeof ro);
    struct k17_answer_inputs input={0};
    CHECK(k17_answer_boundary_read(claim,sizeof claim,auth,sizeof auth,ro,sizeof ro,run,79,&input));
    CHECK(input.fact_ref==8 && input.tool[0].slot==3 && input.tool[1].outcome_class==2);
    /* A changed witness or wrong requested scope must never create a file. */
    ro[93]^=1;
    CHECK(!k17_candidate_evidence_put(root,claim,sizeof claim,auth,sizeof auth,ro,sizeof ro,run,79,actual,sizeof actual-1,evidence));
    ro[93]^=1;
    CHECK(!k17_candidate_evidence_put(root,claim,sizeof claim,auth,sizeof auth,ro,sizeof ro,other_run,79,actual,sizeof actual-1,evidence));
    CHECK(!k17_candidate_evidence_put(root,claim,sizeof claim,auth,sizeof auth,ro,sizeof ro,run,80,actual,sizeof actual-1,evidence));
    const uint8_t invalid_utf8[]={0xc0,0xaf};
    static const uint8_t oversized[K17_CANDIDATE_MAX+1u]={0};
    CHECK(!k17_candidate_evidence_put(root,claim,sizeof claim,auth,sizeof auth,ro,sizeof ro,run,79,invalid_utf8,sizeof invalid_utf8,evidence));
    CHECK(!k17_candidate_evidence_put(root,claim,sizeof claim,auth,sizeof auth,ro,sizeof ro,run,79,actual,0,evidence));
    CHECK(!k17_candidate_evidence_put(root,claim,sizeof claim,auth,sizeof auth,ro,sizeof ro,run,79,oversized,sizeof oversized,evidence));
    CHECK(!k17_candidate_evidence_put(-1,claim,sizeof claim,auth,sizeof auth,ro,sizeof ro,run,79,actual,sizeof actual-1,evidence));
    CHECK(!memcmp(evidence,again,sizeof evidence));
    CHECK(faccessat(root,"candidates-v1",F_OK,AT_SYMLINK_NOFOLLOW)<0 && errno==ENOENT);
    size_t size=k17_candidate_evidence_put(root,claim,sizeof claim,auth,sizeof auth,ro,sizeof ro,run,79,actual,sizeof actual-1,evidence);
    CHECK(size==199 && !memcmp(evidence,"K17E\001",5) && evidence[117]==1 && k12_get_u32(evidence+118)==77);
    CHECK(!memcmp(evidence+5,auth+37,16) && !memcmp(evidence+21,run,16) && !memcmp(evidence+37,auth+69,16)
          && !memcmp(evidence+53,auth+53,16) && !memcmp(evidence+69,auth+85,16) && !memcmp(evidence+85,auth+109,32));
    struct k17_candidate id;
    CHECK(k17_candidate_decode(evidence+122,size-122,&id) && id.epoch==1 && id.length==sizeof actual-1);
    CHECK(k17_candidate_get(root,&id,opened,sizeof opened) && !memcmp(opened,actual,id.length));
    for(size_t i=0;i+id.length<=size;i++) CHECK(memcmp(evidence+i,actual,id.length));
    CHECK(k17_candidate_evidence_put(root,claim,sizeof claim,auth,sizeof auth,ro,sizeof ro,run,79,actual,sizeof actual-1,again)==size);
    CHECK(!memcmp(evidence,again,size));
    uint8_t record[K17_ANSWER_RECORD_SIZE]={0},settle[K17_ANSWER_SETTLE_SIZE]={0},unknown[K17_ANSWER_UNKNOWN_SIZE]={0};
    memcpy(record,"K16O\001",5); memcpy(record+5,evidence+5,113); k12_sha(evidence,size,record+118);
    CHECK(k17_answer_record_matches(evidence,size,record,sizeof record));
    record[119]^=1;
    CHECK(!k17_answer_record_matches(evidence,size,record,sizeof record));
    memcpy(settle,"K16R\001",5); memcpy(settle+5,evidence+5,112); k12_sha(evidence,size,settle+117);
    u64write(settle+149,10); u64write(settle+157,4);
    CHECK(k17_answer_settle_matches(evidence,size,settle,sizeof settle));
    u64write(settle+157,5);
    CHECK(!k17_answer_settle_matches(evidence,size,settle,sizeof settle));
    u64write(settle+157,0);
    CHECK(k17_answer_settle_matches(evidence,size,settle,sizeof settle));
    u64write(settle+149,0);
    CHECK(!k17_answer_settle_matches(evidence,size,settle,sizeof settle));
    u64write(settle+149,10);
    again[122+23]=2; /* same-width wrong object epoch, with its own correct SHA */
    k12_sha(again,size,settle+117);
    CHECK(!k17_answer_settle_matches(again,size,settle,sizeof settle));
    CHECK(k17_answer_unknown_evidence(claim,sizeof claim,auth,sizeof auth,ro,sizeof ro,run,79,unknown));
    CHECK(!memcmp(unknown,"K16E\001",5) && !memcmp(unknown+5,evidence+5,112) && unknown[117]==3);
    memcpy(record+5,unknown+5,113); k12_sha(unknown,sizeof unknown,record+118);
    CHECK(k17_answer_record_matches(unknown,sizeof unknown,record,sizeof record));
    struct k17_answer_db_reply db_reply={.bytes={0x51},.size=7};
    const struct k17_answer_db_scope scope={.run={2},.effect={3}};
    CHECK(k17_answer_db_record(NULL,unknown,sizeof unknown,&scope,"original-record",&db_reply)==K17_ANSWER_DB_REFUSED);
    CHECK(k17_answer_db_record(NULL,evidence,size,&scope,"invalid key",&db_reply)==K17_ANSWER_DB_REFUSED);
    CHECK(k17_answer_db_settle(NULL,evidence,size,&scope,"original-settle",&db_reply)==K17_ANSWER_DB_REFUSED);
    CHECK(k17_answer_db_settle_readback(NULL,evidence,size,&scope,"original-settle",&db_reply)==K17_ANSWER_DB_REFUSED);
    CHECK(db_reply.bytes[0]==0x51 && db_reply.size==7);
    k12_sha(unknown,sizeof unknown,settle+117);
    CHECK(!k17_answer_settle_matches(unknown,sizeof unknown,settle,sizeof settle));
    memset(unknown,0,sizeof unknown);
    CHECK(!k17_answer_unknown_evidence(claim,sizeof claim,auth,sizeof auth,ro,sizeof ro,run,80,unknown));
    for(size_t i=0;i<sizeof unknown;i++) CHECK(unknown[i]==0);
    uint8_t review[734]={0},review_auth[734],review_witness[734],verdict[K17_REVIEW_KNOWN_SIZE];
    const size_t desc_size=size-122, review_size=654+desc_size;
    memcpy(review,claim,439); review[37]=6; u64write(review+69,4);
    uint8_t *request=review+439,*body=request+78,*offer=body+5;
    memcpy(request,"K14Q\001",5); memset(request+5,0x42,32); k12_put_u32(request+70,1);
    k12_put_u32(review+435,(uint32_t)(review_size-439)); k12_put_u32(request+74,(uint32_t)(review_size-517));
    memcpy(body,"K17W\001",5); memcpy(offer,"K17V\001",5); offer[10]=2; u64write(offer+11,4);
    memcpy(offer+23,review+275,32); k12_sha(evidence+122,desc_size,offer+55); k12_put_u32(offer+19,offer[55]);
    memset(offer+87,0x65,32); u64write(offer+119,100); offer[127]=1;
    k12_put_u32(body+133,(uint32_t)desc_size); memcpy(body+137,evidence+122,desc_size);
    k12_sha(offer,K17_REVIEW_OFFER_SIZE,request+37); k12_sha(request,review_size-439,review+109);
    memcpy(review_auth,review,review_size); review_auth[3]='A'; memcpy(review_witness,review_auth,review_size);
    struct k17_candidate c;
    CHECK(k17_review_claim_read(review,review_size,run,79,&c) && c.length==id.length && !memcmp(c.digest,id.digest,32));
    CHECK(!k17_review_claim_read(review,review_size,other_run,79,&c));
    CHECK(k17_review_evidence_encode(review,review_size,review_auth,review_size,review_witness,review_size,run,79,2,verdict)==150);
    CHECK(!memcmp(verdict,"K17J\001",5) && verdict[117]==2 && verdict[5]==6 && !memcmp(verdict+118,offer+55,32));
    memcpy(settle+5,verdict+5,112); k12_sha(verdict,sizeof verdict,settle+117); u64write(settle+157,5);
    CHECK(k17_answer_settle_matches(verdict,sizeof verdict,settle,sizeof settle));
    CHECK(k17_review_evidence_encode(review,review_size,review_auth,review_size,review_witness,review_size,run,79,4,verdict)==150);
    k12_sha(verdict,sizeof verdict,settle+117);
    CHECK(!k17_answer_settle_matches(verdict,sizeof verdict,settle,sizeof settle));
    u64write(settle+157,0);
    CHECK(k17_answer_settle_matches(verdict,sizeof verdict,settle,sizeof settle));
    CHECK(k17_review_evidence_encode(review,review_size,review_auth,review_size,review_witness,review_size,run,79,3,verdict)==118);
    CHECK(!k17_answer_settle_matches(verdict,118,settle,sizeof settle));
    review_witness[93]^=1;
    CHECK(!k17_review_evidence_encode(review,review_size,review_auth,review_size,review_witness,review_size,run,79,2,verdict));
    CHECK(close(root)==0);
    puts("K17 evidence: private readback, recorded identity and known settlement verified");
    return 0;
}
