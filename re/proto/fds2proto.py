#!/usr/bin/env python3
"""Convert protobuf FileDescriptorSet text dumps into .proto source files.

The game ships its protocol as binary FileDescriptorSet blobs.  Dumping them
with::

    protoc --decode=google.protobuf.FileDescriptorSet \
        /usr/include/google/protobuf/descriptor.proto < ncmd_cs.proto

produces the protobuf text format consumed here.  Each ``file { ... }`` block
becomes one ``.proto`` file (the name is taken from the descriptor).

Usage:
    python3 fds2proto.py <input_dir> <output_dir>
"""

import os
import re
import sys

TOKEN_RE = re.compile(r'"(?:\\.|[^"\\])*"|[A-Za-z_][A-Za-z0-9_.]*|-?\d+|[{}:]')


def tokenize(text):
    return TOKEN_RE.findall(text)


class Parser:
    """Minimal parser for protobuf's text format (key: value / key { ... })."""

    def __init__(self, tokens):
        self.t = tokens
        self.i = 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def pop(self):
        v = self.t[self.i]
        self.i += 1
        return v

    def parse_body(self, top=False):
        out = {}
        while True:
            tok = self.peek()
            if tok is None:
                if top:
                    return out
                raise ValueError('unexpected end of input')
            if tok == '}':
                self.pop()
                return out
            key = self.pop()
            nxt = self.peek()
            if nxt == ':':
                self.pop()
                val = self.parse_scalar(self.pop())
            elif nxt == '{':
                self.pop()
                val = self.parse_body()
            else:
                raise ValueError('unexpected token %r after key %r' % (nxt, key))
            out.setdefault(key, []).append(val)

    @staticmethod
    def parse_scalar(tok):
        if tok.startswith('"'):
            raw = tok[1:-1]
            try:
                return raw.encode('latin-1', 'backslashreplace').decode('unicode_escape')
            except Exception:
                return raw
        return tok


def parse_dump(path):
    with open(path, 'r', encoding='utf-8', errors='replace') as fh:
        text = fh.read()
    return Parser(tokenize(text)).parse_body(top=True)


def one(node, key, default=None):
    vals = node.get(key)
    return vals[0] if vals else default


def many(node, key):
    return node.get(key, [])


TYPE_MAP = {
    'TYPE_DOUBLE': 'double',
    'TYPE_FLOAT': 'float',
    'TYPE_INT64': 'int64',
    'TYPE_UINT64': 'uint64',
    'TYPE_INT32': 'int32',
    'TYPE_FIXED64': 'fixed64',
    'TYPE_FIXED32': 'fixed32',
    'TYPE_BOOL': 'bool',
    'TYPE_STRING': 'string',
    'TYPE_GROUP': 'group',
    'TYPE_MESSAGE': 'message',
    'TYPE_BYTES': 'bytes',
    'TYPE_UINT32': 'uint32',
    'TYPE_ENUM': 'enum',
    'TYPE_SFIXED32': 'sfixed32',
    'TYPE_SFIXED64': 'sfixed64',
    'TYPE_SINT32': 'sint32',
    'TYPE_SINT64': 'sint64',
}


def full_name(pkg, parts):
    return '.'.join([p for p in [pkg] + parts if p])


class Generator:
    def __init__(self, files):
        self.files = files
        # Full type name -> package that declares it.  Used to decide between a
        # package-relative reference and a fully-qualified one.
        self.pkg_of = {}
        for f in files:
            pkg = one(f, 'package', '')
            for m in many(f, 'message_type'):
                self._walk_message(pkg, [], m)
            for e in many(f, 'enum_type'):
                self.pkg_of[full_name(pkg, [one(e, 'name')])] = pkg

    def _walk_message(self, pkg, prefix, msg):
        name = one(msg, 'name')
        parts = prefix + [name]
        self.pkg_of[full_name(pkg, parts)] = pkg
        for nested in many(msg, 'nested_type'):
            self._walk_message(pkg, parts, nested)
        for enum in many(msg, 'enum_type'):
            self.pkg_of[full_name(pkg, parts + [one(enum, 'name')])] = pkg

    def ref(self, type_name, cur_pkg):
        """Return a type reference resolvable from *cur_pkg*."""
        tn = one({'t': [type_name]}, 't')
        if tn.startswith('.'):
            tn = tn[1:]
        if self.pkg_of.get(tn) == cur_pkg:
            return tn[len(cur_pkg) + 1:] if cur_pkg else tn
        return '.' + tn

    def field_type(self, field, cur_pkg):
        kind = one(field, 'type', '')
        if kind in ('TYPE_MESSAGE', 'TYPE_ENUM'):
            return self.ref(one(field, 'type_name', ''), cur_pkg)
        return TYPE_MAP.get(kind, kind.lower().replace('type_', ''))

    def emit_enum(self, enum, indent):
        pad = '  ' * indent
        lines = [pad + 'enum %s {' % one(enum, 'name')]
        for val in many(enum, 'value'):
            lines.append('%s  %s = %s;' % (pad, one(val, 'name'), one(val, 'number')))
        lines.append(pad + '}')
        return lines

    def emit_message(self, msg, indent, cur_pkg):
        pad = '  ' * indent
        lines = [pad + 'message %s {' % one(msg, 'name')]

        for enum in many(msg, 'enum_type'):
            lines.extend(self.emit_enum(enum, indent + 1))
            lines.append('')

        for field in many(msg, 'field'):
            lines.append(pad + '  ' + self.emit_field(field, cur_pkg))

        for nested in many(msg, 'nested_type'):
            lines.append('')
            lines.extend(self.emit_message(nested, indent + 1, cur_pkg))

        lines.append(pad + '}')
        return lines

    def emit_field(self, field, cur_pkg):
        label = one(field, 'label', 'LABEL_OPTIONAL')
        prefix = 'repeated ' if label == 'LABEL_REPEATED' else ''
        return '%s%s %s = %s;' % (
            prefix,
            self.field_type(field, cur_pkg),
            one(field, 'name'),
            one(field, 'number'),
        )

    def emit_file(self, fdesc):
        pkg = one(fdesc, 'package', '')
        lines = ['syntax = "proto3";', '']
        if pkg:
            lines += ['package %s;' % pkg, '']
        deps = many(fdesc, 'dependency')
        for dep in deps:
            lines.append('import "%s";' % dep)
        if deps:
            lines.append('')

        for enum in many(fdesc, 'enum_type'):
            lines.extend(self.emit_enum(enum, 0))
            lines.append('')
        for msg in many(fdesc, 'message_type'):
            lines.extend(self.emit_message(msg, 0, pkg))
            lines.append('')

        body = '\n'.join(lines).rstrip() + '\n'
        return re.sub(r'\n{3,}', '\n\n', body)


def main(in_dir, out_dir):
    descriptors = []
    for name in sorted(os.listdir(in_dir)):
        if name.endswith('.txt'):
            descriptors.extend(many(parse_dump(os.path.join(in_dir, name)), 'file'))

    gen = Generator(descriptors)
    os.makedirs(out_dir, exist_ok=True)
    for fdesc in descriptors:
        filename = one(fdesc, 'name')
        if not filename:
            continue
        path = os.path.join(out_dir, filename)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        src = gen.emit_file(fdesc)
        with open(path, 'w') as fh:
            fh.write(src)
        print('%-32s %6d bytes' % (filename, len(src)))
    print('%d proto files written to %s' % (len(descriptors), out_dir))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
