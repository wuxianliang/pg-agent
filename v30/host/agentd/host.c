/* Trusted synchronous libpq port for the Blood K1.5 dispatcher. No owner
 * implementation, policy selection, general SQL, or alternate execution loop. */
#include "k15.h" /* emitted from the pinned Blood build */
#include "artifact_store.h"
#include "local_io.h"
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <libpq-fe.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

#define FRAME_FIXED 439u
#define REQUEST_MAX 8192u
#define FRAME_MAX (FRAME_FIXED + REQUEST_MAX)
#define ASK_OFFSET 78u
#define RUN_LIMIT 8u

enum { SID=5, RUN=21, EFFECT=37, OWNER=53, ORDINAL=77, ATTEMPT=81, EPOCH=85, FENCE=93,
       DIGEST=109, START=141, PUBLICATION=195, GRAPH=211, LEAVES=243, REQLEN=435 };
enum { DENIED=0, NEW=1, EMPTY=2, HISTORICAL=3, UNCONFIRMED=4 };

struct row {
    uint8_t bytes[FRAME_MAX];
    size_t size;
};
struct observation {
    char effect[37], request_sha[65];
    uint32_t ordinal, kind, input, value, business;
    int writer_state, observer_state;
};
struct dispatcher {
    PGconn *writer, *observer;
    int store;
    const char *run;
    uint8_t run_uuid[16];
    const char *reason;
    struct row claimed, authorized;
    char auth_key[65], sqlstate[6];
    bool committed, witnessed;
    uint32_t kind, operand, sent, applied, errors;
    struct observation observations[RUN_LIMIT];
    int emit_writer, emit_observer;
#ifdef K15_TEST_GATE
    const char *fault;
#endif
};
/* One trusted host, one invocation thread. No C owner call surface. */
static struct dispatcher ctx;

static void wipe(void *ptr,size_t n) {
    volatile uint8_t *v=ptr;
    for (size_t i=0;i<n;i++) v[i]=0;
}
static bool healthy(PGconn *db) { return db && PQstatus(db)==CONNECTION_OK; }
static bool idle(PGconn *db) { return healthy(db) && PQtransactionStatus(db)==PQTRANS_IDLE && !PQisBusy(db); }
static bool tag(PGresult *r,const char *want) {
    return r && PQresultStatus(r)==PGRES_COMMAND_OK && !strcmp(PQcmdStatus(r),want);
}
static bool command(PGconn *db,const char *sql,const char *want) {
    PGresult *r=PQexec(db,sql);
    bool ok=tag(r,want);
    if (r) PQclear(r);
    return ok;
}
static bool begin(PGconn *db,bool read_only) {
    if (!idle(db) || !command(db,read_only ? "BEGIN ISOLATION LEVEL READ COMMITTED READ ONLY" :
                    "BEGIN ISOLATION LEVEL READ COMMITTED READ WRITE","BEGIN")) return false;
    if (read_only || command(db,"SET LOCAL synchronous_commit=on","SET")) return true;
    if (healthy(db)) (void)command(db,"ROLLBACK","ROLLBACK");
    return false;
}
static bool commit(PGconn *db) {
    PGresult *r=PQexec(db,"COMMIT");
    bool ok=tag(r,"COMMIT") && idle(db);
    if (!ok) {
        ctx.reason="COMMIT_UNCONFIRMED";
        const char *state=r ? PQresultErrorField(r,PG_DIAG_SQLSTATE) : NULL;
        if (tag(r,"ROLLBACK") && idle(db)) ctx.reason="COMMIT_ROLLBACK_TAG";
        else ctx.reason=state && idle(db) ? "COMMIT_REFUSED" : "COMMIT_UNCONFIRMED";
        if (state && strlen(state)==5 && strspn(state,"0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ")==5)
            memcpy(ctx.sqlstate,state,5);
    }
    if (r) PQclear(r);
    return ok;
}
static void rollback(PGconn *db) {
    if (healthy(db) && (PQtransactionStatus(db)==PQTRANS_INTRANS || PQtransactionStatus(db)==PQTRANS_INERROR))
        (void)command(db,"ROLLBACK","ROLLBACK");
}
static bool col(PGresult *r,int i,const char *s) {
    return !PQgetisnull(r,0,i) && PQgetlength(r,0,i)==(int)strlen(s) && !memcmp(PQgetvalue(r,0,i),s,strlen(s));
}
static uint32_t receipt(PGresult *r,struct row *out) {
    out->size=0;
    if (!r || PQresultStatus(r)!=PGRES_TUPLES_OK || PQntuples(r)!=1 || PQnfields(r)!=3) return DENIED;
    if (col(r,0,"rejected") || col(r,0,"conflict")) return col(r,1,"NO_READY") ? EMPTY : DENIED;
    uint32_t kind=col(r,0,"accepted") ? NEW : col(r,0,"replay") ? HISTORICAL : DENIED;
    int n=PQgetlength(r,0,2);
    if (kind==DENIED || PQgetisnull(r,0,2) || n<(int)FRAME_FIXED || n>(int)FRAME_MAX) return DENIED;
    memcpy(out->bytes,PQgetvalue(r,0,2),(size_t)n);
    out->size=(size_t)n;
    return kind;
}
static void key(char out[65],char op) {
    uint8_t raw[16];
    arc4random_buf(raw,sizeof raw);
    out[0]=op;
    out[1]='-';
    k12_hex(raw,sizeof raw,out+2);
}
static uint64_t get64(const uint8_t *p) {
    uint64_t n=0;
    for (int i=0;i<8;i++) n=(n<<8)|p[i];
    return n;
}
static bool matches_identity(const struct row *a,const struct row *c) {
    return a->size==c->size && !memcmp(a->bytes,"K15A\001",5) && !memcmp(c->bytes,"K15C\001",5)
        && !memcmp(a->bytes+5,c->bytes+5,a->size-5);
}
#ifdef K15_TEST_GATE
static bool fault(const char *name) { return !strcmp(ctx.fault,name); }
#endif

