#!/usr/bin/env python3
"""repoprompt-ce Foundation 依赖审计器
按 embedded-wasm 迁移决策树对每个 swift 文件分层:
  E0 无 Foundation/无硬依赖      —— embedded-ready (仅受语言子集约束)
  E1 仅 Foundation 可替换值类型   —— shim 迁移, 成本正比于使用量
  E2 IO/系统耦合                 —— 需 host-mediated capability 重构 或 process-body
  E3 Apple 平台框架耦合           —— 需逐案评估 (CryptoKit/CoreServices/Darwin/os.log)
并统计语言子集风险 (existentials/reflection/动态 cast) 作为正交维度。
覆盖率以 LOC 加权。
"""
import os, re, sys, csv, json
from collections import defaultdict

ROOT = "/Users/wxl/Projects/repoprompt-ce/Sources"
# 库 target (排除 app shell / executable / C 桥)
LIB_TARGETS = [
    "RepoPromptFoundation", "RepoPromptShared", "RepoPromptWorkspaceCore",
    "RepoPromptWorkspaceContext", "RepoPromptCodeMapCore", "RepoPromptRegexCore",
    "RepoPromptFileSystem", "RepoPromptPersistence", "RepoPromptVCS",
    "RepoPromptProcess", "RepoPromptMCPCore", "RepoPromptMCPServer",
    "RepoPromptDomainRuntime", "RepoPromptSettingsCore", "RepoPromptAIContracts",
    "RepoPromptHTTPProviders", "RepoPromptClaudeProvider", "RepoPromptCodexProvider",
    "RepoPromptACPProviders", "RepoPromptAgentRuntime", "RepoPromptAgentProviderContracts",
    "RepoPromptProviderQuota", "RepoPromptInstrumentation", "RepoPromptSecureStorage",
]

# ---- 符号证据表 (编译为正则) ----
# E2 硬 IO: 在 wasm-freestanding 中物理不存在, 必须重构为 capability
HARD_IO = [
    r"\bFileManager\b", r"\bFileHandle\b", r"\bURLSession\b", r"\bProcess\s*\(",
    r"\bProcess\.",
    r"\bPipe\s*\(", r"\bBundle\b", r"\bUserDefaults\b", r"\bNotificationCenter\b",
    r"\bRunLoop\b", r"\bTimer\b", r"\bThread\b", r"\bOperationQueue\b",
    r"\bInputStream\b", r"\bOutputStream\b", r"\bData\s*\(\s*contentsOf",
    r"\.write\s*\(\s*to\s*:", r"\bNSTemporaryDirectory\b", r"\bNSHomeDirectory\b",
    r"\bProcessInfo\b", r"\bfopen\b", r"\bstat\s*\(", r"\blstat\s*\(", r"\bopen\s*\(",
    r"\bread\s*\(\s*fd", r"\bPOSIXError\b", r"\baccess\s*\(", r"\bmkdir\s*\(",
    r"\bunlink\s*\(", r"\brename\s*\(", r"\bsymlink\b", r"\breadlink\b",
    r"\bchmod\b", r"\bfcntl\b", r"\bioctl\b", r"\bsocket\s*\(", r"\bconnect\s*\(",
    r"\bDistributedNotificationCenter\b", r"\bNSWorkspace\b", r"\bXMLParser\b",
    r"\bPropertyListSerialization\b", r"\bPropertyListEncoder\b", r"\bPropertyListDecoder\b",
]
# E3 Apple 平台框架 (import 级 + 符号级)
APPLE_HARD_IMPORTS = [
    "CryptoKit", "CoreServices", "Security", "Combine", "SwiftUI", "AppKit",
    "UIKit", "os", "OSLog", "Network", "CoreFoundation", "SystemConfiguration",
    "Darwin", "Glibc", "FSEvents", "ApplicationServices", "IOKit",
]
# E3 中可 shim 的子类 (降低严重度标记): os.log 可换 facade, CryptoKit SHA 可换 vendored
SHIMABLE_APPLE = ["os.log", "OSLog", "os_log", "Logger"]
# E1 可替换值类型 (纯计算, 但 embedded 无 Foundation, 需 shim/替换)
VALUE_TYPES = [
    r"\bData\b", r"\bJSONEncoder\b", r"\bJSONDecoder\b", r"\bJSONSerialization\b",
    r"\bDate\b", r"\bDateFormatter\b", r"\bISO8601DateFormatter\b", r"\bUUID\b",
    r"\bURL\b", r"\bDecimal\b", r"\bCharacterSet\b", r"\bNSRange\b", r"\bScanner\b",
    r"\bAttributedString\b", r"\bMeasurement\b", r"\bNSRegularExpression\b",
    r"\bString\s*\(\s*format", r"\bLocale\b", r"\bCalendar\b", r"\bTimeZone\b",
    r"\bNumberFormatter\b", r"\bByteCountFormatter\b", r"\bDateComponents\b",
    r"\bDateInterval\b", r"\bPersonNameComponents\b", r"\bDataEncoder\b",
    r"\bNSString\b", r"\bNSArray\b", r"\bNSDictionary\b", r"\bNSIndexSet\b",
]
# 语言子集风险 (embedded 约束, 正交维度)
LANG_PATTERNS = {
    "mirror": r"\bMirror\b",
    "existential_any": r"[:(,]\s*any\s+[A-Z]",
    "dynamic_cast": r"\bas[?!]\b",
    "objc": r"@objc\b|\bNSObject\b",
    "ns_enum": r"@objc\s+enum",
}

