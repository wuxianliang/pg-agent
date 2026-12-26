"""Independent, iterative P0 PG-text reference. Never a product runtime codec.

Numeric tokens and source bytes stay separate from the frozen Python view.
The flat node table also makes traversal and release independent of depth.
"""
from __future__ import annotations
from dataclasses import dataclass
import json
import re

from v25.harness.common import ContractError

NUMBER = re.compile(r'-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?')


def numeric_text(token: str) -> str:
    if NUMBER.fullmatch(token) is None:
        raise ContractError('pgnum_numeric_grammar')
    negative = token.startswith('-')
    body = token[1:] if negative else token
    parts = re.split('[eE]', body)
    mantissa = parts[0]
    exponent_text = parts[1] if len(parts)==2 else '0'
    exp_digits = exponent_text.lstrip('+-').lstrip('0') or '0'
    if len(exp_digits)>10:
        raise ContractError('pgnum_exponent_bound')
    exponent = int(exp_digits) * (-1 if exponent_text.startswith('-') else 1)
    if abs(exponent)>2147483647//2:
        raise ContractError('pgnum_exponent_bound')
    left, _, right = mantissa.partition('.')
    scale = max(len(right)-exponent,0)
    digits = left+right
    point = len(left)+exponent
    # Checked before expansion/allocation, even for zero. These are the source
    # numeric storage bounds, not Python/J/v2 limits. PG error cases are recorded
    # independently and never passed off as successful reference encodings.
    if scale>16383:
        raise ContractError('pgnum_expansion_bound')
    significant = digits.lstrip('0')
    if not significant:
        # numeric.c strips zero weight before packing the int16 storage weight;
        # exponent parser and display-scale bounds still apply to zero.
        return '0'+('.'+'0'*scale if scale else '')
    if point-len(digits)+len(significant)>131072:
        raise ContractError('pgnum_expansion_bound')
    if point<=0:
        output='0.'+'0'*(-point)+digits
    elif point>=len(digits):
        output=digits+'0'*(point-len(digits))
    else:
        output=digits[:point]+'.'+digits[point:]
    whole, separator, fraction=output.partition('.')
    output=(whole.lstrip('0') or '0')+(separator+fraction if separator else '')
    return ('-' if negative else '')+output


@dataclass(frozen=True)
class ParsedSource:
    raw: bytes
    nodes: tuple
    root: int
    spans: tuple