uint32_t k15_store_claim(void) {
    ctx.claimed.size=ctx.authorized.size=0;
    ctx.committed=ctx.witnessed=false;
    ctx.kind=UINT32_MAX;
    ctx.operand=UINT32_MAX;
    if (!idle(ctx.observer) || !begin(ctx.writer,false)) { ctx.reason="CLAIM_BEGIN"; return DENIED; }
    char req[65]; key(req,'c');
    const char *values[]={ctx.run,req};
    PGresult *r=PQexecParams(ctx.writer,"SELECT * FROM pgagent_v30.claim_effect_v1($1::uuid,$2::text)",
                             2,NULL,values,NULL,NULL,1);
    uint32_t s=receipt(r,&ctx.claimed);
    if (r) PQclear(r);
    if (s!=NEW) {
        rollback(ctx.writer);
        ctx.reason=s==EMPTY ? "NO_READY" : "CLAIM_REFUSED";
        return s==EMPTY && idle(ctx.writer) ? EMPTY : DENIED;
    }
    if (!commit(ctx.writer)) return UNCONFIRMED;
    ctx.reason="CLAIM_COMMITTED";
    return NEW;
}

uint32_t k15_store_verify(void) {
    const uint8_t *b=ctx.claimed.bytes;
    ctx.reason="ARTIFACT_OR_FRAME";
    if (ctx.claimed.size<FRAME_FIXED || memcmp(b,"K15C\001",5) || memcmp(b+RUN,ctx.run_uuid,16)
        || k12_get_u32(b+ATTEMPT)!=1 || !get64(b+EPOCH) || !get64(b+FENCE)) return DENIED;
    uint32_t ord=k12_get_u32(b+ORDINAL), n=k12_get_u32(b+REQLEN);
    if (ord<1 || ord>2 || n<ASK_OFFSET || n>REQUEST_MAX || ctx.claimed.size!=FRAME_FIXED+(size_t)n) return DENIED;
    const uint8_t *query=b+FRAME_FIXED;
    const uint8_t *body=query+ASK_OFFSET;
    uint8_t sha[32];
    k12_sha(query,n,sha);
    if (memcmp(b+DIGEST,sha,32) || memcmp(query,"K14Q\001",5) || k12_get_u32(query+70)!=ord
        || k12_get_u32(query+74)!=n-ASK_OFFSET) return DENIED;
    struct k12_admission allow={0};
    memcpy(allow.session,b+SID,16);
    memcpy(allow.profile,b+START+3,16);
    memcpy(allow.leaves,b+LEAVES,192);
    allow.ceiling=b[START+53];
    uint8_t pid[16]; k12_profile_id(allow.leaves,pid);
    if (allow.ceiling>3 || memcmp(pid,allow.profile,16) || !k12_static_objects(ctx.store,&allow)
        || !k12_verify_publication(ctx.store,b+PUBLICATION,b+START,b+LEAVES,b+GRAPH)) return DENIED;
    uint32_t body_len=n-ASK_OFFSET;
    if (query[69]==0) {
        if (ord!=1 || body_len!=97 || memcmp(body,"K13O\001",5) || body[9]!=0 || body[10]!=0 || memcmp(body+23,b+LEAVES+32,32)) return DENIED;
        uint8_t input_material[37]={'K','1','2','I',1};
        memcpy(input_material+5,b+START+21,32);
        k12_sha(input_material,sizeof input_material,sha);
        if (memcmp(body+55,sha,32)) return DENIED;
        ctx.kind=0; ctx.operand=sha[0];
    } else if (query[69]==1 && body_len>=65) {
        uint32_t slot=body[4], arg_len=k12_get_u32(body+37);
        if ((slot!=3 && slot!=4) || !(allow.ceiling & (1u<<(slot-3))) || k12_get_u32(body)!=ord
            || memcmp(body+5,b+LEAVES+32*(slot-1),32) || arg_len>4096 || arg_len!=body_len-65) return DENIED;
        ctx.kind=slot; ctx.operand=arg_len ? body[41] : 255;
    } else { return DENIED; }
    ctx.reason="REQUEST_VERIFIED";
    return NEW;
}

