"""Bounded P0 reference process policy, not a product sandbox or owner.

Build tools and the disposable PostgreSQL fixture are infrastructure. Runtime
probe/replay children get narrower image sets. Every descendant inherits the
same deny-network / deny-exec policy; hashes bind the trusted images, and source
closure binds the Python argv producer. Fork remains necessary for PostgreSQL.
"""
from pathlib import Path
import ast
import json
import shutil
import sys
from v25.harness.common import ContractError,sha256


def images_identity(paths):
    rows=[]
    for name in sorted({str(Path(p).resolve(strict=True)) for p in paths}):
        path=Path(name)
        if not path.is_file():raise ContractError('reference_exec_image_missing')
        raw=path.read_bytes();rows.append(dict(path=name,size=len(raw),sha256=sha256(raw)))
    return rows


def restrict_exec(profile,paths):
    images=images_identity(paths)
    rules=['(deny process-exec)']
    rules.extend('(allow process-exec (literal '+json.dumps(row['path'])+'))' for row in images)
    return profile+'\n'+'\n'.join(rules),images


PG_BIN=Path('/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin')
PG_TOOLS=('initdb','pg_ctl','postgres','pg_config')


def fixture_policy():
    # This existing, pinned installation is the actual fixture runtime. No
    # package lookup/download or fallback to another PostgreSQL is permitted.
    paths=[shutil.which('uv'),sys.executable,'/bin/sh','/bin/bash',*[PG_BIN/name for name in PG_TOOLS]]
    profile='(version 1)\n(allow default)\n(deny network*)\n(allow network* (local unix-socket))\n(allow network* (remote unix-socket))'
    profile,images=restrict_exec(profile,paths)
    # The fixture's provenance is the native PostgreSQL build it executes. The
    # external editable Python tree is not a fixture source: no B1 process
    # imports it, and pinning it would bind B1 to unrelated pgembed development.
    sources=images_identity([PG_BIN/name for name in PG_TOOLS])
    return profile,images,sources


def source_native_check(raw):
    tree=ast.parse(raw)
    forbidden={'ctypes','cffi','_ctypes','_posixsubprocess'}
    for node in ast.walk(tree):
        names=[]
        if isinstance(node,ast.Import):names=[a.name.split('.')[0] for a in node.names]
        elif isinstance(node,ast.ImportFrom):names=[(node.module or '').split('.')[0]]
        elif isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in ('eval','exec'):
            raise ContractError('reference_native_source_entry')
        if forbidden.intersection(names):raise ContractError('reference_native_source_entry')


def reference_source_closure(root):
    # Check the files actually imported in this reference process. Dynamic
    # fixture import is covered separately by its pinned sources/OS policy.
    rows=[]
    for module in tuple(sys.modules.values()):
        name=getattr(module,'__file__',None)
        if not name:continue
        path=Path(name).resolve()
        if path.is_relative_to(root) and path.suffix=='.py':
            raw=path.read_bytes();source_native_check(raw)
            rows.append(dict(path=path.relative_to(root).as_posix(),size=len(raw),sha256=sha256(raw)))
    return sorted({r['path']:r for r in rows}.values(),key=lambda r:r['path'])
