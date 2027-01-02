/* Component test for a new, empty 0700 fixture root only. No database, sender,
 * publish path or persistence on behalf of the user. Retains private fixtures. */
#include "store.h"
#include "local_io.h"

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define CHECK(test) do { if(!(test)) { fprintf(stderr,"candidate component check line %d failed\n",__LINE__); return 1; } } while(0)

int main(int argc,char **argv) {
    if(argc!=2) return 2;
    int root=k12_private_directory_at(AT_FDCWD,argv[1]);
    CHECK(root>=0);
    CHECK(faccessat(root,"candidates-v1",F_OK,AT_SYMLINK_NOFOLLOW)!=0 && errno==ENOENT);
    static const uint8_t draft[]="private-candidate-canary-7c51\n";
    static const uint8_t invalid[]={0xe0,0x80,0x80};
    const uint8_t run[16]={2},effect[16]={3};
    struct k17_candidate id={0},again={0};
    CHECK(!k17_candidate_put(root,run,1,effect,invalid,sizeof invalid,&id));
    CHECK(k17_candidate_put(root,run,1,effect,draft,sizeof draft-1,&id));
    CHECK(k17_candidate_put(root,run,1,effect,draft,sizeof draft-1,&again));
    CHECK(id.length==sizeof draft-1 && again.length==id.length && !memcmp(again.digest,id.digest,32));
    uint8_t wire[K17_DESCRIPTOR_MAX+1],readback[sizeof draft]={0};
    size_t n=k17_candidate_encode(&id,wire);
    CHECK(n==77 && wire[5]==0x85 && wire[6]==0x50 && wire[23]==1 && wire[24]==0x50 &&
          wire[41]==24 && wire[42]==(sizeof draft-1) && wire[43]==0x58 && wire[44]==0x20);
    CHECK(k17_candidate_decode(wire,n,&again));
    CHECK(!memcmp(again.run,run,16) && !memcmp(again.source_effect,effect,16) && again.epoch==1);
    CHECK(k17_candidate_get(root,&again,readback,sizeof readback) && !memcmp(readback,draft,id.length));
    CHECK(!k17_candidate_get(root,&again,readback,id.length-1));
    again.run[0]^=1;
    CHECK(!k17_candidate_get(root,&again,readback,sizeof readback));
    CHECK(!memcmp(readback,draft,id.length));
    uint8_t malformed[K17_DESCRIPTOR_MAX+1];
    memcpy(malformed,wire,n);
    malformed[n]=0;
    CHECK(!k17_candidate_decode(malformed,n+1,&again));
    CHECK(!k17_candidate_decode(wire,n-1,&again));
    memcpy(malformed,wire,23);
    malformed[23]=24; malformed[24]=1;
    memcpy(malformed+25,wire+24,n-24);
    CHECK(!k17_candidate_decode(malformed,n+1,&again));
    /* An object changed by the test owner must refuse; never disclose the
       substituted bytes to the reader. This object belongs to this fixture. */
    char r[33],e[33],name[65],scope[110];
    k12_hex(run,16,r); k12_hex(effect,16,e); k12_hex(id.digest,32,name);
    int w=snprintf(scope,sizeof scope,"candidates-v1/%s/1/%s",r,e);
    CHECK(w>0 && (size_t)w<sizeof scope);
    int dir=openat(root,scope,O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);
    CHECK(dir>=0);
    CHECK(fchmodat(dir,name,0600,0)==0);
    int fd=openat(dir,name,O_WRONLY|O_NOFOLLOW|O_CLOEXEC);
    CHECK(fd>=0 && pwrite(fd,"X",1,0)==1 && fchmod(fd,0400)==0 && close(fd)==0);
    CHECK(!k17_candidate_get(root,&id,readback,sizeof readback));
    CHECK(!memcmp(readback,draft,id.length));
    CHECK(!k17_candidate_put(root,run,1,effect,draft,sizeof draft-1,&again));
    CHECK(close(dir)==0 && close(root)==0);
    puts("candidate component: exact retry, descriptor, scope, corruption verified");
    return 0;
}