static PGresult *authorization(PGconn *db) {
    const uint8_t *row=ctx.claimed.bytes;
    char eid[37],num[12],epoch[24],fence[24];
    k12_uuid_print(row+EFFECT,eid);
    snprintf(num,sizeof num,"%" PRIu32,k12_get_u32(row+ATTEMPT));
    snprintf(epoch,sizeof epoch,"%" PRIu64,get64(row+EPOCH));
    snprintf(fence,sizeof fence,"%" PRIu64,get64(row+FENCE));
    const char *p[]={eid,num,epoch,fence,(const char *)row+FRAME_FIXED,ctx.auth_key};
    const int len[]={0,0,0,0,(int)(ctx.claimed.size-FRAME_FIXED),0};
    const int fmt[]={0,0,0,0,1,0};
    return PQexecParams(db,"SELECT * FROM pgagent_v30.authorize_once_v1($1::uuid,$2::integer,$3::bigint,$4::bigint,$5::bytea,$6::text)",
                        6,NULL,p,len,fmt,1);
}

uint32_t k15_store_authorize(void) {
    ctx.reason="AUTH_BEGIN";
    if (!idle(ctx.observer) || !begin(ctx.writer,false)) return DENIED;
    key(ctx.auth_key,'a');
#ifdef K15_TEST_GATE
    /* Empty result before authorization: exercise the real Blood deny path. */
    if (fault("empty-auth")) { rollback(ctx.writer); ctx.reason="AUTH_EMPTY"; return EMPTY; }
#endif
    PGresult *r=authorization(ctx.writer);
    uint32_t s=receipt(r,&ctx.authorized);
    if (r) PQclear(r);
    if (s!=NEW || !matches_identity(&ctx.authorized,&ctx.claimed)) {
        rollback(ctx.writer);
        ctx.reason=s==HISTORICAL ? "AUTH_REPLAY" : "AUTH_REFUSED";
        return DENIED;
    }
#ifdef K15_TEST_GATE
    if (fault("precommit")) { ctx.reason="AUTH_NOT_COMMITTED"; return UNCONFIRMED; }
    if (fault("abort-commit-tag")) {
        PGresult *injected=PQexec(ctx.writer,"SELECT 1 / 0");
        if (injected) PQclear(injected);
        if (PQtransactionStatus(ctx.writer)!=PQTRANS_INERROR) { ctx.reason="FAULT_SETUP_FAILED"; return DENIED; }
    }
#endif
    if (!commit(ctx.writer)) return UNCONFIRMED;
#ifdef K15_TEST_GATE
    if (fault("hide-commit")) { ctx.authorized.size=0; ctx.reason="COMMIT_ACK_UNAVAILABLE"; return UNCONFIRMED; }
#endif
    ctx.committed=true;
    ctx.reason="AUTH_COMMITTED";
    return NEW;
}

