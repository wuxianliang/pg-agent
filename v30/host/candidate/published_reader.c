#include "published_reader.h"
#include "start_contract.h"

#include <stdlib.h>
#include <string.h>
#include <time.h>

static bool idle(PGconn *db) {
    return db && PQstatus(db)==CONNECTION_OK && !PQisBusy(db) && PQtransactionStatus(db)==PQTRANS_IDLE;
}

static bool sealed_descriptor(PGconn *db, const uint8_t run[16], uint8_t out[K17_DESCRIPTOR_MAX], size_t *out_size) {
    if (!idle(db)) return false;
    char id[37];
    k12_uuid_print(run,id);
    const char *params[]={id};
    PGresult *r=PQexecParams(db,
        "SELECT stream_epoch,seq,public_frame FROM pgagent_v30.public_stream_v1 "
        "WHERE run_id=$1::uuid ORDER BY stream_epoch,seq LIMIT 3",1,NULL,params,NULL,NULL,1);
    bool ok=false;
    static const uint8_t one[8]={0,0,0,0,0,0,0,1}, two[8]={0,0,0,0,0,0,0,2};
    if (!idle(db) || !r || PQresultStatus(r)!=PGRES_TUPLES_OK || PQntuples(r)!=2 || PQnfields(r)!=3) goto end;
    for (int i=0;i<2;i++) {
        if (PQgetlength(r,i,0)!=8 || PQgetlength(r,i,1)!=8
            || memcmp(PQgetvalue(r,i,0),one,8) || memcmp(PQgetvalue(r,i,1),i==0 ? one : two,8)) goto end;
    }
    size_t n=(size_t)PQgetlength(r,0,2);
    if (n<9 || n>9+K17_DESCRIPTOR_MAX || PQgetlength(r,1,2)!=69) goto end;
    const uint8_t *a=(const uint8_t *)PQgetvalue(r,0,2), *z=(const uint8_t *)PQgetvalue(r,1,2);
    uint8_t hash[32];
    if (memcmp(a,"K17P\001",5) || k12_get_u32(a+5)!=n-9 || memcmp(z,"K17Z\001",5)
        || memcmp(z+5,run,16) || memcmp(z+21,one,8) || memcmp(z+29,two,8)) goto end;
    k12_sha(a,n,hash);
    if (memcmp(z+37,hash,32)) goto end;
    memcpy(out,a+9,n-9);
    *out_size=n-9;
    ok=true;
end:
    if (r) PQclear(r);
    return ok;
}

static void erase(void *mem,size_t size) {
    volatile uint8_t *p=mem;
    for (size_t i=0;i<size;i++) p[i]=0;
}

bool k17_check_publish_artifact(PGconn *owner,int root,const uint8_t run[16],unsigned point) {
    enum { DESCRIPTOR=125 };
    struct timespec began={0}, now={0};
    if (!run || (point!=4 && point!=5) || !idle(owner) || clock_gettime(CLOCK_MONOTONIC,&began)) return false;
    char rid[37],pno[2]={(char)('0'+point),0};
    k12_uuid_print(run,rid);
    const char *params[]={rid,pno,NULL};
    PGresult *r=PQexecParams(owner,"SELECT pgagent_v30.publish_check_target_v1($1::uuid,$2::bigint)",
        2,NULL,params,NULL,NULL,1);
    if (!r) return false;
    bool result=false;
    uint8_t target[DESCRIPTOR+K17_DESCRIPTOR_MAX];
    int n=0;
    if (idle(owner) && PQresultStatus(r)==PGRES_TUPLES_OK && PQntuples(r)==1 && PQnfields(r)==1) {
        n=PQgetlength(r,0,0);
        if (n>=DESCRIPTOR+76 && n<=DESCRIPTOR+80) memcpy(target,PQgetvalue(r,0,0),(size_t)n);
        else n=0;
    }
    PQclear(r);
    const uint8_t point_bytes[8]={0,0,0,0,0,0,0,(uint8_t)point};
    struct k17_candidate id;
    if (n==0 || memcmp(target,"K17B\001",5) || memcmp(target+5,run,16) || memcmp(target+21,point_bytes,8)
        || k12_get_u32(target+29)<1 || k12_get_u32(target+29)>2 || k12_get_u32(target+121)!=(unsigned)(n-DESCRIPTOR)
        || !k17_candidate_decode(target+DESCRIPTOR,(size_t)(n-DESCRIPTOR),&id) || id.epoch!=1 || memcmp(id.run,run,16)) return false;
    uint8_t *scratch=malloc(id.length);
    if (!scratch) return false;
    bool verified=k17_candidate_get(root,&id,scratch,id.length);
    erase(scratch,id.length);
    free(scratch);
    if (!verified || !idle(owner) || clock_gettime(CLOCK_MONOTONIC,&now) || now.tv_sec<began.tv_sec
        || now.tv_sec-began.tv_sec>5 || (now.tv_sec-began.tv_sec==5 && now.tv_nsec>=began.tv_nsec)) return false;
    const int sizes[]={0,0,n},formats[]={0,0,1};
    params[2]=(const char *)target;
    r=PQexecParams(owner,"SELECT pgagent_v30.record_publish_check_v1($1::uuid,$2::bigint,$3::bytea)",
        3,NULL,params,sizes,formats,1);
    if (r) {
        result=idle(owner) && PQresultStatus(r)==PGRES_TUPLES_OK && PQntuples(r)==1 && PQnfields(r)==1
            && PQgetlength(r,0,0)==1 && *(const uint8_t *)PQgetvalue(r,0,0)==1;
        PQclear(r);
    }
    return result;
}

size_t k17_published_read(PGconn *db, int root, const uint8_t run[16], uint8_t *out, size_t capacity) {
    uint8_t first[K17_DESCRIPTOR_MAX], again[K17_DESCRIPTOR_MAX];
    size_t n=0, m=0;
    struct k17_candidate id;
    if (!run || !out || !sealed_descriptor(db,run,first,&n) || !k17_candidate_decode(first,n,&id)
        || id.epoch!=1 || memcmp(id.run,run,16) || id.length>capacity) return 0;
    uint8_t *temp=malloc(id.length);
    if (!temp) return 0;
    /* SQL is complete and idle before the private read. Repeat the exact
     * authorized projection after the I/O, before releasing any bytes. */
    bool ok=k17_candidate_get(root,&id,temp,id.length)
        && sealed_descriptor(db,run,again,&m) && n==m && !memcmp(first,again,n);
    if (ok) memcpy(out,temp,id.length);
    erase(temp,id.length);
    free(temp);
    return ok ? id.length : 0;
}
