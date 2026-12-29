#!/usr/bin/env python3
"""Build the Strinova lobby protocol catalog.

Inputs (all already produced by the RE pipeline):
  * strinova-emu/work/proto_txt/*.txt   -- FileDescriptorSet text dumps
  * re/lua/src/.../ProtoEnumDefine.lua  -- NID_* command id enum
  * re/lua/src/.../ProtoStructDefine.lua-- `Proto.Msg.x = Def(...)` bindings

Outputs:
  * re/proto/catalog.json               -- machine readable catalog
  * re/report/protocol_catalog.md       -- human readable table
  * re/proto/lobby_protocol.py          -- small helper module for the emulator
"""

import glob
import importlib.util
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FDS_DIR = os.path.join(ROOT, 'strinova-emu/work/proto_txt')
LUA_DEF_DIR = os.path.join(
    ROOT, 're/lua/src/PM/Content/Script/LuaProto/LuaProtoPublicDef')
OUT_JSON = os.path.join(ROOT, 're/proto/catalog.json')
OUT_MD = os.path.join(ROOT, 're/report/protocol_catalog.md')
OUT_PY = os.path.join(ROOT, 're/proto/lobby_protocol.py')


def load_fds_parser():
    path = os.path.join(ROOT, 're/proto/fds2proto.py')
    spec = importlib.util.spec_from_file_location('fds2proto', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build_message_registry(fds):
    """full message name -> {file, package, fields, nested}."""
    reg = {}
    for path in sorted(glob.glob(os.path.join(FDS_DIR, '*.txt'))):
        root = fds.parse_dump(path)
        for fdesc in fds.many(root, 'file'):
            fname = fds.one(fdesc, 'name')
            pkg = fds.one(fdesc, 'package', '')

            def walk(msg, prefix):
                parts = prefix + [fds.one(msg, 'name')]
                full = '.'.join(([pkg] if pkg else []) + parts)
                fields = []
                for f in fds.many(msg, 'field'):
                    fields.append({
                        'name': fds.one(f, 'name'),
                        'number': int(fds.one(f, 'number')),
                        'label': fds.one(f, 'label'),
                        'type': fds.one(f, 'type'),
                        'type_name': fds.one(f, 'type_name', ''),
                    })
                fields.sort(key=lambda x: x['number'])
                reg[full] = {
                    'file': fname,
                    'package': pkg,
                    'message': fds.one(msg, 'name'),
                    'fields': fields,
                }
                for nested in fds.many(msg, 'nested_type'):
                    walk(nested, parts)

            for msg in fds.many(fdesc, 'message_type'):
                walk(msg, [])

    # Collapse scalar type names to proto spellings, message refs to short name.
    scalar = {
        'TYPE_DOUBLE': 'double', 'TYPE_FLOAT': 'float', 'TYPE_INT64': 'int64',
        'TYPE_UINT64': 'uint64', 'TYPE_INT32': 'int32', 'TYPE_FIXED64': 'fixed64',
        'TYPE_FIXED32': 'fixed32', 'TYPE_BOOL': 'bool', 'TYPE_STRING': 'string',
        'TYPE_BYTES': 'bytes', 'TYPE_UINT32': 'uint32', 'TYPE_ENUM': 'enum',
        'TYPE_SFIXED32': 'sfixed32', 'TYPE_SFIXED64': 'sfixed64',
        'TYPE_SINT32': 'sint32', 'TYPE_SINT64': 'sint64',
    }
    for info in reg.values():
        for f in info['fields']:
            if f['type'] in ('TYPE_MESSAGE', 'TYPE_ENUM'):
                f['type'] = f['type_name'].lstrip('.').rsplit('.', 1)[-1]
                f['kind'] = 'message' if f['type_name'] else 'scalar'
            else:
                f['type'] = scalar.get(f['type'], f['type'].lower())
                f['kind'] = 'scalar'
            f.pop('type_name', None)
    return reg


def parse_ncmd_enum(path):
    text = open(path, encoding='utf-8', errors='replace').read()
    m = re.search(r'Proto\.Enum\.NCmdId\s*=\s*\{(.*?)\n\}', text, re.S)
    if not m:
        raise SystemExit('NCmdId enum not found')
    enum = {}
    for name, value in re.findall(r'(\w+)\s*=\s*(\d+)', m.group(1)):
        enum[int(value)] = name
    return enum


def iter_def_calls(text):
    """Yield (lua_name, call_text) for every `Proto.Msg.x = Def(...)`."""
    marker = 'Def('
    for m in re.finditer(r'Proto\.Msg\.(\w+)\s*=\s*Def\(', text):
        start = m.end() - len(marker)
        i = m.end()
        depth = 1
        in_str = False
        while i < len(text) and depth:
            c = text[i]
            if in_str:
                if c == '\\':
                    i += 1
                elif c == '"':
                    in_str = False
            elif c == '"':
                in_str = True
            elif c == '(':
                depth += 1
            elif c == ')':
                depth -= 1
            i += 1
        yield m.group(1), text[start:i]


def main():
    fds = load_fds_parser()
    registry = build_message_registry(fds)
    enum = parse_ncmd_enum(os.path.join(LUA_DEF_DIR, 'ProtoEnumDefine.lua'))
    name_by_id = enum

    struct_text = open(os.path.join(LUA_DEF_DIR, 'ProtoStructDefine.lua'),
                       encoding='utf-8', errors='replace').read()

    bound = {}      # id -> entry
    lua_only = []   # Def() without a command binding
    mismatches = [] # lua binding points at a missing proto message

    for lua_name, call in iter_def_calls(struct_text):
        fq = re.search(r'Def\("([^"]+)"', call)
        if not fq:
            mismatches.append((lua_name, 'no fq name'))
            continue
        full = fq.group(1).lstrip('.')
        cmd_names = re.findall(r'NCmdId\.(\w+)', call)
        msg = registry.get(full)
        if msg is None:
            mismatches.append((lua_name, full))
            msg = {'file': '?', 'package': '?', 'message': full.rsplit('.', 1)[-1],
                   'fields': []}

        if not cmd_names:
            lua_only.append({'lua_name': lua_name, 'full_name': full,
                             'fields': msg['fields']})
            continue

        bind = enum_reverse(enum).get(cmd_names[0])
        if bind is None:
            mismatches.append((lua_name, cmd_names[0]))
            continue

        is_ntf = False
        res_id = None
        if len(cmd_names) > 1:
            res_id = enum_reverse(enum).get(cmd_names[1])
        if re.search(r',\s*true\s*\)\s*$', call):
            is_ntf = True
            res_id = None
        kind = 'ntf' if is_ntf else (
            'req' if lua_name.endswith('_req') else
            'res' if lua_name.endswith('_res') else 'msg')
        bound[bind] = {
            'id': bind,
            'nid': name_by_id.get(bind, ''),
            'lua_name': lua_name,
            'message': msg['message'],
            'full_name': full,
            'file': msg['file'],
            'kind': kind,
            'is_ntf': is_ntf,
            'response_id': res_id,
            'fields': msg['fields'],
        }

    # Pair requests with their responses (from the Def() binding).
    by_id = {e['id']: e for e in bound.values()}
    for e in by_id.values():
        if e['response_id'] and e['response_id'] in by_id:
            by_id[e['response_id']]['request_id'] = e['id']

    entries = [bound[i] for i in sorted(bound)]
    uncovered_ids = sorted(set(enum) - {0} - set(bound))

    catalog = {
        'entries': entries,
        'unbound_messages': sorted(lua_only, key=lambda x: x['full_name']),
        'uncovered_ids': [{'id': i, 'nid': enum[i]} for i in uncovered_ids],
        'mismatches': [{'lua_name': a, 'detail': b} for a, b in mismatches],
    }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, 'w') as fh:
        json.dump(catalog, fh, indent=1, sort_keys=False)

    write_markdown(catalog, len(registry))
    write_python(catalog)
    print('bound commands : %d' % len(entries))
    print('unbound structs: %d' % len(lua_only))
    print('NIDs without a Def binding: %d' % len(uncovered_ids))
    print('lua/proto mismatches      : %d' % len(mismatches))
    print('wrote %s' % OUT_JSON)
    print('wrote %s' % OUT_MD)
    print('wrote %s' % OUT_PY)


