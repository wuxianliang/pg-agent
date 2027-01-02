#include "artifact_store.h"
#include "local_io.h"

#include <errno.h>
#include <fcntl.h>
#include <libpq-fe.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

struct db_reply {
    uint8_t code;
    uint8_t internal[K12_INTERNAL];
};

static bool sql_is(PGresult *p, int row, int column, const char *want) {
    return !PQgetisnull(p, row, column) && !strcmp(PQgetvalue(p, row, column), want);
}

static struct db_reply from_pg(PGresult *res) {
    struct db_reply reply = {.code=K12_ABORTED};
    if (!res || PQresultStatus(res) != PGRES_TUPLES_OK || PQntuples(res) != 1 || PQnfields(res) != 3) return reply;
    if (sql_is(res,0,0,"accepted") || sql_is(res,0,0,"replay")) {
        if (!PQgetisnull(res,0,2) && PQgetlength(res,0,2) == K12_INTERNAL) {
            memcpy(reply.internal, PQgetvalue(res,0,2), K12_INTERNAL);
            reply.code = 0;
        }
    } else if (sql_is(res,0,0,"conflict") && sql_is(res,0,1,"CONFLICT")) reply.code=K12_CONFLICT;
    else if (sql_is(res,0,0,"rejected")) {
        if (sql_is(res,0,1,"ABSENT")) reply.code=9; /* private preflight result */
        else if (sql_is(res,0,1,"UNAVAILABLE")) reply.code=K12_UNAVAILABLE;
        else if (sql_is(res,0,1,"INVALID_REQUEST")) reply.code=K12_INVALID;
        else if (sql_is(res,0,1,"POLICY_DENIED")) reply.code=K12_POLICY_DENIED;
        else if (sql_is(res,0,1,"ARTIFACT_BLOCKED")) reply.code=K12_ARTIFACT_BLOCKED;
        else if (sql_is(res,0,1,"ACTIVE_RUN")) reply.code=K12_ACTIVE_RUN;
    }
    return reply;
}

static struct db_reply status_result(PGconn *db, const char *sid, const char *key) {
    const char *params[] = {sid,key};
    PGresult *res = PQexecParams(db,"SELECT * FROM pgagent_v30.status_v1($1::uuid,$2::text)",2,NULL,params,NULL,NULL,1);
    struct db_reply reply = from_pg(res);
    if (res) PQclear(res);
    if (PQtransactionStatus(db) != PQTRANS_IDLE) reply.code=K12_ABORTED;
    return reply;
}

static bool command_ok(PGconn *db, const char *sql) {
    PGresult *res = PQexec(db,sql);
    bool ok = res && PQresultStatus(res) == PGRES_COMMAND_OK;
    if (res) PQclear(res);
    return ok;
}

static struct db_reply start_result(PGconn *db, const char *sid, const char *key, const uint8_t envelope[K12_ENVELOPE]) {
    struct db_reply aborted = {.code=K12_ABORTED};
    if (!command_ok(db,"BEGIN ISOLATION LEVEL READ COMMITTED; SET LOCAL synchronous_commit=on")) {
        if (PQstatus(db)==CONNECTION_OK) command_ok(db,"ROLLBACK");
        return aborted;
    }
    const char *params[] = {sid,key,(const char *)envelope};
    const int lengths[] = {0,0,K12_ENVELOPE}, formats[] = {0,0,1};
    PGresult *res = PQexecParams(db,"SELECT * FROM pgagent_v30.start_v1($1::uuid,$2::text,$3::bytea)",
                                 3,NULL,params,lengths,formats,1);
#ifdef K12_TEST_GATE
    const char *failed = res ? PQresultErrorField(res,PG_DIAG_SQLSTATE) : NULL;
    if (failed) fprintf(stderr,"start_sqlstate=%.5s backend=%d\n",failed,PQbackendPID(db));
#endif
    struct db_reply reply = from_pg(res);
    if (res) PQclear(res);
    if (reply.code) {
        if (!command_ok(db,"ROLLBACK") || PQtransactionStatus(db)!=PQTRANS_IDLE) return aborted;
        return reply;
    }
    res = PQexec(db,"COMMIT");
    bool committed = res && PQresultStatus(res)==PGRES_COMMAND_OK && !strcmp(PQcmdStatus(res),"COMMIT") &&
                     PQstatus(db)==CONNECTION_OK && PQtransactionStatus(db)==PQTRANS_IDLE;
    if (!committed) {
        const char *state = res ? PQresultErrorField(res,PG_DIAG_SQLSTATE) : NULL;
        bool refused = state && PQstatus(db)==CONNECTION_OK && PQtransactionStatus(db)==PQTRANS_IDLE;
#ifdef K12_TEST_GATE
        if (refused && !strcmp(state,"P1201")) fprintf(stderr,"late_commit_sqlstate=P1201 backend=%d\n",PQbackendPID(db));
#endif
        reply.code = refused ? K12_ABORTED : K12_IN_DOUBT;
    }
    if (res) PQclear(res);
    return reply;
}

