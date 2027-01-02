#include "store.h"
#include "local_io.h"

#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static const uint8_t magic[]={ 'K','1','7','C',1 };
static const uint8_t zero_id[16]={0};

static void wipe(uint8_t *bytes,size_t n) {
    volatile uint8_t *p=bytes;
    for(size_t i=0;i<n;i++) p[i]=0;
}

static bool valid_scope(const struct k17_candidate *id) {
    return id && memcmp(id->run,zero_id,16) && memcmp(id->source_effect,zero_id,16) &&
        id->epoch>0 && id->epoch<=INT64_MAX && id->length>0 && id->length<=K17_CANDIDATE_MAX;
}

static size_t uint_write(uint8_t *out,uint64_t v) {
    if(v<24) { out[0]=(uint8_t)v; return 1; }
    size_t n=v<=UINT8_MAX ? 1 : v<=UINT16_MAX ? 2 : v<=UINT32_MAX ? 4 : 8;
    out[0]=(uint8_t)(n==1 ? 24 : n==2 ? 25 : n==4 ? 26 : 27);
    for(size_t i=n;i>0;i--) { out[i]=(uint8_t)v; v>>=8; }
    return n+1;
}

static bool uint_read(const uint8_t **at,size_t *left,uint64_t *out) {
    if(!*left) return false;
    const uint8_t k=**at;
    (*at)++; (*left)--;
    if(k<24) { *out=k; return true; }
    if(k>27) return false;
    size_t width=(size_t)1<<(k-24);
    if(*left<width) return false;
    uint64_t v=0;
    for(size_t i=0;i<width;i++) v=(v<<8)|(*at)[i];
    if((width==1 && v<24) || (width==2 && v<=UINT8_MAX) || (width==4 && v<=UINT16_MAX) || (width==8 && v<=UINT32_MAX)) return false;
    *at+=width; *left-=width; *out=v;
    return true;
}

size_t k17_candidate_encode(const struct k17_candidate *id,uint8_t out[K17_DESCRIPTOR_MAX]) {
    if(!out || !valid_scope(id)) return 0;
    uint8_t *p=out;
    memcpy(p,magic,sizeof magic); p+=sizeof magic;
    *p++=0x85; /* fixed array of five fields */
    *p++=0x50; memcpy(p,id->run,16); p+=16;
    p+=uint_write(p,id->epoch);
    *p++=0x50; memcpy(p,id->source_effect,16); p+=16;
    p+=uint_write(p,id->length);
    *p++=0x58; *p++=0x20; memcpy(p,id->digest,32); p+=32;
    return (size_t)(p-out);
}

static bool uuid_read(const uint8_t **at,size_t *left,uint8_t out[16]) {
    if(*left<17 || **at!=0x50) return false;
    memcpy(out,*at+1,16); *at+=17; *left-=17;
    return true;
}

bool k17_candidate_decode(const uint8_t *bytes,size_t size,struct k17_candidate *out) {
    if(!bytes || !out || size<6 || size>K17_DESCRIPTOR_MAX || memcmp(bytes,magic,5) || bytes[5]!=0x85) return false;
    const uint8_t *p=bytes+6;
    size_t tail=size-6;
    uint64_t length=0;
    struct k17_candidate id={0};
    if(!uuid_read(&p,&tail,id.run) || !uint_read(&p,&tail,&id.epoch) || !uuid_read(&p,&tail,id.source_effect) ||
       !uint_read(&p,&tail,&length) || length>K17_CANDIDATE_MAX || tail!=34 || p[0]!=0x58 || p[1]!=0x20) return false;
    id.length=(uint32_t)length; memcpy(id.digest,p+2,32);
    if(!valid_scope(&id)) return false;
    *out=id;
    return true;
}

/* Complete UTF-8 scalar validation. Permit layout controls only, no NUL,
 * overlong encodings, surrogate encodings or out-of-range scalar values. */
static bool valid_text(const uint8_t *p,size_t n) {
    for(size_t i=0;i<n;) {
        const uint8_t a=p[i++];
        if(a<0x80) {
            if((a<0x20 && a!=9 && a!=10 && a!=13) || a==0x7f) return false;
            continue;
        }
        size_t extra=a>=0xc2 && a<=0xdf ? 1 : a>=0xe0 && a<=0xef ? 2 : a>=0xf0 && a<=0xf4 ? 3 : 0;
        if(!extra || extra>n-i) return false;
        const uint8_t b=p[i];
        if((a==0xe0 && b<0xa0) || (a==0xed && b>=0xa0) || (a==0xf0 && b<0x90) || (a==0xf4 && b>=0x90)) return false;
        while(extra--) if((p[i++]&0xc0)!=0x80) return false;
    }
    return true;
}