def enum_reverse(enum):
    if not hasattr(enum_reverse, 'rev'):
        enum_reverse.rev = {name: cid for cid, name in enum.items()}
    return enum_reverse.rev


def write_markdown(catalog, registry_size):
    lines = [
        '# Strinova lobby protocol catalog',
        '',
        'Generated from the game\'s own binary `FileDescriptorSet` protocol dumps',
        '(' + str(registry_size) + ' message types) and the Lua `Def(...)` bindings in',
        '`Script/LuaProto/LuaProtoPublicDef/ProtoStructDefine.lua`.',
        '',
        '## Summary',
        '',
        '| metric | count |',
        '| --- | --- |',
        '| proto messages | %d |' % registry_size,
        '| command-bound messages | %d |' % len(catalog['entries']),
        '| unbound (config/value) structs | %d |' % len(catalog['unbound_messages']),
        '| NID ids without a Lua binding | %d |' % len(catalog['uncovered_ids']),
        '| Lua/proto mismatches | %d |' % len(catalog['mismatches']),
        '',
        '## Commands',
        '',
        'Direction is inferred from the `_req`/`_res`/`_ntf` suffix.  `res id` is',
        'the response command the client expects for a request.',
        '',
        '| id | NID | message | full name | res id | fields |',
        '| ---: | --- | --- | --- | ---: | --- |',
    ]
    for e in catalog['entries']:
        fields = ', '.join('%s:%s' % (f['name'], f['type']) for f in e['fields'])
        res = e.get('response_id') or ''
        lines.append('| %d | %s | %s | `%s` | %s | %s |' % (
            e['id'], e['nid'], e['message'], e['full_name'], res, fields or '-'))

    if catalog['uncovered_ids']:
        lines += ['', '## NIDs with no Lua `Def` binding', '']
        for item in catalog['uncovered_ids']:
            lines.append('- %d `%s`' % (item['id'], item['nid']))

    if catalog['mismatches']:
        lines += ['', '## Mismatches', '']
        for item in catalog['mismatches']:
            lines.append('- `%s`: %s' % (item['lua_name'], item['detail']))

    lines += ['', '## Unbound structs (config / value types)', '']
    for item in catalog['unbound_messages']:
        lines.append('- `%s` (%d fields)' % (item['full_name'], len(item['fields'])))
    lines.append('')

    with open(OUT_MD, 'w') as fh:
        fh.write('\n'.join(lines))


def write_python(catalog):
    lines = [
        '"""Command id <-> protobuf message map (generated).',
        '',
        'Import the generated bindings with `re/proto/python` on sys.path.',
        '"""',
        '',
        'CMD_TO_MESSAGE = {',
    ]
    for e in catalog['entries']:
        lines.append('    %d: %r,' % (e['id'], e['message']))
    lines += ['}', '', 'CMD_TO_FULL_NAME = {']
    for e in catalog['entries']:
        lines.append('    %d: %r,' % (e['id'], e['full_name']))
    lines += ['}', '', 'REQ_TO_RES = {']
    for e in catalog['entries']:
        if e.get('response_id'):
            lines.append('    %d: %d,' % (e['id'], e['response_id']))
    lines += ['}', '', 'RES_TO_REQ = {v: k for k, v in REQ_TO_RES.items()}', '']
    with open(OUT_PY, 'w') as fh:
        fh.write('\n'.join(lines))


if __name__ == '__main__':
    main()
