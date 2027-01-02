#include "answer_store_port.h"
#include "start_contract.h"

#include <inttypes.h>
#include <stdio.h>
#include <string.h>

/* No raw owner result, paths, SQL chosen by a caller, or reconnect loop. */
enum step { RECORD, SETTLE, READBACK };

static uint64_t u64be(const uint8_t *p) {
    uint64_t n=0;
    for (unsigned i=0;i<8;i++) n=(n<<8)|p[i];
    return n;
}

static bool row(PGresult *r,int columns) {
    return r && PQresultStatus(r)==PGRES_TUPLES_OK && PQntuples(r)==1 && PQnfields(r)==columns;
}

static bool text(PGresult *r,int column,const char *value) {
    return !PQgetisnull(r,0,column) && PQgetlength(r,0,column)==(int)strlen(value)
        && !memcmp(PQgetvalue(r,0,column),value,strlen(value));
}

static bool key_ok(const char *key) {
    if (!key || !*key) return false;
    size_t len=strnlen(key,65);
    if (len>64) return false;
    for (size_t i=0;i<len;i++) {
        char c=key[i];
        if (!((c>='A' && c<='Z') || (c>='a' && c<='z') || (c>='0' && c<='9') || c=='.' || c=='_' || c=='-')) return false;
    }
    return true;
}

static enum k17_answer_db_status transact_step(PGconn *db,const uint8_t *wire,size_t size,
    const struct k17_answer_db_scope *scope,const char *key,struct k17_answer_db_reply *out,enum step which) {
    uint8_t kind=k17_answer_evidence_class(wire,size);
    if (!out || !scope || !key_ok(key) || !kind || memcmp(wire+5,scope->effect,16) || memcmp(wire+21,scope->run,16)
        || (which!=RECORD && kind==3) || !db || PQstatus(db)!=CONNECTION_OK
        || PQisBusy(db) || PQtransactionStatus(db)!=PQTRANS_INTRANS) return K17_ANSWER_DB_REFUSED;

    PGresult *r=PQexec(db,"SHOW transaction_read_only");
    bool mode=row(r,1) && text(r,0,which==READBACK ? "on" : "off");
    if (r) PQclear(r);
    if (!mode || PQtransactionStatus(db)!=PQTRANS_INTRANS) return K17_ANSWER_DB_REFUSED;

    char eid[37],attempt[12],epoch[24],fence[24];
    k12_uuid_print(scope->effect,eid);
    snprintf(attempt,sizeof attempt,"%" PRIu32,k12_get_u32(wire+49));
    snprintf(epoch,sizeof epoch,"%" PRIu64,u64be(wire+69));
    snprintf(fence,sizeof fence,"%" PRIu64,u64be(wire+77));
    if (which==RECORD) {
        const char *p[]={eid,attempt,epoch,fence,(const char *)wire,key};
        const int len[]={0,0,0,0,(int)size,0}, fmt[]={0,0,0,0,1,0};
        r=PQexecParams(db,"SELECT * FROM pgagent_v30.record_outcome_v1($1::uuid,$2::integer,$3::bigint,$4::bigint,$5::bytea,$6::text)",
            6,NULL,p,len,fmt,1);
    } else {
        const char *p[]={eid,attempt,epoch,fence,key};
        r=PQexecParams(db,"SELECT * FROM pgagent_v30.settle_v1($1::uuid,$2::integer,$3::bigint,$4::bigint,$5::text)",
            5,NULL,p,NULL,NULL,1);
    }
    enum k17_answer_db_status status=K17_ANSWER_DB_UNVERIFIED;
    if (row(r,3) && PQtransactionStatus(db)==PQTRANS_INTRANS) {
        if (PQgetisnull(r,0,2) && !PQgetisnull(r,0,1)) {
            if (text(r,0,"conflict")) status=K17_ANSWER_DB_CONFLICT;
            else if (text(r,0,"rejected")) status=K17_ANSWER_DB_REFUSED;
        } else if (!PQgetisnull(r,0,2) && which==READBACK) {
            if (text(r,0,"replay") && text(r,1,"RECEIPT_READBACK")) status=K17_ANSWER_DB_REPLAY;
        } else if (!PQgetisnull(r,0,2) && PQgetisnull(r,0,1)) {
            if (text(r,0,"accepted")) status=K17_ANSWER_DB_NEW;
            else if (text(r,0,"replay")) status=K17_ANSWER_DB_REPLAY;
        }
        if (status==K17_ANSWER_DB_NEW || status==K17_ANSWER_DB_REPLAY) {
            const uint8_t *bytes=(const uint8_t *)PQgetvalue(r,0,2);
            size_t length=(size_t)PQgetlength(r,0,2);
            bool ok=which==RECORD ? k17_answer_record_matches(wire,size,bytes,length)
                                  : k17_answer_settle_matches(wire,size,bytes,length);
            if (ok) {
                struct k17_answer_db_reply reply={.size=length};
                memcpy(reply.bytes,bytes,length);
                *out=reply;
            } else status=K17_ANSWER_DB_UNVERIFIED;
        }
    }
    if (r) PQclear(r);
    return status;
}

enum k17_answer_db_status k17_answer_db_record(PGconn *db,const uint8_t *wire,size_t size,
    const struct k17_answer_db_scope *scope,const char *original_key,struct k17_answer_db_reply *out) {
    return transact_step(db,wire,size,scope,original_key,out,RECORD);
}

enum k17_answer_db_status k17_answer_db_settle(PGconn *db,const uint8_t *wire,size_t size,
    const struct k17_answer_db_scope *scope,const char *original_key,struct k17_answer_db_reply *out) {
    return transact_step(db,wire,size,scope,original_key,out,SETTLE);
}

enum k17_answer_db_status k17_answer_db_settle_readback(PGconn *db,const uint8_t *wire,size_t size,
    const struct k17_answer_db_scope *scope,const char *original_key,struct k17_answer_db_reply *out) {
    return transact_step(db,wire,size,scope,original_key,out,READBACK);
}
