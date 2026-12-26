# r17h independent resource/cleanup audit — addendum 01

Generated: 2026-11-17T04:59:40.365Z

**Amended verdict: FAIL. root_acceptance: false.** Root has not accepted the prefix. Scope is exactly the four original blockers. The original audit and evidence remain unchanged. No retry or FULL1/FULL2 work was performed.

Three findings are now nonblocking. The original parent-RSS aggregation concern is resolved too, but the latest instruction additionally requires blocking if the limit could be breached between samples. That continuous bound is not established. This residual is not an observed resource exceedance.

An optional clarification asked whether to retain the amendment’s sampled-RSS scope or apply the new between-sample condition. No answer arrived before issuance, so this addendum applies the stricter condition explicitly stated in the follow-up, without assuming consent to relax it.

## Dispositions

| Finding | Before | After |
|---|---|---|
| index_current_pins | Blocking FAIL | NONBLOCKING_STALE_STATIC_INDEX_DEVIATION |
| owned_aggregation_complete | Blocking FAIL | BLOCKING_RESIDUAL_BETWEEN_SAMPLE_BOUND_UNPROVEN |
| evidence_privacy | Blocking FAIL | NONBLOCKING_INTENTIONAL_FIXTURE_MODE_DEVIATION |
| git_no_mutation | Blocking FAIL | NONBLOCKING_POST_RUN_INDEX_CACHE_REFRESH_OBSERVATION |

## 1. Historical index and signed chain

Resolved as a stale-static-index/documentation deviation. The historical index hash still matches VERIFY-R17H-RECEIPT. Its eight old pins exactly match ROOT-R17H-OPPORTUNITY-ALLOCATION-03 candidate pins. Every current file matches accepted admission-02 candidate pins and VERIFY-SIGNED-R17H-RECEIPT signed_files pins; all eight signed mirror files are byte-identical. No current file among these eight is outside the later authorized chain.

The three reserve-repair lane before-pins match the first-signature pins, and their after-pins match current lane bytes. The other five current files already match first-signature pins. Repair-time signed contract/upstream after-pins are intermediate path-dependent versions: MIRROR-R17H-SIGNED subsequently normalizes them to exact lane bytes. This ordered transition was checked rather than treating intermediate pins as final. Admission-02 pins the repair, allocation and signed-verification receipts, and all three receipt hashes/sizes/modes match.

| File | Historical SHA-256 | Current admitted/verified/mirrored SHA-256 |
|---|---|---|
| LANE-RELEASE-FIELD-CONTRACT.json | ee0a5981717226d7bd8daa2bbbd686679fe0e83c935a47fb614b135afb42f697 | b86d89cf1b243ec82b2ea920772fb5be443982e944c54481d0c319f6770f8935 |
| LITERAL-SPEC.json | a4f8be8a8d6f85725ab367849b0f6a8a48fe4252bc6512c368576ce33d9de692 | a25be9766158f35b4184fa406eda0857c58eed9bfb2ed0832d7842f3df7189aa |
| PACKAGE-MANIFEST.json | 8fbf860a1843cc49be39500e0bbeca5511ac71b8f48c4e4492aebcdd1bfdaec2 | 21dc529ef6ba583612189a33602583c3862305bb464f779978fc197f970a1e18 |
| RESERVE-ADMISSION.json | 0c8f4951b701319ff31a9c3db3faee640b1fa0d50e6deeada4f7be36b2f04c53 | 0d5a7fb124b9b668dc6f8ce72f1e9f12eefe1039dc153da1cbcc53a357f436b6 |
| ROOT-CANDIDATE-RELEASE.json | f1758c2c4beb699437f574ff5e51ab98f30a536b8ec2deb045d06cb25a768eb8 | bd2ba34f5af9cda1937ee2b4b01871fdc337ea7f145d5fdd230815ff086862a2 |
| ROOT-OWNED-VALIDATION.py | 098d094a55b825f2480db186ff2ca3dbd1e86487a10d113b2136da3db4b1fb86 | f59f558ae0dd1c48d3c2b13c492dc47f92da5bfc9d62871b2b502795c86879c4 |
| ROOT-OWNER-LAUNCH.json | fba82afd9b2d79e3352d5e102008991c826e9ac06777c4e9ce998d2e2473aa80 | df898d1a36acbe8c9170dbc3a7ee5e16450183a9532d96019b8547cb94e52a32 |
| UPSTREAM-INPUTS.json | ced4ee13336459ac3c4ed60785eabf53f96f978988134a990e37f240a3d4fe56 | 2167ff4f06ad74409385d45619de2f2e1c14fb4f5cc37a583631e62aeaf51dc2 |