static bool private_dir(int fd) {
    struct stat st;
    return fstat(fd,&st)==0 && S_ISDIR(st.st_mode) && st.st_uid==geteuid() && (st.st_mode&07777)==0700;
}

static int subdir(int parent,const char *name,bool create) {
    if(create && mkdirat(parent,name,0700) && errno!=EEXIST) return -1;
    int fd=openat(parent,name,O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);
    if(fd>=0 && (!private_dir(fd) || (create && fsync(parent)))) { close(fd); return -1; }
    return fd;
}

static int scoped_dir(int root,const struct k17_candidate *id,bool create) {
    if(!private_dir(root)) return -1;
    char run[33],epoch[21],effect[33];
    k12_hex(id->run,16,run);
    int n=snprintf(epoch,sizeof epoch,"%" PRIu64,id->epoch);
    if(n<1 || (size_t)n>=sizeof epoch) return -1;
    k12_hex(id->source_effect,16,effect);
    int base=subdir(root,"candidates-v1",create);
    if(base<0) return -1;
    int rd=subdir(base,run,create); close(base);
    if(rd<0) return -1;
    int ed=subdir(rd,epoch,create); close(rd);
    if(ed<0) return -1;
    int fd=subdir(ed,effect,create); close(ed);
    return fd;
}

/* 0 = absent; 1 = valid; -1 = present but untrusted, or another error. */
static int object_read(int dir,const char *name,const struct k17_candidate *id,
                       const uint8_t *expected,uint8_t *out) {
    int fd=openat(dir,name,O_RDONLY|O_NOFOLLOW|O_NONBLOCK|O_CLOEXEC);
    if(fd<0) return errno==ENOENT ? 0 : -1;
    struct stat st;
    uint8_t buf[K17_CANDIDATE_MAX];
    bool ok=fstat(fd,&st)==0 && S_ISREG(st.st_mode) && st.st_uid==geteuid() &&
             (st.st_mode&07777)==0400 && st.st_nlink==1 && st.st_size==(off_t)id->length &&
             k12_read_exact(fd,buf,id->length);
    if(ok) {
        uint8_t tail=0;
        ssize_t n;
        do n=read(fd,&tail,1); while(n<0 && errno==EINTR);
        uint8_t actual[32]; k12_sha(buf,id->length,actual);
        ok=n==0 && !memcmp(actual,id->digest,32) && valid_text(buf,id->length) &&
           (!expected || !memcmp(expected,buf,id->length));
    }
    if(close(fd)) ok=false;
    if(ok && out) memcpy(out,buf,id->length);
    wipe(buf,id->length);
    return ok ? 1 : -1;
}

bool k17_candidate_put(int root,const uint8_t run[16],uint64_t epoch,
                       const uint8_t effect[16],const uint8_t *bytes,size_t size,
                       struct k17_candidate *out) {
    if(!run || !effect || !out || !bytes || !size || size>K17_CANDIDATE_MAX || !valid_text(bytes,size)) return false;
    struct k17_candidate id={.epoch=epoch,.length=(uint32_t)size};
    memcpy(id.run,run,16); memcpy(id.source_effect,effect,16); k12_sha(bytes,size,id.digest);
    if(!valid_scope(&id)) return false;
    int dir=scoped_dir(root,&id,true);
    if(dir<0) return false;
    char name[65]; k12_hex(id.digest,32,name);
    int existing=object_read(dir,name,&id,bytes,NULL);
    bool ok=false;
    if(existing==1) ok=fsync(dir)==0;
    else if(existing==0) {
        uint8_t nonce[16]; char hex[33],pending[41];
        arc4random_buf(nonce,sizeof nonce); k12_hex(nonce,sizeof nonce,hex);
        int n=snprintf(pending,sizeof pending,"pending-%s",hex);
        int fd=n==40 ? openat(dir,pending,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC,0600) : -1;
        if(fd>=0) {
            ok=k12_write_exact(fd,bytes,size) && fchmod(fd,0400)==0 && fsync(fd)==0;
            if(close(fd)) ok=false;
            if(ok) {
                int moved=renameatx_np(dir,pending,dir,name,RENAME_EXCL);
                ok=(moved==0 || errno==EEXIST) && fsync(dir)==0 && object_read(dir,name,&id,bytes,NULL)==1;
            }
        }
        /* An unreferenced pending file is private evidence, not a committed
         * object name. Never reuse, overwrite, or remove it here. */
    }
    close(dir);
    if(ok) *out=id;
    return ok;
}

bool k17_candidate_get(int root,const struct k17_candidate *id,uint8_t *out,size_t capacity) {
    if(!out || !valid_scope(id) || capacity<id->length) return false;
    int dir=scoped_dir(root,id,false);
    if(dir<0) return false;
    char name[65]; k12_hex(id->digest,32,name);
    bool ok=object_read(dir,name,id,NULL,out)==1;
    close(dir);
    return ok;
}