static bool result_shape(const struct db_reply *reply, const struct k12_admission *a) {
    const uint8_t *p = reply->internal;
    return !memcmp(p,"K12R\001",5) && p[21]==1 && !memcmp(p+22,"\204\001\120",3) &&
           !memcmp(p+25,a->profile,16) && !memcmp(p+41,"\130\040",2) &&
           p[75]<=3 && (p[75] & a->ceiling)==p[75];
}

static uint8_t handle_request(PGconn *db, int root, const struct k12_admission *a,
                              const struct k12_request *r, uint8_t out[K12_REPLY]) {
    if (memcmp(a->session,r->session,16)) return K12_UNAVAILABLE;
    char sid[37];
    k12_uuid_print(r->session,sid);
    struct db_reply reply=status_result(db,sid,r->key);
    if (reply.code && reply.code!=9) return reply.code;
    if (!reply.code && !result_shape(&reply,a)) return K12_ARTIFACT_BLOCKED;
    if (r->op==K12_START) {
        if (memcmp(a->profile,r->profile,16) || (r->mask & a->ceiling)!=r->mask) return K12_POLICY_DENIED;
        uint8_t input_sha[32], wire[K12_REQUEST], pub[16], graph[32], bundle[K12_BUNDLE], envelope[K12_ENVELOPE];
        k12_sha(r->input,r->input_len,input_sha);
        k12_request_bytes(r,input_sha,wire);
        k12_bundle_bytes(wire,a->leaves,bundle);
        k12_sha(bundle,sizeof bundle,graph);
        if (reply.code==9) {
            if (!k12_static_objects(root,a) || !k12_publish(root,r,bundle,pub)) return K12_ARTIFACT_BLOCKED;
        } else {
            memcpy(pub,reply.internal+76,16);
            /* Same bytes may only reuse the exact receipt batch, not repair it. */
            if (!memcmp(wire,reply.internal+22,K12_REQUEST) &&
                (!k12_static_objects(root,a) || !k12_verify_publication(root,pub,wire,a->leaves,reply.internal+92)))
                return K12_ARTIFACT_BLOCKED;
        }
        k12_envelope_bytes(wire,pub,a->leaves,graph,envelope);
        reply=start_result(db,sid,r->key,envelope);
        if (reply.code) return reply.code;
        if (!result_shape(&reply,a) || memcmp(reply.internal+22,wire,K12_REQUEST)) return K12_ARTIFACT_BLOCKED;
    } else if (reply.code==9) {
        return K12_UNAVAILABLE;
    }
    /* A concurrent commit may have won with a different publication. */
    if (!k12_static_objects(root,a) || !k12_verify_publication(root,reply.internal+76,reply.internal+22,
                                                               a->leaves,reply.internal+92)) return K12_ARTIFACT_BLOCKED;
    out[0]=K12_VERSION; out[1]=0;
    memcpy(out+2,reply.internal+5,16);
    out[18]=reply.internal[21];
    memcpy(out+19,reply.internal+92,32);
    return 0;
}

static void serve_one(int fd, PGconn *db, int root, const struct k12_admission *a) {
#ifdef K12_TEST_GATE
    fprintf(stderr,"request_backend=%d\n",PQbackendPID(db));
#endif
    uint8_t out[K12_REPLY]={K12_VERSION,K12_UNAVAILABLE};
    if (k12_timeouts(fd) && k12_peer(fd)) {
        struct k12_request req;
        size_t n=0;
        uint8_t *wire=k12_read_message(fd,K12_WIRE_MAX,&n);
        out[1]=wire && k12_parse(wire,n,&req) ? handle_request(db,root,a,&req,out) : K12_INVALID;
        free(wire);
    }
#ifdef K12_TEST_DROP_REPLY
    if (!out[1]) return;
#endif
    k12_write_message(fd,out,out[1] ? 2 : sizeof out);
}

static void clear_secret(void *memory, size_t size) {
    volatile uint8_t *bytes = memory;
    for (size_t i = 0; i < size; ++i) bytes[i] = 0;
}