The historical index **must not be rewritten**. It remains evidence of the unsigned stage, not a post-signing inventory. Admission-02 accepted the release candidate, not the consumed prefix run.

## 2. Owned RSS and residual bound

Guardian source lines 744–746 sum observed RSS over known UNION foreground-parent PID, record exactly that sum as owned_rss_bytes, and serialize observed_owned only over known. Lines 650–654 verify parent identity; line 754 enforces rss <= B1_SAMPLED_RSS_LIMIT_BYTES. The captured source matches its before/after and capability pins; the owner-source pin matches the source defining 4 * GIB.

All 4,753 samples are within 4 GiB. Peak **3,366,780,928 B already contains the parent**; adding the omitted row projection again would double-count it. The exact margin is **928,186,368 B** (4,294,967,296 minus 3,366,780,928), correcting the published/earlier conversational 927,886,368 B. The original audit JSON computed the correct arithmetic margin.

The omitted serialized projection ranges from 16,793,600 to 252,641,280 B. This is a reconstructibility/documentation limitation, not missing bytes in the sampled aggregate. Under the 2026-11-16 amendment’s sampled-RSS criterion, this concern is resolved.

**Precise residual under the latest instruction:** there is no demonstrated hard/continuous RSS bound. The maximum observed inter-sample interval is 1.818556834 seconds, versus nominal 0.5 seconds. A transient rise and fall between observations cannot be excluded. The amendment explicitly disclaims a hard allocation limit and a between-sample guarantee. Thus the complete sampled peak is below 4 GiB, but an all-times worst case cannot be bounded numerically from these records. The stated instruction to retain blocking if the limit could be breached between samples remains unsatisfied. No actual transient breach is asserted.

## 3. Journal permission fixtures

Resolved as an intentional fixture-mode deviation. Case-set entries, request/response lines, directory modes and contained bytes agree:

| Path under batch/journals | Case | Mode | Retained content |
|---|---|---|
| 250 | OPEN:bad-parent-0o750 | 0750 | One 160-byte journal.jsonl, mode 0600 |
| 251 | OPEN:bad-parent-0o701 | 0701 | One 160-byte journal.jsonl, mode 0600 |
| 252 | OPEN:bad-parent-0o777 | 0777 | One 160-byte journal.jsonl, mode 0600 |
| 753/new | OPEN:mkdir-race-weak | 0755 | Empty directory |

For 250–252, current bytes equal both source_hex and response retained_hex: one effect_prepared event, effect_id e, 64 zero request-digest characters, empty payload. There is no key, prompt or secret material. Responses show expected JournalError / journal_parent_permissions. Entry 753 is OPEN:mkdir-race-weak with mkdir_peer_mode 0755; its new directory is empty and retained_hex is null. Source m1_a3_contracts.py explicitly constructs these fixtures.

Guardian, batch, journals and journals/753 are 0700, owned by the current user and not symlinks. Read-only ls -lde reports no ACL grants on the containing batch/journals/753 directories. These parent traversal barriers prevent the exceptional child modes from exposing the fixtures to group/others. No permissions or bytes were changed.

## 4. Git timing and semantics

Recorded run interval: 2026-11-17T02:17:15.154000+00:00 through **2026-11-17T03:29:49+00:00**, ending 11:29:49 +0800. Index mtime: **2026-11-17T03:31:25.700590+00:00**; ctime: **2026-11-17T03:31:25.700749+00:00**. The observed index write is approximately **96.700590 seconds after run end**.

Index size changed from 206036 to 206185 B; current SHA-256: bdde8de021fa9950630db1e7f02d7e02562c45061c0316df4c1181ef7a01313a. Read-only cached diff exits 0 with empty stdout/stderr. HEAD is 324ca7396b7f72ce5de8555766162bed618a630f. Raw worktree HEAD and active-branch reflogs have no entries in the run window; latest HEAD action is the November 15 checkout, and the branch log records creation at that time.

The current version-2 index has 1668 entries and optional cache extensions: TREE (9846 B), UNTR (28901 B), FSMN (110 B). Post-run timestamps, empty staged diff and stable refs are consistent with read-only tooling refreshing stat/untracked/fsmonitor caches. This follow-up’s queries left the index hash unchanged.

