/* Private K1.6 evidence/settlement conduit. It has no owner invocation API,
 * scheduling state, external provider, or file-backed receipt. */
#include "local_io.h"
#include <fcntl.h>
#include <inttypes.h>
#include <libpq-fe.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

#define MAX_INPUT 128u
#define MAX_REPLY 165u

static void secret_zero(void *p,size_t n) {
    volatile uint8_t *bytes=p;
    for(size_t i=0;i<n;i++) bytes[i]=0;
}
static bool idle(PGconn *db) { return db && PQstatus(db)==CONNECTION_OK && PQtransactionStatus(db)==PQTRANS_IDLE && !PQisBusy(db); }
static bool command_tag(PGresult *r,const char *want) {
    return r && PQresultStatus(r)==PGRES_COMMAND_OK && !strcmp(PQcmdStatus(r),want);
}
static bool command(PGconn *db,const char *sql,const char *want) {
    PGresult *r=PQexec(db,sql);
    bool ok=command_tag(r,want);
    if(r) PQclear(r);
    return ok;
}
static void rollback(PGconn *c) {
    if(PQstatus(c)==CONNECTION_OK && (PQtransactionStatus(c)==PQTRANS_INTRANS || PQtransactionStatus(c)==PQTRANS_INERROR))
        (void)command(c,"ROLLBACK","ROLLBACK");
}
static PGconn *connect_pg(const char *directory,const char *port,const char *database,const char *login,const char *secret_path) {
    if(directory[0]!='/' || !strlen(port) || strlen(port)>5 || strspn(port,"0123456789")!=strlen(port)) return NULL;
    int where=k12_private_directory_at(AT_FDCWD,directory);
    if(where<0) return NULL;
    close(where);
    size_t n=0;
    uint8_t *raw=k12_read_file_at(AT_FDCWD,secret_path,128,true,&n);
    if(!raw) return NULL;
    if(!n || memchr(raw,0,n)) { secret_zero(raw,n); free(raw); return NULL; }
    char password[129]; memcpy(password,raw,n); password[n]=0;
    secret_zero(raw,n); free(raw);
    const char *keys[]={"host","port","user","dbname","password","passfile","connect_timeout","require_auth","sslmode","gssencmode","options",NULL};
    const char *values[]={directory,port,login,database,password,"/dev/null","3","scram-sha-256","disable","disable",
        "-c search_path=pg_catalog,pg_temp -c statement_timeout=5500 -c lock_timeout=3500",NULL};
    PGconn *c=PQconnectdbParams(keys,values,0);
    secret_zero(password,sizeof password);
    if(!idle(c) || PQserverVersion(c)!=180004 || PQlibVersion()!=180004) { if(c) PQfinish(c); return NULL; }
    struct sockaddr_un peer={0}; socklen_t len=sizeof peer;
    char path[sizeof peer.sun_path]; int i=snprintf(path,sizeof path,"%s/.s.PGSQL.%s",directory,port);
    if(i<0 || (size_t)i>=sizeof path || getpeername(PQsocket(c),(struct sockaddr *)&peer,&len) ||
       peer.sun_family!=AF_UNIX || strncmp(peer.sun_path,path,sizeof peer.sun_path)) { PQfinish(c); return NULL; }
    return c;
}
extern char **environ;
static bool scrub_pg(void) {
    for(size_t i=0;environ[i];) {
        const char *p=environ[i],*eq=strchr(p,'=');
        if(!eq || strncmp(p,"PG",2)) { ++i; continue; }
        char *name=strndup(p,(size_t)(eq-p));
        if(!name) return false;
        int rc=unsetenv(name); free(name);
        if(rc) return false;
    }
    return true;
}
static uint64_t get64(const uint8_t *p) {
    uint64_t n=0;
    for(int i=0;i<8;i++) n=(n<<8)|p[i];
    return n;
}
static bool read_until_eof(uint8_t *b,size_t *n) {
    *n=fread(b,1,MAX_INPUT+1,stdin);
    return !ferror(stdin) && *n<=MAX_INPUT;
}
static bool text_cell(PGresult *r,int c,char *s,size_t max) {
    if(PQgetisnull(r,0,c)) { s[0]=0; return true; }
    int n=PQgetlength(r,0,c);
    if(n<=0 || (size_t)n>=max || memchr(PQgetvalue(r,0,c),0,(size_t)n)) return false;
    memcpy(s,PQgetvalue(r,0,c),(size_t)n); s[n]=0;
    return strspn(s,"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_")==strlen(s);
}
static void emit(const char *status,const char *code,const uint8_t *frame,size_t n) {
    char out[2*MAX_REPLY+1];
    if(n) k12_hex(frame,n,out); else out[0]=0;
    printf("{\"status\":\"%s\",\"code\":\"%s\",\"frame\":\"%s\"}\n",status,code,out);
}
static bool exact(const uint8_t *f,size_t n,const char *magic,size_t expected,const uint8_t *identity) {
    return n==expected && !memcmp(f,magic,5) && (!identity || !memcmp(f+5,identity+5,112));
}