uint32_t k15_store_observe(void) {
    ctx.reason="OBSERVE_BEGIN";
    bool readonly=true;
#ifdef K15_TEST_GATE
    if (fault("observer-readwrite")) readonly=false;
#endif
    if (!idle(ctx.writer) || !begin(ctx.observer,readonly)) return DENIED;
    PGresult *mode=PQexec(ctx.observer,"SHOW transaction_read_only");
    bool ro=mode && PQresultStatus(mode)==PGRES_TUPLES_OK && PQntuples(mode)==1 && PQnfields(mode)==1 && col(mode,0,"on");
    if (mode) PQclear(mode);
    if (!ro) { rollback(ctx.observer); ctx.reason="OBSERVE_NOT_READONLY"; return DENIED; }
    PGresult *r=authorization(ctx.observer);
    struct row replay;
    uint32_t state=receipt(r,&replay);
    bool live=state==HISTORICAL && col(r,1,"LIVE_WITNESS");
    if (r) PQclear(r);
#ifdef K15_TEST_GATE
    if (fault("observer-mismatch") && replay.size>OWNER) replay.bytes[OWNER]^=1;
#endif
    if (!live || replay.size!=ctx.authorized.size || memcmp(replay.bytes,ctx.authorized.bytes,replay.size)) {
        rollback(ctx.observer); ctx.reason="OBSERVE_MISMATCH"; return DENIED;
    }
    if (!commit(ctx.observer)) return UNCONFIRMED;
#ifdef K15_TEST_GATE
    if (fault("writer-nonidle") && !begin(ctx.writer,true)) return DENIED;
    if (fault("observer-nonidle") && !begin(ctx.observer,true)) return DENIED;
#endif
    ctx.witnessed=true;
    ctx.reason="OBSERVED_AUTHORIZATION";
    return NEW;
}

uint32_t k15_store_idle(void) {
    ctx.emit_writer=(int)PQtransactionStatus(ctx.writer);
    ctx.emit_observer=(int)PQtransactionStatus(ctx.observer);
    if (!idle(ctx.writer) || !idle(ctx.observer)) { ctx.reason="ACTIVE_CONNECTION"; return DENIED; }
    return NEW;
}
uint32_t k15_owner_kind(void) { return ctx.kind; }
uint32_t k15_owner_arg(void) { return ctx.operand; }
uint32_t k15_owner_window(void) {
#ifdef K15_TEST_GATE
    if (fault("pause-owner")) {
        fprintf(stderr,"K15_WINDOW %d %d\n",PQbackendPID(ctx.writer),PQbackendPID(ctx.observer)); fflush(stderr);
        if (getchar()!='G') { ctx.reason="GATE_WINDOW_REFUSED"; return DENIED; }
    }
    if (fault("enter-nonidle") && !begin(ctx.writer,true)) return DENIED;
    if (fault("lease-clock-cutoff")) memset(ctx.authorized.bytes+101,0,8); /* force only the final clock guard */
#endif
    return NEW;
}
uint32_t k15_owner_enter(void) {
    if (!ctx.committed || !ctx.witnessed || ctx.sent!=ctx.applied || ctx.sent>=RUN_LIMIT || k15_store_idle()!=NEW) return DENIED;
    struct timespec now={0};
    if (clock_gettime(CLOCK_REALTIME,&now) || now.tv_sec<0 || (uint64_t)now.tv_sec>UINT64_MAX/1000000u-1
        || (uint64_t)now.tv_sec*1000000u+(uint64_t)now.tv_nsec/1000u>=get64(ctx.authorized.bytes+101)) {
        ctx.reason="PERMIT_EXPIRED";
        return DENIED;
    }
    ctx.committed=ctx.witnessed=false;
    struct observation *o=&ctx.observations[ctx.sent++];
    k12_uuid_print(ctx.claimed.bytes+EFFECT,o->effect);
    k12_hex(ctx.claimed.bytes+DIGEST,32,o->request_sha);
    o->ordinal=k12_get_u32(ctx.claimed.bytes+ORDINAL);
    o->kind=ctx.kind; o->input=ctx.operand;
    o->writer_state=ctx.emit_writer; o->observer_state=ctx.emit_observer;
    return NEW;
}
uint32_t k15_owner_result(uint32_t value,uint32_t business_error) {
    /* Called only after the Blood owner returns; an entered action and an
     * observed completion are separate, and neither is a receipt. */
#ifdef K15_TEST_GATE
    if (fault("drop-local-result")) { ctx.reason="LOCAL_RESULT_UNAVAILABLE"; return DENIED; }
#endif
    if (ctx.sent!=ctx.applied+1 || business_error>1) return DENIED;
    struct observation *o=&ctx.observations[ctx.applied++];
    o->value=value; o->business=business_error;
    ctx.errors+=business_error;
    ctx.reason="LOCAL_RESULT";
    ctx.authorized.size=0;
    return NEW;
}