Resolved as a post-run index-cache-refresh observation that does not establish run-time Git mutation. The actor/command is not attributable. Only the old pin survives, so no byte-level old/new stat-field comparison is claimed. Nor does this prove no transient action ever occurred; it resolves the specific present-index mismatch under the requested timing/semantic criteria.

## Commands and preservation

The targeted stdlib-only read-only collector exited 0. It does not import or execute the target. Its exact command appears below and in JSON inspection_program.command. Preliminary read-only inspections exited 0. An initial reflog command used unsupported %gI and printed it literally; that output was not used as timing evidence. Corrected %gd output and direct raw reflog epoch timestamps provide timing. One tool-side report-rendering syntax error occurred before any command or file write.

Exact host commands in the successful collector:

~~~sh
/bin/ls -lde /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/prefix/run-01/guardian/batch /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/prefix/run-01/guardian/batch/journals /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/prefix/run-01/guardian/batch/journals/753
~~~
Exit 0; stderr 0 B; stdout SHA-256 b780a0b756a0048ba33ba9824a12a1f04f19e786f14f9bacfea5bc33af55bc1a.

~~~sh
git --no-optional-locks diff --cached --no-ext-diff --no-textconv
~~~
Exit 0; stderr 0 B; stdout SHA-256 e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855.

~~~sh
git --no-optional-locks rev-parse HEAD
~~~
Exit 0; stderr 0 B; stdout SHA-256 b75e819859d2811974832e31122c87b97b9c7dad5a65e2d65267b793f79398bb.

~~~sh
git --no-optional-locks reflog --date=iso-strict '--format=%H %gd %gs' -8
~~~
Exit 0; stderr 0 B; stdout SHA-256 d049bd09e8014b317cc849ae265e288b8359ac5855b1049d020aadb08183e37b.

Before output creation, all 48 collected file pins, including the two original audit artifacts, original audit script, and orchestration plan, were rehashed and mode-checked unchanged. Only the two requested addenda are created with O_CREAT | O_EXCL | O_WRONLY | O_NOFOLLOW, mode 0600. No existing evidence is rewritten/deleted; no Git write, network, provider, PG, carrier or launchd action was performed.

## Amended recommendation

**FAIL with one residual blocker:** exclusion of between-sample RSS exceedance is unproven. The original parent aggregation concern is resolved, sampled 4 GiB enforcement passes, and the other three findings are nonblocking deviations/observations. Root must not infer a continuous bound or acceptance. If the intended criterion remains the amendment’s sampled-RSS control, the evidence supports that narrower criterion; relaxing the currently explicit condition requires clarification from root/user.

root_acceptance: false. No retry, replacement or later lane is authorized.

## Exact reproduction command

~~~sh
python3 -B - <<'PY'
import pathlib,json,hashlib,stat,datetime,subprocess,os,shlex,struct
P=pathlib.Path
root=P.cwd()
r=root/'prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01'
g=r/'lanes/prefix/run-01/guardian'; b=g/'batch'
pins={}; commands=[]
def pin(p):
 p=P(p); s=p.lstat(); raw=p.read_bytes()
 d=dict(path=str(p),sha256=hashlib.sha256(raw).hexdigest(),size=len(raw),mode=stat.S_IMODE(s.st_mode))
 pins[str(p)]=d;return d
def load(p):pin(p);return json.loads(P(p).read_bytes())
def same(a,z):return all(a[k]==z[k] for k in ('sha256','size','mode') if k in a and k in z)
def utc(t):return datetime.datetime.fromtimestamp(t,datetime.timezone.utc).isoformat()
def cmd(argv):
 z=subprocess.run(argv,capture_output=True,text=True,env={**os.environ,'GIT_OPTIONAL_LOCKS':'0'},timeout=30)
 commands.append(dict(argv=argv,shell=shlex.join(argv),exit_code=z.returncode,stdout=z.stdout,stderr=z.stderr,stdout_sha256=hashlib.sha256(z.stdout.encode()).hexdigest()))
 return z