def parse_source(raw: bytes) -> ParsedSource:
    text=raw.decode('utf-8')
    nodes=[]
    spans=[]
    # Frame is [kind, node-index, state, pending-key]. Nodes hold only integer
    # references, never recursively nested containers.
    frames=[['root',None,'value',None]]
    root=None
    i=0
    def whitespace():
        nonlocal i
        while i<len(text) and text[i] in ' \r\n\t': i+=1
    def attach(index):
        nonlocal root
        f=frames[-1]
        if f[0]=='root': root=index; f[2]='end'
        elif f[0]=='array': nodes[f[1]][1].append(index); f[2]='comma'
        else: nodes[f[1]][1][f[3]]=index; f[2]='comma'; f[3]=None
    def string():
        nonlocal i
        value,end=json.decoder.scanstring(text,i+1,True)
        i=end
        if '\x00' in value: raise ContractError('pgnum_pg_nul')
        if any(0xd800<=ord(c)<=0xdfff for c in value):
            raise ContractError('pgnum_pg_unicode')
        return value
    while frames:
        whitespace(); f=frames[-1]; state=f[2]
        if state=='end':
            if i!=len(text): raise ContractError('pgnum_trailing_source')
            frames.pop(); continue
        if state=='colon':
            if i>=len(text) or text[i]!=':': raise ContractError('pgnum_colon')
            i+=1; f[2]='value'; continue
        if state=='comma':
            end=']' if f[0]=='array' else '}'
            if i<len(text) and text[i]==end:
                spans[f[1]][1]=i+1;frames.pop();i+=1;continue
            if i>=len(text) or text[i]!=',': raise ContractError('pgnum_comma')
            i+=1;f[2]='key' if f[0]=='object' else 'value';continue
        if state in ('key','key_or_end'):
            if state=='key_or_end' and i<len(text) and text[i]=='}':
                spans[f[1]][1]=i+1;frames.pop();i+=1;continue
            if i>=len(text) or text[i]!='"': raise ContractError('pgnum_key')
            f[3]=string();f[2]='colon';continue
        if state=='value_or_end' and i<len(text) and text[i]==']':
            spans[f[1]][1]=i+1;frames.pop();i+=1;continue
        if i>=len(text): raise ContractError('pgnum_incomplete_source')
        c=text[i];index=len(nodes)
        spans.append([i,None])
        if c in '{[':
            kind='object' if c=='{' else 'array'
            nodes.append([kind,{} if c=='{' else []]);attach(index)
            frames.append([kind,index,'key_or_end' if c=='{' else 'value_or_end',None]);i+=1
        elif c=='"':
            nodes.append(['string',string()]);attach(index)
        else:
            match=NUMBER.match(text,i)
            if match:
                nodes.append(['number',match.group()]);i=match.end();attach(index)
            else:
                literal=next((word for word in ('true','false','null') if text.startswith(word,i)),None)
                if literal is None: raise ContractError('pgnum_value')
                nodes.append(['literal',literal]);i+=len(literal);attach(index)
        if c not in '{[': spans[index][1]=i
    if root is None: raise ContractError('pgnum_missing_root')
    return ParsedSource(raw,tuple(nodes),root,tuple(tuple(s) for s in spans))


def descriptor_span(wire: bytes) -> tuple[int,int]:
    if wire[:1]!=b'\x01': raise ContractError('pin_exact_source_missing')
    try:
        parsed=parse_source(wire[1:]);kind,root=parsed.nodes[parsed.root]
        if kind!='object': raise KeyError()
        kind,items=parsed.nodes[root['items']]
        if kind!='array' or len(items)!=1: raise KeyError()
        kind,item=parsed.nodes[items[0]]
        if kind!='object': raise KeyError()
        start,end=parsed.spans[item['descriptor']]
        text=wire[1:].decode('utf-8')
        return 1+len(text[:start].encode()),1+len(text[:end].encode())
    except (KeyError,IndexError,TypeError):
        raise ContractError('pin_exact_source_binding') from None


def reference_outcome(raw: bytes):
    """Independent PG18 UTF8 acceptance and stable SQLSTATE classification."""
    try: return exact_text(raw),None
    except UnicodeDecodeError: return None,'22021'
    except (ValueError,IndexError): return None,'22P02'
    except ContractError as exc:
        if str(exc) in ('pgnum_exponent_bound','pgnum_expansion_bound'): return None,'22003'
        if str(exc)=='pgnum_pg_nul': return None,'22P05'
        return None,'22P02'


def exact_text(raw: bytes) -> bytes:
    source=parse_source(raw)
    out=[]
    stack=[('node',source.root)]
    while stack:
        tag,item=stack.pop()
        if tag=='text': out.append(item);continue
        kind,value=source.nodes[item]
        if kind=='number': out.append(numeric_text(value))
        elif kind=='literal': out.append(value)
        elif kind=='string': out.append(json.dumps(value,ensure_ascii=False))
        elif kind=='array':
            stack.append(('text',']'))
            for index in range(len(value)-1,-1,-1):
                stack.append(('node',value[index]))
                if index: stack.append(('text',', '))
            stack.append(('text','['))
        else:
            keys=sorted(value,key=lambda k:(len(k.encode()),k.encode()))
            stack.append(('text','}'))
            for index in range(len(keys)-1,-1,-1):
                key=keys[index]
                stack.extend([('node',value[key]),('text',': '),('text',json.dumps(key,ensure_ascii=False))])
                if index: stack.append(('text',', '))
            stack.append(('text','{'))
    return ''.join(out).encode('utf-8')