static PGconn *connect_pg(const char *directory,const char *port,const char *db,const char *login,const char *secret_path) {
    if (directory[0]!='/' || !strlen(port) || strlen(port)>5 || strspn(port,"0123456789")!=strlen(port)) return NULL;
    int dir=k12_private_directory_at(AT_FDCWD,directory);
    if (dir<0) return NULL;
    close(dir);
    size_t n=0;
    uint8_t *raw=k12_read_file_at(AT_FDCWD,secret_path,128,true,&n);
    if (!raw) return NULL;
    if (!n || memchr(raw,0,n)) { wipe(raw,n); free(raw); return NULL; }
    char password[129]; memcpy(password,raw,n); password[n]=0;
    wipe(raw,n); free(raw);
    const char *keys[]={"host","port","user","dbname","password","passfile","connect_timeout","require_auth","sslmode","gssencmode","options",NULL};
    const char *values[]={directory,port,login,db,password,"/dev/null","3","scram-sha-256","disable","disable",
        "-c search_path=pg_catalog,pg_temp -c statement_timeout=4500 -c lock_timeout=2500",NULL};
    PGconn *c=PQconnectdbParams(keys,values,0);
    wipe(password,sizeof password);
    if (!idle(c) || PQserverVersion(c)!=180004 || PQlibVersion()!=180004) { if(c) PQfinish(c); return NULL; }
    struct sockaddr_un peer={0}; socklen_t len=sizeof peer;
    char path[sizeof peer.sun_path];
    int i=snprintf(path,sizeof path,"%s/.s.PGSQL.%s",directory,port);
    if (i<0 || (size_t)i>=sizeof path || getpeername(PQsocket(c),(struct sockaddr *)&peer,&len) ||
        peer.sun_family!=AF_UNIX || strncmp(peer.sun_path,path,sizeof path)) { PQfinish(c); return NULL; }
    return c;
}