orig=load(r/'PREFIX-R17H-INDEPENDENT-AUDIT.json')
origmd=pin(root/'docs/reviews/v25-m1-b1-r17h-prefix-resource-cleanup-independent-audit-2026-11-17.md')
origscript=pin(r/'AUDIT-PREFIX-R17H-RESOURCE.py')
plan=pin(root/'prompt-exports/v25-r17h-prefix-acceptance-full1-orchestration-2026-11-17.md')
idx=load(r/'EVIDENCE-INDEX.json');ver=load(r/'VERIFY-R17H-RECEIPT.json')
alloc=load(r/'ROOT-R17H-OPPORTUNITY-ALLOCATION-03.json');sign=load(r/'SIGN-R17H-RESULT.json')
repair=load(r/'REPAIR-R17H-RESERVE-STAGE.json');admit=load(r/'ROOT-PREFIX-R17H-RELEASE-ADMISSION-02.json')
sv=load(r/'VERIFY-SIGNED-R17H-RECEIPT.json');mirror=load(r/'MIRROR-R17H-SIGNED.json')
pin(r/'SIGN-R17H.py');pin(r/'REPAIR-R17H-RESERVE-STAGE.py')
index_rows=[]
for name,new in admit['candidate'].items():
 old=next(x for x in idx['files'] if x['path']==str(r/'lanes/prefix'/name))
 actual=pin(new['path']);signed=pin(r/'signed/prefix'/name)
 rb=repair['before'].get(new['path']);ra=repair['after'].get(new['path'])
 index_rows.append(dict(name=name,historical_index=old,allocation_candidate=alloc['candidate'][name],current=actual,admitted=new,verified=sv['signed_files'][name],mirror=signed,
   historical_equals_allocated=same(old,alloc['candidate'][name]),current_equals_admitted=same(actual,new),
   current_equals_verified=same(actual,sv['signed_files'][name]),current_equals_mirror=same(actual,signed),
   mirror_receipt_matches=same(mirror['lane'][name],actual) and same(mirror['signed'][name],signed),
   before_repair=rb,after_repair=ra,first_sign=sign['signed'][name],
   transition_valid=(same(rb,sign['signed'][name]) and same(ra,actual)) if rb else same(sign['signed'][name],actual)))
index_resolution=dict(index_self_pin_valid=same(pin(r/'EVIDENCE-INDEX.json'),ver['evidence_index']),accepted=admit['accepted'],status=sv['status'],root_allocated=alloc['root_allocated'],rows=index_rows,
 admission_repair_pin_valid=same(admit['repair'],pin(r/'REPAIR-R17H-RESERVE-STAGE.json')),
 admission_verify_pin_valid=same(admit['verify_receipt'],pin(r/'VERIFY-SIGNED-R17H-RECEIPT.json')),
 admission_allocation_pin_valid=same(admit['allocation'],pin(r/'ROOT-R17H-OPPORTUNITY-ALLOCATION-03.json')),
 original_mismatch_names=sorted(P(x['path']).name for x in orig['evidence_integrity']['index_pin_mismatches']),
 note='Historical unsigned index -> allocated unsigned candidate -> first signature -> three-file lane reserve repair -> accepted admission-02 and signed verification -> mirror normalization. Repair after-pins for signed contract/upstream are intermediate path-dependent versions, superseded by the documented mirror, not the final mirror pins. Index itself must remain unchanged.')
index_resolution['resolved']=all(index_resolution[k] for k in ['index_self_pin_valid','accepted','root_allocated','admission_repair_pin_valid','admission_verify_pin_valid','admission_allocation_pin_valid']) and index_resolution['status']=='PASS' and len(index_rows)==8 and sorted(x['name'] for x in index_rows)==index_resolution['original_mismatch_names'] and all(all(x[k] for k in ['historical_equals_allocated','current_equals_admitted','current_equals_verified','current_equals_mirror','mirror_receipt_matches','transition_valid']) for x in index_rows)