def compile_any(pats):
    return [re.compile(p) for p in pats]

HARD_IO_RE = compile_any(HARD_IO)
VALUE_RE = compile_any(VALUE_TYPES)
LANG_RE = {k: re.compile(v) for k, v in LANG_PATTERNS.items()}
IMPORT_RE = re.compile(r"^\s*(?:@_exported\s+)?import\s+(?:struct\s+|class\s+|enum\s+)?(\S+)", re.M)

def strip_comments(src):
    src = re.sub(r"//[^\n]*", "", src)
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return src

rows = []
for target in LIB_TARGETS:
    tdir = os.path.join(ROOT, target)
    if not os.path.isdir(tdir):
        continue
    for dirpath, _, files in os.walk(tdir):
        for f in sorted(files):
            if not f.endswith(".swift"):
                continue
            path = os.path.join(dirpath, f)
            try:
                src = open(path, encoding="utf-8").read()
            except Exception:
                continue
            loc = src.count("\n") + 1
            code = strip_comments(src)
            imports = IMPORT_RE.findall(src)
            has_foundation = "Foundation" in imports or "FoundationEssentials" in imports
            apple_imports = [i for i in imports if i in APPLE_HARD_IMPORTS]
            hard_hits = sum(len(r.findall(code)) for r in HARD_IO_RE)
            val_hits = sum(len(r.findall(code)) for r in VALUE_RE)
            lang = {k: len(r.findall(code)) for k, r in LANG_RE.items()}
            # 分层判定
            if apple_imports:
                tier = "E3"
            elif hard_hits > 0:
                tier = "E2"
            elif not has_foundation:
                tier = "E0"
            elif val_hits > 0 or has_foundation:
                tier = "E1"
            else:
                tier = "E0"
            rows.append({
                "target": target, "file": os.path.relpath(path, ROOT),
                "loc": loc, "tier": tier,
                "foundation": has_foundation,
                "apple_imports": ";".join(apple_imports),
                "hard_io_hits": hard_hits, "value_hits": val_hits,
                **{f"lang_{k}": v for k, v in lang.items()},
            })

out = sys.argv[1] if len(sys.argv) > 1 else "/Users/wxl/Projects/pg-agent/v26/audit"
os.makedirs(out, exist_ok=True)
with open(f"{out}/per_file.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

# 汇总: per-target per-tier LOC + 文件数
rollup = defaultdict(lambda: defaultdict(lambda: [0, 0]))
for r in rows:
    rollup[r["target"]][r["tier"]][0] += 1
    rollup[r["target"]][r["tier"]][1] += r["loc"]

print(f"{'target':<34} {'E0':>12} {'E1':>12} {'E2':>12} {'E3':>12} {'E0+E1 LOC%':>10}")
tot = defaultdict(lambda: [0, 0])
for t in sorted(rollup):
    tiers = rollup[t]
    line = f"{t:<34}"
    all_loc = sum(v[1] for v in tiers.values())
    for tier in ["E0", "E1", "E2", "E3"]:
        nf, nl = tiers.get(tier, [0, 0])
        line += f" {nf:>4}f/{nl//1000:>5}k"
        tot[tier][0] += nf; tot[tier][1] += nl
    portable = sum(tiers.get(x, [0,0])[1] for x in ["E0","E1"])
    line += f" {100*portable/max(all_loc,1):>8.0f}%"
    print(line)
allt = sum(v[1] for v in tot.values())
print(f"{'TOTAL':<34}", end="")
for tier in ["E0", "E1", "E2", "E3"]:
    print(f" {tot[tier][0]:>4}f/{tot[tier][1]//1000:>5}k", end="")
portable = tot["E0"][1] + tot["E1"][1]
print(f" {100*portable/max(allt,1):>8.0f}%")
print(f"\n总计 LOC={allt:,}  E0={tot['E0'][1]:,}  E1={tot['E1'][1]:,}  E2={tot['E2'][1]:,}  E3={tot['E3'][1]:,}")