extern char **environ;
static bool scrub_pg(void) {
    for (size_t i=0;environ[i];) {
        const char *entry=environ[i],*at=strchr(entry,'=');
        if (!at || strncmp(entry,"PG",2)) { ++i; continue; }
        char *name=strndup(entry,(size_t)(at-entry));
        if (!name) return false;
        int r=unsetenv(name); free(name);
        if (r) return false;
    }
    return true;
}
static int lock_sender(int root) {
    int fd=openat(root,"agentd.k15.lock",O_CREAT|O_RDWR|O_CLOEXEC|O_NOFOLLOW,0600);
    if (fd<0) return -1;
    struct stat st;
    if (fstat(fd,&st) || !S_ISREG(st.st_mode) || st.st_uid!=geteuid() || (st.st_mode&0777)!=0600
        || st.st_nlink!=1 || flock(fd,LOCK_EX|LOCK_NB)) { close(fd); return -1; }
    return fd;
}
static void report(uint32_t code,int trap) {
    printf("{\"status\":%" PRIu32 ",\"code\":\"%s\",\"trap\":%d,\"sends\":%" PRIu32
           ",\"effects\":%" PRIu32 ",\"business_errors\":%" PRIu32 ",\"receipts\":0,\"writer_status\":%d,\"observer_status\":%d,\"sqlstate\":\"%s\",\"results\":[",
           code,ctx.reason,trap,ctx.sent,ctx.applied,ctx.errors,ctx.emit_writer,ctx.emit_observer,ctx.sqlstate);
    for (uint32_t i=0;i<ctx.sent;i++) {
        const struct observation *o=&ctx.observations[i];
        printf("%s{\"effect\":\"%s\",\"request_sha256\":\"%s\",\"ordinal\":%" PRIu32 ",\"kind\":%" PRIu32
               ",\"operand\":%" PRIu32 ",\"value\":%" PRIu32 ",\"business_error\":%" PRIu32
               ",\"completed\":%s,\"writer_status\":%d,\"observer_status\":%d}",i ? "," : "",o->effect,o->request_sha,o->ordinal,o->kind,
               o->input,o->value,o->business,i<ctx.applied ? "true" : "false",o->writer_state,o->observer_state);
    }
    puts("]}");
}
int main(int argc,char **argv) {
#ifdef K15_TEST_GATE
    if (argc!=9 && argc!=10) return 2;
    ctx.fault=argc==10 ? argv[9] : "none";
#else
    if (argc!=9) return 2;
#endif
    if (!scrub_pg() || !k12_uuid_parse(argv[2],ctx.run_uuid) || strlen(argv[8])!=1 || argv[8][0]<'1' || argv[8][0]>'8') return 2;
    umask(0077);
    signal(SIGPIPE,SIG_IGN);
    ctx.reason="BOOT"; ctx.run=argv[2]; ctx.emit_writer=-1; ctx.emit_observer=-1;
    ctx.store=k12_private_directory_at(AT_FDCWD,argv[1]);
    if (ctx.store<0) return 2;
    int instance=k12_private_directory_at(AT_FDCWD,argv[3]);
    const int lock=instance<0 ? -1 : lock_sender(instance);
    if (instance>=0) close(instance);
    if (lock<0) { ctx.reason="SENDER_LOCK"; report(2,0); close(ctx.store); return 1; }
    ctx.writer=connect_pg(argv[3],argv[4],argv[5],argv[6],argv[7]);
    ctx.observer=connect_pg(argv[3],argv[4],argv[5],argv[6],argv[7]);
    uint32_t status=2; int trap=0;
    if (ctx.writer && ctx.observer && PQbackendPID(ctx.writer)!=PQbackendPID(ctx.observer) && !blood_thread_enter()) {
        status=k15_run((uint32_t)(argv[8][0]-'0'));
        trap=blood_last_trap_code(); blood_thread_leave();
        if (trap) { status=18; ctx.reason="BLOOD_TRAP"; }
    }
#ifdef K15_TEST_GATE
    if (fault("precommit") && ctx.writer && PQtransactionStatus(ctx.writer)==PQTRANS_INTRANS) {
        fprintf(stderr,"K15_UNCOMMITTED %d %d\n",PQbackendPID(ctx.writer),PQbackendPID(ctx.observer)); fflush(stderr);
        (void)getchar();
    }
    if ((fault("writer-nonidle") || fault("observer-nonidle") || fault("enter-nonidle")) && status==15) {
        fprintf(stderr,"K15_NONIDLE %d %d\n",PQbackendPID(ctx.writer),PQbackendPID(ctx.observer)); fflush(stderr);
        (void)getchar();
    }
#endif
    rollback(ctx.writer); rollback(ctx.observer);
    if (ctx.writer) PQfinish(ctx.writer);
    if (ctx.observer) PQfinish(ctx.observer);
    report(status,trap);
    close(lock); close(ctx.store);
    return status ? 1 : 0;
}