source=pin(g/'guardian-source.py');lines=(g/'guardian-source.py').read_text().splitlines()
owner_source=pin(root/'v25/harness/m1_b1_process.py')
cap=load(g/'guardian-capability.json');outer=load(g/'outer-result.json')
amend=pin(root/'docs/reviews/v25-m1-b1-rss-4gib-amendment-2026-11-16.md')
hs=[json.loads(p.read_bytes()) for p in sorted((g/'heartbeats').glob('*.json'))]
peak=max(hs,key=lambda x:x['owned_rss_bytes']);i=hs.index(peak);peakpin=pin(g/'heartbeats'/f'{i:06}.json')
deltas=[s['owned_rss_bytes']-sum(x[3]*1024 for x in s['observed_owned']) for s in hs]
intervals=[(z['monotonic_ns']-a['monotonic_ns'])/1e9 for a,z in zip(hs,hs[1:])]
rss=dict(source_pin_valid=source['sha256']==outer['source_sha256']==outer['source_after_sha256']==cap['source_sha256'],
 owner_source_pin_valid=owner_source['sha256']==cap['owner_source_sha256'],
 aggregation_source=[dict(line=n,text=lines[n-1]) for n in [650,654,655,656,657,663,664,744,745,746,750,754]],
 source_includes_parent="known | {self.parent['pid']}" in lines[743],
 source_records_same_aggregate='owned_rss_bytes=rss' in lines[744],
 serialized_rows_use_only_known='sorted(known)' in lines[745],
 sampled_limit_enforced='rss <= B1_SAMPLED_RSS_LIMIT_BYTES' in lines[753],
 limit=cap['limits']['owned_rss'],sample_count=len(hs),peak_bytes=peak['owned_rss_bytes'],margin_bytes=4294967296-peak['owned_rss_bytes'],peak_sample=peakpin,
 parent_pid=cap['parent']['pid'],parent_present_in_serialized_rows=sum(any(v[0]==cap['parent']['pid'] for v in s['observed_owned']) for s in hs),
 missing_projection_delta_min=min(deltas),missing_projection_delta_max=max(deltas),all_samples_under_limit=all(s['owned_rss_bytes']<=4294967296 for s in hs),
 max_inter_sample_seconds=max(intervals),nominal_sample_seconds=cap['limits']['sample_seconds'],
 aggregate_complete_by_construction_for_observed_sample=True,
 between_sample_bound_proven=False,
 residual='The aggregate already includes the foreground parent; do not add the row-sum delta again. Raw rows omit that projection, not the aggregate. The control samples RSS and is not a hard allocation limit: no bound on unobserved between-sample peaks follows from these records.')
rss['sampled_resolution']=all(rss[k] for k in ['source_pin_valid','owner_source_pin_valid','source_includes_parent','source_records_same_aggregate','serialized_rows_use_only_known','sampled_limit_enforced','all_samples_under_limit']) and rss['limit']==4294967296 and 'B1_SAMPLED_RSS_LIMIT_BYTES = 4 * GIB' in (root/'v25/harness/m1_b1_process.py').read_text()

cases=load(b/'journal-case-set.json')['cases'];selected={}
for filename in ['journal-requests.jsonl','journal-responses.jsonl']:
 pin(b/filename);found={}
 with (b/filename).open() as f:
  for i,l in enumerate(f):
   if i in [250,251,252,753]:found[str(i)]=json.loads(l)
 selected[filename]=found
pin(root/'v25/harness/m1_a3_contracts.py')
parents=[]
for p in [g,b,b/'journals',b/'journals/753']:
 s=p.lstat();parents.append(dict(path=str(p),mode=stat.S_IMODE(s.st_mode),uid=s.st_uid,gid=s.st_gid,symlink=p.is_symlink()))
fixtures=[]
for n in [250,251,252,753]:
 dpath=b/'journals'/str(n)
 if n==753:dpath=dpath/'new'
 contents=list(dpath.iterdir());actual=[]
 for p in contents:
  if p.is_file():actual.append(dict(pin=pin(p),document=json.loads(p.read_bytes())))
 case=cases[n];req=selected['journal-requests.jsonl'][str(n)];response=selected['journal-responses.jsonl'][str(n)]
 mode=stat.S_IMODE(dpath.lstat().st_mode)
 valid=(req['id']==response['id']==case['id'] and response['output']['open']==dict(error='JournalError',reason='journal_parent_permissions') and mode==case.get('parent_mode',case.get('mkdir_peer_mode')))
 if n!=753:
  raw=(dpath/'journal.jsonl').read_bytes()
  valid=valid and len(contents)==1 and len(raw)==160 and raw==bytes.fromhex(case['source_hex'])==bytes.fromhex(response['output']['retained_hex']) and actual[0]['pin']['mode']==0o600 and actual[0]['document']==dict(v=1,seq=1,event_type='effect_prepared',effect_id='e',request_digest='0'*64,payload={})
 else: valid=valid and not contents and case['new_parent'] and case['new_file'] and response['output']['retained_hex'] is None
 fixtures.append(dict(path=str(dpath),mode=mode,case=case,request=req,response_open=response['output']['open'],files=actual,empty=not contents,valid=valid))
