"""Render the candidate-capable source generation of the sole Blood agentd.

K1.5/K1.6 keep compiling the original sources. K1.7 builds these rendered
sources instead, not another loop or command surface. This module writes no
files; the offline build pins both inputs and generated outputs.
"""
from hashlib import sha256
from pathlib import Path

HOST = Path(__file__).resolve().parent
OWNERS = HOST.parent.parent / 'owners'
BASE = {
    'host.c': '03b7acdfbb379d3dc169e8accc9ea648580e7b2b5d0bac2f58796fd5f2a5d69c',
    'main.blood': 'd98bdecfae66ddb1c8b2bbd86033ea93e26b4a213ed6a5ff9a9c19b2f28ac6aa',
    'package.blood': '6e18f067e398acbdc702f060a7c5980df8f1acee55ee98fe80e13fa430b866e4',
}
MODEL = OWNERS / 'k17/answer_owner.blood'
INCLUDE = HOST / 'answer_dispatch.inc'


def _insert(source, old, new):
    if source.count(old) != 1:
        raise ValueError('K17_AGENTD_SOURCE_ANCHOR_DRIFT')
    return source.replace(old, new, 1)


def render():
    original = {name: (HOST / name).read_bytes() for name in BASE}
    if any(sha256(data).hexdigest() != BASE[name] for name, data in original.items()):
        raise ValueError('K17_AGENTD_BASE_DRIFT')
    host = original['host.c'].decode('utf-8')
    host = _insert(host, '#include "local_io.h"', '#include "local_io.h"\n#include "answer_store_port.h"\n#include "review_evidence.h"\n#include "published_reader.h"')
    host = _insert(host, '    struct row claimed, authorized;', '''    struct row claimed, authorized, answer_witness;
    struct k17_answer_inputs answer_input;
    uint64_t answer_entered_ms;
    uint8_t answer_bytes[128];
    size_t answer_size;
    bool answer_entered, answer_record_started;
    uint32_t answer_receipts, answer_ack_readback;''')
    host = _insert(host, 'static struct dispatcher ctx;', '''static struct dispatcher ctx;
static bool k17_answer_witnessed(const struct row *witness);''')
    host = _insert(host, '    ctx.kind=UINT32_MAX;', '''    ctx.answer_witness.size=0;
    ctx.answer_size=0;
    ctx.answer_entered_ms=0;
    ctx.answer_entered=ctx.answer_record_started=false;
    wipe(ctx.answer_bytes,sizeof ctx.answer_bytes);
    ctx.kind=UINT32_MAX;''')
    host = _insert(host, '    if (query[69]==0) {', r'''    if (query[69]==0 && n==K17_ANSWER_REQUEST_SIZE && !memcmp(body,"K17Q\001",5)) {
        struct timespec now={0};
        struct k17_answer_inputs input;
        if (clock_gettime(CLOCK_REALTIME,&now) || now.tv_sec<0 || (uint64_t)now.tv_sec>UINT64_MAX/1000u-1
            || !k17_answer_claim_read(b,ctx.claimed.size,ctx.run_uuid,
                (uint64_t)now.tv_sec*1000u+(uint64_t)now.tv_nsec/1000000u,&input)) return DENIED;
        ctx.kind=5u; ctx.operand=0;
    } else if (query[69]==0 && body_len>=5 && !memcmp(body,"K17W\001",5)) {
        struct timespec now={0};
        struct k17_candidate candidate;
        if (clock_gettime(CLOCK_REALTIME,&now) || now.tv_sec<0 || (uint64_t)now.tv_sec>UINT64_MAX/1000u-1
            || !k17_review_claim_read(b,ctx.claimed.size,ctx.run_uuid,
                (uint64_t)now.tv_sec*1000u+(uint64_t)now.tv_nsec/1000000u,&candidate)) return DENIED;
        ctx.kind=6u; ctx.operand=0;
    } else if (query[69]==0) {''')
    host = _insert(host, '    ctx.witnessed=true;', '''    if (ctx.kind==5u || ctx.kind==6u) {
        memcpy(ctx.answer_witness.bytes,replay.bytes,replay.size);
        ctx.answer_witness.size=replay.size;
    }
    ctx.witnessed=true;''')
    host = _insert(host, '    ctx.committed=ctx.witnessed=false;\n    struct observation *o=&ctx.observations[ctx.sent++];', '''    if (ctx.kind==5u || ctx.kind==6u) {
        ctx.answer_entered_ms=(uint64_t)now.tv_sec*1000u+(uint64_t)now.tv_nsec/1000000u;
        if (!k17_answer_witnessed(&ctx.answer_witness)) { ctx.reason="ANSWER_PERMIT_MISMATCH"; return DENIED; }
        ctx.answer_entered=true;
    }
    ctx.committed=ctx.witnessed=false;
    struct observation *o=&ctx.observations[ctx.sent++];''')
    host = _insert(host, 'static PGconn *connect_pg(', '#include "answer_dispatch.inc"\n\nstatic PGconn *connect_pg(')
    host = _insert(host, '-c lock_timeout=2500",NULL', '-c lock_timeout=2500 -c pgagent_v30.sender_generation=candidate-v1",NULL')
    host = _insert(host, r'\"receipts\":0,\"writer_status\":%d',
                   r'\"receipts\":%" PRIu32 ",\"answer_readbacks\":%" PRIu32 ",\"writer_status\":%d')
    host = _insert(host, 'ctx.applied,ctx.errors,ctx.emit_writer,',
                   'ctx.applied,ctx.errors,ctx.answer_receipts,ctx.answer_ack_readback,ctx.emit_writer,')
    host = _insert(host, '        if (trap) { status=18; ctx.reason="BLOOD_TRAP"; }', '''        if (trap) { status=18; ctx.reason="BLOOD_TRAP"; }
        if (status && ctx.answer_entered && !ctx.answer_record_started) (void)k17_answer_missing();
        wipe(ctx.answer_bytes,sizeof ctx.answer_bytes);''')
    host = _insert(host, 'int main(int argc,char **argv) {', '''/* Trusted local host modes; neither enters the sender or the Blood loop.
 * argv[1] is the configured store root, not a client-supplied locator. */
static int publication_mode(char **argv, unsigned point) {
    if (!scrub_pg() || !k12_uuid_parse(argv[2],ctx.run_uuid)) return 2;
    umask(0077);
    signal(SIGPIPE,SIG_IGN);
    int root=k12_private_directory_at(AT_FDCWD,argv[1]);
    if (root<0) return 2;
    PGconn *db=connect_pg(argv[3],argv[4],argv[5],argv[6],argv[7]);
    int status=1;
    if (point) {
        bool verified=k17_check_publish_artifact(db,root,ctx.run_uuid,point);
        puts(verified ? "{\\\"artifact_verified\\\":true}" : "{\\\"artifact_verified\\\":false}");
        status=verified ? 0 : 1;
    } else {
        uint8_t *out=malloc(K17_CANDIDATE_MAX);
        if (out) {
            size_t n=k17_published_read(db,root,ctx.run_uuid,out,K17_CANDIDATE_MAX);
            if (n && fwrite(out,1,n,stdout)==n && fflush(stdout)==0) status=0;
            wipe(out,K17_CANDIDATE_MAX);
            free(out);
        }
    }
    if (db) PQfinish(db);
    close(root);
    return status;
}

int main(int argc,char **argv) {
    if (argc==9) {
        if (!strcmp(argv[8],"check-publish-4")) return publication_mode(argv,4);
        if (!strcmp(argv[8],"check-publish-5")) return publication_mode(argv,5);
        if (!strcmp(argv[8],"read-published")) return publication_mode(argv,0);
    }''')

    loop = original['main.blood'].decode('utf-8')
    loop = _insert(loop, '    fn result(value: u32, business_error: u32) -> u32 = "k15_owner_result";', '''    fn result(value: u32, business_error: u32) -> u32 = "k15_owner_result";
    fn answer_arg(index: u32) -> u32 = "k17_answer_arg";
    fn answer_byte(value: u32) -> u32 = "k17_answer_byte";
    fn answer_done(length: u32) -> u32 = "k17_answer_done";
    fn review_read() -> u32 = "k17_review_read";
    fn review_byte(index: u32) -> u32 = "k17_review_byte";
    fn review_done(verdict: u32) -> u32 = "k17_review_done";''')
    loop = _insert(loop, '    let value = match p.kind {', '''    if p.kind == 5u32 {
        let draft = pgagent.scripted_model.answer_from_tools(StorePort.answer_arg(0u32),
            StorePort.answer_arg(1u32), StorePort.answer_arg(2u32), StorePort.answer_arg(3u32),
            StorePort.answer_arg(4u32), StorePort.answer_arg(5u32))
        let length = draft.len()
        if length < 1u64 || length > 128u64 { return 19u32 }
        for i in 0u64..length {
            if StorePort.answer_byte(draft[i].to_u32()) != 1u32 { return 19u32 }
        }
        if StorePort.answer_done(length.to_u32()) != 1u32 { return 19u32 }
        return 0u32
    }
    if p.kind == 6u32 {
        let length = StorePort.review_read()
        if length < 1u32 || length > 128u32 { return 19u32 }
        let candidate = Vec.with_capacity<u8>(length.to_u64())
        for i in 0u32..length {
            let byte = StorePort.review_byte(i)
            if byte > 255u32 { return 19u32 }
            candidate.push(byte.to_u8())
        }
        let verdict = pgagent.scripted_model.review_candidate(candidate.view_of())
        if StorePort.review_done(verdict) != 1u32 { return 19u32 }
        return 0u32
    }
    let value = match p.kind {''')
    loop = _insert(loop, 'kind != 4u32) || arg', 'kind != 4u32 && kind != 5u32 && kind != 6u32) || arg')
    loop = _insert(loop, '        if code != 0u32 { return code }',
                   '        if code != 0u32 || kind == 5u32 || kind == 6u32 { return code }')
    package = _insert(original['package.blood'].decode('utf-8'), '"k15_owner_result"]',
                      '"k15_owner_result", "k17_answer_arg", "k17_answer_byte", "k17_answer_done", '
                      '"k17_review_read", "k17_review_byte", "k17_review_done"]')
    return {'host.c':host.encode('utf-8'), 'main.blood':loop.encode('utf-8'),
            'package.blood':package.encode('utf-8'), 'answer_owner.blood':MODEL.read_bytes(),
            'answer_dispatch.inc':INCLUDE.read_bytes()}