static PGconn *connect_pg(const char *directory, const char *port, const char *database,
                          const char *login, const char *secret_path) {
    int fd=k12_private_directory_at(AT_FDCWD,directory);
    if (fd<0 || directory[0]!='/' || !strlen(port) || strlen(port)>5 || strspn(port,"0123456789")!=strlen(port)) {
        if (fd>=0) close(fd);
        return NULL;
    }
    close(fd);
    size_t size=0;
    uint8_t *raw=k12_read_file_at(AT_FDCWD,secret_path,128,true,&size);
    if (!raw) return NULL;
    if (!size || memchr(raw,0,size)) { clear_secret(raw,size); free(raw); return NULL; }
    char secret[129]; memcpy(secret,raw,size); secret[size]=0;
    clear_secret(raw,size); free(raw);
    const char *keys[]={"host","port","user","dbname","password","passfile","connect_timeout","require_auth","sslmode","gssencmode","options",NULL};
    const char *values[]={directory,port,login,database,secret,"/dev/null","3","scram-sha-256","disable","disable",
                          "-c search_path=pg_catalog,pg_temp -c statement_timeout=3500 -c lock_timeout=3000",NULL};
    PGconn *db=PQconnectdbParams(keys,values,0);
    clear_secret(secret,sizeof secret);
    if (!db || PQstatus(db)!=CONNECTION_OK || PQserverVersion(db)!=180004 || PQlibVersion()!=180004) {
        if (db) PQfinish(db);
        return NULL;
    }
    struct sockaddr_un peer={0}; socklen_t n=sizeof peer;
    char expected[sizeof peer.sun_path];
    int count=snprintf(expected,sizeof expected,"%s/.s.PGSQL.%s",directory,port);
    if (count<0 || (size_t)count>=sizeof expected || getpeername(PQsocket(db),(struct sockaddr *)&peer,&n) ||
        peer.sun_family!=AF_UNIX || strncmp(peer.sun_path,expected,sizeof peer.sun_path) ||
        PQtransactionStatus(db)!=PQTRANS_IDLE) { PQfinish(db); return NULL; }
    return db;
}

extern char **environ;

static bool clear_pg_environment(void) {
    for (size_t i = 0; environ[i];) {
        const char *entry = environ[i];
        const char *equal = strchr(entry,'=');
        if (!equal || strncmp(entry,"PG",2)) { ++i; continue; }
        char *name = strndup(entry,(size_t)(equal-entry));
        if (!name) return false;
        int rc = unsetenv(name);
        free(name);
        if (rc) return false;
        /* unsetenv compacts the vector; check this index again. */
    }
    return true;
}

int main(int argc,char **argv) {
    /* host SOCKET STORE ADMISSION-FILE PG-SOCKET-DIR PG-PORT DB LOGIN SECRET-FILE */
    if (argc!=9 || !clear_pg_environment()) return 2;
    umask(0077); signal(SIGPIPE,SIG_IGN);
    struct sockaddr_un address;
    if (!k12_socket_address(argv[1],&address)) return 2;
    int root=k12_private_directory_at(AT_FDCWD,argv[2]);
    if (root<0) return 2;
    size_t an=0;
    uint8_t *raw=k12_read_file_at(AT_FDCWD,argv[3],K12_ADMISSION,true,&an);
    if (!raw || an!=K12_ADMISSION) { free(raw); close(root); return 2; }
    struct k12_admission a={0};
    memcpy(a.session,raw,16); memcpy(a.profile,raw+16,16); a.ceiling=raw[32]; memcpy(a.leaves,raw+33,192);
    free(raw);
    uint8_t id[16]; k12_profile_id(a.leaves,id);
    if (a.ceiling>3 || memcmp(id,a.profile,16)) { close(root); return 2; }
    PGconn *db=connect_pg(argv[4],argv[5],argv[6],argv[7],argv[8]);
    if (!db) { close(root); return 2; }
    int listener=socket(AF_UNIX,SOCK_STREAM,0), rc=2;
    struct stat created, now;
    bool bound=false;
    if (listener>=0 && k12_timeouts(listener) && !bind(listener,(struct sockaddr *)&address,address.sun_len) &&
        !lstat(argv[1],&created) && S_ISSOCK(created.st_mode) && created.st_uid==geteuid()) {
        bound=true;
        if (!chmod(argv[1],0600) && !listen(listener,4)) {
            puts("READY"); fflush(stdout);
#ifdef K12_TEST_GATE
            unsigned requests=2; /* test-only linking target, keep exactly one PGconn */
#else
            unsigned requests=1;
#endif
            rc=0;
            for (unsigned i=0;i<requests;++i) {
                int fd=accept(listener,NULL,NULL);
                if (fd<0) { rc=2; break; }
                serve_one(fd,db,root,&a);
                close(fd);
            }
        }
    }
    if (listener>=0) close(listener);
    if (bound && !lstat(argv[1],&now) && now.st_dev==created.st_dev && now.st_ino==created.st_ino &&
        S_ISSOCK(now.st_mode)) unlink(argv[1]);
    PQfinish(db); close(root);
    return rc;
}