acl=cmd(['/bin/ls','-lde',str(b),str(b/'journals'),str(b/'journals/753')])
privacy=dict(parents=parents,fixtures=fixtures,acl_stdout=acl.stdout,resolved=all(x['valid'] for x in fixtures) and all(x['mode']==0o700 and not x['symlink'] and x['uid']==os.getuid() for x in parents) and acl.returncode==0 and not any(l.lstrip().startswith(tuple(str(n)+':' for n in range(10))) for l in acl.stdout.splitlines()),
 residual='The exceptional modes are intentional negative fixtures behind owner-only traversable parents. All retained files are 0600 fixed non-sensitive 160-byte records; the mkdir race directory is empty. Do not chmod or delete fixtures.')

ip=load(r/'INPUT-PINS.json')['git_pins'][1];index=P(ip['path']);before=pin(index);s=index.stat()
runresult=load(r/'PREFIX-R17H-RESULT.json');end=datetime.datetime.fromisoformat(runresult['created_at'].replace('Z','+00:00'));start=end-datetime.timedelta(seconds=runresult['elapsed_s'])
diff=cmd(['git','--no-optional-locks','diff','--cached','--no-ext-diff','--no-textconv'])
head=cmd(['git','--no-optional-locks','rev-parse','HEAD'])
logcmd=cmd(['git','--no-optional-locks','reflog','--date=iso-strict','--format=%H %gd %gs','-8'])
gitdir=index.parent;common=gitdir.parents[1];branch=(gitdir/'HEAD').read_text().strip().removeprefix('ref: ')
logs=[]
for p in [gitdir/'logs/HEAD',common/'logs'/branch]:
 pin(p);entries=[]
 for line in p.read_text().splitlines():
  meta,msg=line.split('\t',1);ts=int(meta.rsplit(' ',2)[1]);entries.append(dict(timestamp_utc=utc(ts),epoch=ts,message=msg,in_run_window=start.timestamp()<=ts<=end.timestamp()))
 logs.append(dict(path=str(p),entries=entries))
# Parse index layout to identify optional cached extensions without writing it.
raw=index.read_bytes();version,count=struct.unpack('>II',raw[4:12]);extensions=[];parse_error=None
try:
 assert raw[:4]==b'DIRC' and version in (2,3)
 off=12
 for _ in range(count):
  base=off; flags=struct.unpack('>H',raw[off+60:off+62])[0];off+=62
  if version>=3 and flags&0x4000:off+=2
  nul=raw.index(b'\x00',off);off=base+((nul+1-base+7)//8)*8
 while off<len(raw)-20:
  sig=raw[off:off+4].decode('ascii');size=struct.unpack('>I',raw[off+4:off+8])[0]
  extensions.append(dict(signature=sig,size=size));off+=8+size
 assert off==len(raw)-20
except Exception as e:parse_error=str(e)
git=dict(current_index=before,historical_index=ip,index_mtime_utc=utc(s.st_mtime),index_ctime_utc=utc(s.st_ctime),run_start_utc=start.isoformat(),run_end_utc=end.isoformat(),index_mtime_after_end_seconds=s.st_mtime-end.timestamp(),index_ctime_after_end_seconds=s.st_ctime-end.timestamp(),
 cached_diff_empty=diff.returncode==0 and diff.stdout=='' and diff.stderr=='',head=head.stdout.strip(),reflogs=logs,
 index_layout=dict(version=version,entries=count,extensions=extensions,parse_error=parse_error),
 index_unchanged_by_queries=same(before,pin(index)),
 limitation='Current inode timestamps prove the observed current index write postdates the run. Empty staged diff and unchanged HEAD/ref logs show no staged tree/ref change. A stat/cache refresh is consistent with this evidence, but the exact actor/command and a byte-level historical stat-field diff are not proven because only the old pin, not the old index bytes, is retained.')
git['resolved']=git['cached_diff_empty'] and head.returncode==0 and git['head']=='324ca7396b7f72ce5de8555766162bed618a630f' and s.st_mtime>end.timestamp() and s.st_ctime>end.timestamp() and not any(e['in_run_window'] for l in logs for e in l['entries']) and git['index_unchanged_by_queries']
original_stable=all(same(x,pin(x['path'])) for x in [origmd,origscript,plan]) and same(next(x for x in pins.values() if x['path']==str(r/'PREFIX-R17H-INDEPENDENT-AUDIT.json')),pin(r/'PREFIX-R17H-INDEPENDENT-AUDIT.json'))
print(json.dumps(dict(format='r17h.targeted-followup-observations.v1',generated_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),index=index_resolution,rss=rss,privacy=privacy,git=git,commands=commands,evidence_pins=list(pins.values()),original_artifacts_and_plan_unchanged=original_stable),sort_keys=True))

PY
~~~
Collector exit: 0.