int main(int argc,char **argv) {
    /* OP KEY SOCKETDIR PORT DB EXECUTION_LOGIN SECRET_FILE; bounded binary stdin. */
#ifdef K16_TEST_GATE
    if(argc!=8 && !(argc==9 && !strcmp(argv[8],"drop-settle-ack") && !strcmp(argv[1],"settle"))) return 2;
#else
    if(argc!=8) return 2;
#endif
    if(!scrub_pg() || !k12_key_valid((const uint8_t *)argv[2],strlen(argv[2]))) return 2;
    umask(0077);
    const bool identify=!strcmp(argv[1],"identity"), observed=!strcmp(argv[1],"ingest"), witness=!strcmp(argv[1],"read");
    const bool record=observed||!strcmp(argv[1],"record");
    if(!identify && !record && !witness && strcmp(argv[1],"settle")) return 2;
    uint8_t input[MAX_INPUT+1],frame[MAX_REPLY]; size_t n=0, frame_n=0;
    if(!read_until_eof(input,&n)) return 2;
    if((identify && n!=20) || (observed && (n!=68 || memcmp(input,"K16L\001",5) || input[66]>1 || input[67]>1)) ||
       (record && !observed && ((n!=118 && n!=128) || memcmp(input,"K16E\001",5)))
       || (!identify && !record && (n!=117 || memcmp(input,"K16I\001",5)))) return 2;
    const uint8_t *eid=identify ? input : input+5;
    uint32_t num=observed ? 1u : k12_get_u32(input+(identify ? 16 : 49));
    uint64_t epoch=(identify||observed) ? 0 : get64(input+69), fence=(identify||observed) ? 0 : get64(input+77);
    if(!num || num>INT32_MAX || (!identify && !observed && (!epoch || epoch>INT64_MAX || !fence || fence>INT64_MAX))) return 2;
    char id[37],attempt[12],ep[24],ff[24];
    k12_uuid_print(eid,id); snprintf(attempt,sizeof attempt,"%" PRIu32,num);
    PGconn *db=connect_pg(argv[3],argv[4],argv[5],argv[6],argv[7]);
    if(!db) { emit("rejected","CONNECT",NULL,0); return 1; }
    const bool readonly=identify||witness;
    const char *status="rejected", *error="TRANSACTION";
    char pg_status[24],pg_code[64];
    if(!command(db,readonly ? "BEGIN ISOLATION LEVEL READ COMMITTED READ ONLY" : "BEGIN ISOLATION LEVEL READ COMMITTED READ WRITE","BEGIN")) goto finish;
    if(!readonly && !command(db,"SET LOCAL synchronous_commit=on","SET")) goto finish;
    const char *iv[]={id,attempt};
    if(observed) {
        PGresult *lookup=PQexecParams(db,"SELECT * FROM pgagent_v30.settlement_identity_v1($1::uuid,$2::int)",2,NULL,iv,NULL,NULL,1);
        const uint8_t *tuple=lookup && PQresultStatus(lookup)==PGRES_TUPLES_OK && PQntuples(lookup)==1 && PQnfields(lookup)==3 &&
            !PQgetisnull(lookup,0,2) && PQgetlength(lookup,0,2)==117 ? (const uint8_t *)PQgetvalue(lookup,0,2) : NULL;
        if(!tuple || memcmp(tuple,"K16I\001",5) || memcmp(tuple+5,eid,16) || memcmp(tuple+45,input+53,4)
           || k12_get_u32(tuple+49)!=1 || memcmp(tuple+85,input+21,32)) {
            if(lookup) PQclear(lookup);
            error="OBSERVATION_IDENTITY"; goto finish;
        }
        const uint8_t cls=input[67] ? (uint8_t)(1+input[66]) : 3;
        uint8_t known[10]; memcpy(known,input+57,9); known[9]=1;
        memcpy(input,"K16E\001",5); memcpy(input+5,tuple+5,112); input[117]=cls;
        if(cls!=3) memcpy(input+118,known,sizeof known);
        n=cls==3 ? 118u : 128u;
        epoch=get64(input+69); fence=get64(input+77);
        PQclear(lookup);
    }
    snprintf(ep,sizeof ep,"%" PRIu64,epoch); snprintf(ff,sizeof ff,"%" PRIu64,fence);
    const char *rv[]={id,attempt,ep,ff,(const char *)input,argv[2]};
    const int rl[]={0,0,0,0,(int)n,0}, rf[]={0,0,0,0,1,0};
    const char *sv[]={id,attempt,ep,ff,argv[2]};
    PGresult *r=identify ? PQexecParams(db,"SELECT * FROM pgagent_v30.settlement_identity_v1($1::uuid,$2::int)",2,NULL,iv,NULL,NULL,1) :
        record ? PQexecParams(db,"SELECT * FROM pgagent_v30.record_outcome_v1($1::uuid,$2::int,$3::bigint,$4::bigint,$5::bytea,$6::text)",6,NULL,rv,rl,rf,1) :
                 PQexecParams(db,"SELECT * FROM pgagent_v30.settle_v1($1::uuid,$2::int,$3::bigint,$4::bigint,$5::text)",5,NULL,sv,NULL,NULL,1);
    error="REPLY_SHAPE";
    if(!r || PQresultStatus(r)!=PGRES_TUPLES_OK || PQntuples(r)!=1 || PQnfields(r)!=3
        || !text_cell(r,0,pg_status,sizeof pg_status) || !text_cell(r,1,pg_code,sizeof pg_code)) { if(r) PQclear(r); goto finish; }
    if(!strcmp(pg_status,"conflict") || !strcmp(pg_status,"rejected")) {
        PQclear(r); status=pg_status; error=pg_code; goto finish;
    }
    if((strcmp(pg_status,"replay") && strcmp(pg_status,"accepted")) || (witness && (strcmp(pg_status,"replay") || strcmp(pg_code,"RECEIPT_READBACK")))) {
        PQclear(r); goto finish;
    }
    const int count=PQgetlength(r,0,2);
    if(PQgetisnull(r,0,2) || count<0 || count>(int)MAX_REPLY) { PQclear(r); goto finish; }
    frame_n=(size_t)count; memcpy(frame,PQgetvalue(r,0,2),frame_n); PQclear(r);
    if(!(identify ? exact(frame,frame_n,"K16I\001",117,NULL) && !memcmp(frame+5,eid,16) && k12_get_u32(frame+49)==num :
         record ? exact(frame,frame_n,"K16O\001",150,input) : exact(frame,frame_n,"K16R\001",165,input))) goto finish;
    if(record) {
        uint8_t digest[32]; k12_sha(input,n,digest);
        if(frame[117]!=input[117] || memcmp(frame+118,digest,32)) goto finish;
    }
    r=PQexec(db,"COMMIT");
    const bool committed=command_tag(r,"COMMIT") && idle(db);
    if(!committed) {
        const char *sqlstate=r ? PQresultErrorField(r,PG_DIAG_SQLSTATE) : NULL;
        bool refused=idle(db) && (command_tag(r,"ROLLBACK") || (sqlstate && strlen(sqlstate)==5));
        if(refused && sqlstate && strspn(sqlstate,"0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ")==5) {
            memcpy(pg_code,sqlstate,5); pg_code[5]=0;
            error=pg_code;
        } else error=refused ? "COMMIT_REFUSED" : "COMMIT_UNCONFIRMED";
        status=refused ? "rejected" : "in_doubt";
        if(r) PQclear(r);
        goto finish;
    }
    PQclear(r);
#ifdef K16_TEST_GATE
    if(argc==9) { status="in_doubt"; error="ACK_UNAVAILABLE"; goto finish; }
#endif
    emit(pg_status,pg_code,frame,frame_n);
    PQfinish(db);
    return 0;
finish:
    rollback(db);
    emit(status,error,NULL,0);
    PQfinish(db);
    return !strcmp(status,"in_doubt") ? 3 : 1;
}
