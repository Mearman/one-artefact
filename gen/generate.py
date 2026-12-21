#!/usr/bin/env python3
"""Generates the typed Python, Node and browser facades from schema/api.json.

The generator reads only the schema. Everything it emits is either per-operation typing derived from the schema or the generic runtime (codec and error mapping) from the templates in this directory, which is written once and does not change when an operation is added.

Usage: generate.py <schema.json> <output directory>

The output directory receives python/oa, node/oa and web/oa.
"""
import ast
import contextlib
import errno
import json
import keyword
import os
import re
import stat
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


# The deepest list nesting a schema type may have. The decoders refuse a value nested more than 64 levels (`MAX_DEPTH` in crates/core/src/wire.rs), and a request is itself a list around its arguments with a scalar at the bottom of a type, so a type nested more than about 63 deep could never be sent. The limit is a chosen margin below that.
MAX_TYPE_DEPTH = 60

# The most parameters one operation may have. A generated JavaScript function declares each parameter by name, and an engine refuses a function with too many, at a count that differs between engines and versions, so a schema past this chosen margin is refused instead of yielding a facade that does not parse. A test generates an operation at the limit and runs the gate's Python and Node syntax checks and type checks over it.
MAX_PARAMETERS = 1000

# The Python builtins a schema identifier must avoid, written out so that the verdict on a schema does not depend on the interpreter that runs the generator (`dir(builtins)` differs between versions, and with the site module). A builtin added to Python later than this list is accepted on every interpreter alike; a test requires every builtin the generated code itself uses to be in the list.
PYTHON_BUILTINS = frozenset(
    """
    ArithmeticError AssertionError AttributeError BaseException BaseExceptionGroup BlockingIOError BrokenPipeError
    BufferError BytesWarning ChildProcessError ConnectionAbortedError ConnectionError ConnectionRefusedError
    ConnectionResetError DeprecationWarning EOFError Ellipsis EncodingWarning EnvironmentError Exception
    ExceptionGroup False FileExistsError FileNotFoundError FloatingPointError FutureWarning GeneratorExit IOError
    ImportError ImportWarning IndentationError IndexError InterruptedError IsADirectoryError KeyError
    KeyboardInterrupt LookupError MemoryError ModuleNotFoundError NameError None NotADirectoryError NotImplemented
    NotImplementedError OSError OverflowError PendingDeprecationWarning PermissionError ProcessLookupError
    PythonFinalizationError RecursionError ReferenceError ResourceWarning RuntimeError RuntimeWarning
    StopAsyncIteration StopIteration SyntaxError SyntaxWarning SystemError SystemExit TabError TimeoutError True
    TypeError UnboundLocalError UnicodeDecodeError UnicodeEncodeError UnicodeError UnicodeTranslateError
    UnicodeWarning UserWarning ValueError Warning WindowsError ZeroDivisionError _IncompleteInputError
    __build_class__ __debug__ __doc__ __import__ __loader__ __name__ __package__ __spec__ abs aiter all anext any
    ascii bin bool breakpoint bytearray bytes callable chr classmethod compile complex copyright credits delattr
    dict dir divmod enumerate eval exec exit filter float format frozenset getattr globals hasattr hash help hex
    id input int isinstance issubclass iter len license list locals map max memoryview min next object oct open
    ord pow print property quit range repr reversed round set setattr slice sorted staticmethod str sum super
    tuple type vars zip
    """.split()
)

# The largest schema file read. A schema is a few kilobytes, so the limit only keeps a device or an endless file from being read into memory.
MAX_SCHEMA_BYTES = 1 << 24
SCALAR_TYPES = ("i64", "f64", "string", "bytes", "any")


def type_problem(text):
    """Why a schema type string is not one the generator can use, or None when it is."""
    if not isinstance(text, str):
        return "is not a string"
    depth = 0
    text = text.strip()
    while text.startswith("list<") and text.endswith(">"):
        depth += 1
        if depth > MAX_TYPE_DEPTH:
            # Stops at the limit, because peeling every level of a very deep type would copy the rest of the text at each one.
            return "nests lists more than %d deep" % MAX_TYPE_DEPTH
        text = text[5:-1].strip()
    if text not in SCALAR_TYPES:
        return "is not a scalar type (%s) inside list<...>" % ", ".join(SCALAR_TYPES)
    return None


def parse_type(text):
    """Parses 'list<f64>' into the nested tuple ('list', ('f64',)); the text has passed `type_problem`."""
    text = text.strip()
    if text.startswith("list<") and text.endswith(">"):
        return ("list", parse_type(text[5:-1]))
    return (text,)


def shape_problems(schema):
    """The ways the schema's JSON structure is not the one every later check reads, named by field; later checks read the fields freely once this is empty."""
    problems = []
    if not isinstance(schema, dict):
        return ["the schema is not a JSON object"]
    for key in ("errors", "operations"):
        if not isinstance(schema.get(key), list):
            problems.append("%r is missing or not a list" % key)
    if problems:
        return problems

    def string_field(owner, label, key):
        if not isinstance(owner.get(key), str):
            problems.append("%s has no string %r" % (label, key))

    for index, error in enumerate(schema["errors"]):
        label = "errors[%d]" % index
        if not isinstance(error, dict):
            problems.append("%s is not an object" % label)
            continue
        string_field(error, label, "name")
        string_field(error, label, "doc")
        if not isinstance(error.get("code"), int):
            problems.append("%s has no integer 'code'" % label)
    for index, op in enumerate(schema["operations"]):
        label = "operations[%d]" % index
        if not isinstance(op, dict):
            problems.append("%s is not an object" % label)
            continue
        string_field(op, label, "name")
        string_field(op, label, "doc")
        if not isinstance(op.get("id"), int):
            problems.append("%s has no integer 'id'" % label)
        reason = type_problem(op.get("result"))
        if reason:
            problems.append("%s result %s" % (label, reason))
        if not isinstance(op.get("params"), list):
            problems.append("%s has no list 'params'" % label)
            continue
        if len(op["params"]) > MAX_PARAMETERS:
            problems.append("%s has more than %d parameters" % (label, MAX_PARAMETERS))
            continue
        for number, param in enumerate(op["params"]):
            where = "%s params[%d]" % (label, number)
            if not isinstance(param, dict):
                problems.append("%s is not an object" % where)
                continue
            string_field(param, where, "name")
            reason = type_problem(param.get("type"))
            if reason:
                problems.append("%s type %s" % (where, reason))
    return problems


PY_ANNOTATION = {"i64": "int", "f64": "float", "string": "str", "bytes": "bytes", "any": "Any"}
TS_ANNOTATION = {"i64": "bigint", "f64": "number", "string": "string", "bytes": "Uint8Array", "any": "Value"}


def py_annotation(t):
    return "List[%s]" % py_annotation(t[1]) if t[0] == "list" else PY_ANNOTATION[t[0]]


def ts_annotation(t):
    return "%s[]" % ts_annotation(t[1]) if t[0] == "list" else TS_ANNOTATION[t[0]]


def py_type_literal(t):
    return "(%s)" % ", ".join(repr(part) if isinstance(part, str) else py_type_literal(part) for part in t) if len(t) > 1 else "(%r,)" % t[0]


def js_type_literal(t):
    return "[%s]" % ", ".join(json.dumps(part) if isinstance(part, str) else js_type_literal(part) for part in t)


# `then` is reserved because a module or exports object with a callable `then` is a thenable, so `await import(...)` would call it with two functions and the facade would never load.
JS_RESERVED = set(
    "await break case catch class const continue debugger default delete do else enum export extends false finally for function if implements import in "
    "instanceof interface let new null package private protected public return static super switch this throw true try typeof var void while with yield "
    "arguments eval async of undefined NaN Infinity then".split()
)
# Globals the JavaScript templates use: a schema name that shadowed one would break the template.
JS_GLOBALS = set(
    "Map Uint8Array DataView Float64Array Uint16Array ArrayBuffer BigInt Number Array Object Error TypeError RangeError TextEncoder TextDecoder Buffer "
    "WebAssembly URL Response Request Headers fetch process require module exports console Math JSON String Symbol Promise".split()
)
# The identifier of the core's reserved operation that answers with the digest of its schema; a schema may not use it.
SCHEMA_DIGEST_OP = 0x7FFFFFFF


def schema_digest(schema_bytes):
    """The 64-bit FNV-1a fingerprint of the schema file's bytes as a signed integer, which the core computes over the same bytes at build time. It takes bytes, never text, because a checkout may translate line endings and the core hashes the file as it is on disk."""
    hash_ = 0xCBF29CE484222325
    for byte in schema_bytes:
        hash_ = ((hash_ ^ byte) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return hash_ - (1 << 64) if hash_ >= 1 << 63 else hash_


IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9_]*")


def python_top_level_names(source):
    names = set()
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update((a.asname or a.name).split(".")[0] for a in node.names)
    return names


def javascript_top_level_names(source):
    return set(re.findall(r"^(?:async\s+)?(?:function|class|const|let|var)\s+([A-Za-z_$][\w$]*)", source, re.MULTILINE))


def facade_export_names():
    """Every name the JavaScript facades export besides the schema's own, read from the export lines of the adapter templates so a new export is reserved without a second list to keep in step."""
    names = set()
    for name in ("node.js.tmpl", "web.mjs.tmpl"):
        source = (HERE / "templates" / name).read_text(encoding="utf-8")
        names |= set(re.findall(r"\bexports\.(\w+)\s*=", source))
        for block in re.findall(r"export\s*\{([^}]*)\}", source):
            for item in block.split(","):
                parts = item.split()
                if parts and not parts[0].startswith("@@"):
                    names.add(parts[-1])
    return names


# Names that would break the TypeScript declarations if an error class took them: the predefined types, and the globals the declarations name in a parameter or result type.
TS_TYPE_NAMES = set("any never number string boolean object symbol bigint undefined unknown void null ArrayBuffer ArrayBufferView Uint8Array Response Request URL Promise Map Array Error Value".split())


def reserved_names():
    """Every name a schema identifier must avoid: the language's keywords and builtins and each top-level name the templates define, read from the templates so the list cannot drift."""
    templates = HERE / "templates"
    python = python_top_level_names((templates / "python.py.tmpl").read_text(encoding="utf-8").replace("@@", "_"))
    javascript = set()
    for name in ("js-codec.js.tmpl", "wasm-call.js.tmpl", "node.js.tmpl", "web.mjs.tmpl"):
        javascript |= javascript_top_level_names((templates / name).read_text(encoding="utf-8"))
    return set(keyword.kwlist) | PYTHON_BUILTINS | python | JS_RESERVED | JS_GLOBALS | javascript | facade_export_names()


def validate(schema):
    """Rejects a schema whose names or documentation would make a facade invalid or shadow something it relies on."""
    shape = shape_problems(schema)
    if shape:
        raise SystemExit("schema rejected:\n  " + "\n  ".join(shape))
    reserved = reserved_names()
    problems = []

    def check_name(kind, name):
        if not isinstance(name, str):
            problems.append("%s name %r is not a string" % (kind, name))
        elif not IDENTIFIER.fullmatch(name):
            problems.append("%s %r is not a letter followed by letters, digits and underscores" % (kind, name))
        elif name in reserved:
            problems.append("%s %r is reserved by a language or by the generated facades" % (kind, name))

    def check_doc(kind, name, doc):
        if not isinstance(doc, str):
            problems.append("the documentation of %s %r is not a string" % (kind, name))
            return
        # A double quote could end a docstring early (a doc ending in one makes four quotes), and a placeholder in a doc would be substituted again when the templates are filled.
        for bad in ('"', "*/", "\\", "\n", "\r", "@@"):
            if bad in doc:
                problems.append("the documentation of %s %r contains %r" % (kind, name, bad))
        # A control character (a NUL makes the Python source unparseable) or a surrogate (which cannot be written as UTF-8, so generation would fail after files were created) is refused up front.
        for character in doc:
            if ord(character) < 0x20 or 0xD800 <= ord(character) <= 0xDFFF:
                problems.append("the documentation of %s %r contains the character U+%04X" % (kind, name, ord(character)))
                break

    seen = set()
    for error in schema["errors"]:
        check_name("error", error["name"])
        if error["name"] in TS_TYPE_NAMES:
            problems.append("error %r would hide a type that the generated declarations use" % error["name"])
        check_doc("error", error["name"], error["doc"])
        if error["name"] in seen:
            problems.append("name %r is used twice" % error["name"])
        seen.add(error["name"])
    for error in schema["errors"]:
        # The code is a dictionary key in every facade and an integer on the wire, so a float or a boolean would silently become another class.
        if not isinstance(error["code"], int) or isinstance(error["code"], bool) or not 0 <= error["code"] < 2**31:
            problems.append("error %r has a code that is not an integer from 0 to 2^31 - 1" % error["name"])
    if len({e["code"] for e in schema["errors"]}) != len(schema["errors"]):
        problems.append("two errors share a code")
    if len({op["id"] for op in schema["operations"]}) != len(schema["operations"]):
        problems.append("two operations share an id")
    for op in schema["operations"]:
        # An integer in 0..=0x7fffffff, the range every adapter accepts, without the last value, which is the reserved schema digest operation.
        if not isinstance(op["id"], int) or isinstance(op["id"], bool) or not 0 <= op["id"] < SCHEMA_DIGEST_OP:
            problems.append("operation %r has an id outside 0 to 2^31 - 2, the last being reserved for the schema digest" % op["name"])
    for op in schema["operations"]:
        check_name("operation", op["name"])
        check_doc("operation", op["name"], op["doc"])
        if op["name"] in seen:
            problems.append("name %r is used twice" % op["name"])
        seen.add(op["name"])
        parameters = [p["name"] for p in op["params"]]
        for name in parameters:
            check_name("parameter", name)
        if len(set(parameters)) != len(parameters):
            problems.append("operation %r repeats a parameter name" % op["name"])
    if problems:
        raise SystemExit("schema rejected:\n  " + "\n  ".join(problems))


def is_integer_call(params, result):
    """True when there is at least one parameter and every parameter and the result are 64-bit integers, which the facades frame without the generic codec."""
    return bool(params) and result == ("i64",) and all(t == ("i64",) for _, t in params)


def python_integer_function(op, params, signature, result):
    fmt = "<BI" + "Bq" * len(params)
    frame_values = ", ".join(["7", str(len(params))] + ["3, %s" % name for name, _ in params])
    checks = " or ".join("not _is_int(%s)" % name for name, _ in params)
    return (
        "_frame_%(name)s = struct.Struct(%(fmt)r).pack\n\n\n"
        'def %(name)s(%(signature)s) -> int:\n    """%(doc)s"""\n'
        '    if %(checks)s:\n        _refuse_arguments(%(names)s)\n'
        "    try:\n        _frame = _frame_%(name)s(%(frame)s)\n"
        '    except struct.error:\n        raise OverflowError("integer out of 64-bit range") from None\n'
        "    _response = _native_call(%(id)d, _frame)\n"
        "    if not _response:\n        raise _refuse(1, \"empty response\")\n"
        "    if _response[0] == 0:\n        if len(_response) != 10 or _response[1] != 3:\n            _bad_result()\n        _value: int = _unpack_i64(_response, 2)[0]\n        return _value\n"
        "    return _fail(_response)\n"
    ) % {"name": op["name"], "fmt": fmt, "signature": signature, "doc": op["doc"], "checks": checks, "names": ", ".join(name for name, _ in params), "id": op["id"], "frame": frame_values}


def js_integer_function(op, params, names):
    size = 5 + 9 * len(params)
    sets = "\n".join(
        "  _fv_%s.setBigInt64(%d, checkInt(%s), true);" % (op["name"], 6 + 9 * i, name) for i, (name, _) in enumerate(params)
    )
    tags = "\n".join("_fb_%s[%d] = 3;" % (op["name"], 5 + 9 * i) for i in range(len(params)))
    return (
        # The two prefixes differ, so no operation name can make one operation's declarations collide with another's.
        "const _fb_%(name)s = new Uint8Array(%(size)d);\n"
        "const _fv_%(name)s = new DataView(_fb_%(name)s.buffer);\n"
        "_fb_%(name)s[0] = 7;\n_fv_%(name)s.setUint32(1, %(count)d, true);\n%(tags)s\n\n"
        "/** %(doc)s */\nfunction %(name)s(%(names)s) {\n  arity(arguments.length, %(count)d, '%(name)s');\n%(sets)s\n"
        "  const _response = rawCall(%(id)d, _fb_%(name)s);\n"
        "  if (_response[0] === 0) return _response[1] === 3 && rawLength === 10 ? readInt64(_response, 2) : badResult();\n"
        "  return fail(_response.subarray(0, rawLength));\n}\n"
    ) % {"name": op["name"], "size": size, "count": len(params), "tags": tags, "doc": op["doc"], "names": names, "sets": sets, "id": op["id"]}


def generate(schema, out_dir, digest):
    """Writes the three facades. `digest` is the fingerprint of the schema file's bytes, from schema_digest, which each facade compares with the backend it loads."""
    # Normalised lexically so a path such as `missing/..` names the directory it means instead of failing on the component that was never created. On POSIX a `..` that follows a symbolic link names the parent of the link's target to the operating system and the directory holding the link lexically, so the two readings are compared and a path where they differ is refused. Windows evaluates `..` lexically before it looks anything up (so the readings agree there, junctions included, and the check never fires).
    out = Path(os.path.abspath(out_dir))
    if os.path.realpath(out_dir) != os.path.realpath(out):
        raise SystemExit("generate: the output path %s goes through '..' after a symbolic link, so it names a different directory to the operating system than to a lexical reading; name the directory without '..'" % out_dir)
    validate(schema)
    errors = schema["errors"]
    operations = schema["operations"]

    # Python
    classes = "\n".join(
        'class %s(OaError):\n    """%s"""\n' % (e["name"], e["doc"]) for e in errors
    )
    class_table = ", ".join("%d: %s" % (e["code"], e["name"]) for e in errors)
    functions = []
    exports = ["OaError"] + [e["name"] for e in errors] + [op["name"] for op in operations]
    for op in operations:
        params = [(p["name"], parse_type(p["type"])) for p in op["params"]]
        result = parse_type(op["result"])
        signature = ", ".join("%s: %s" % (name, py_annotation(t)) for name, t in params)
        types = ", ".join(py_type_literal(t) for _, t in params) + ("," if len(params) == 1 else "")
        args = ", ".join(name for name, _ in params) + ("," if len(params) == 1 else "")
        if is_integer_call(params, result):
            functions.append(python_integer_function(op, params, signature, result))
            continue
        functions.append(
            'def %s(%s) -> %s:\n    """%s"""\n    return cast(%s, _call(%d, (%s), (%s), %s))\n'
            % (op["name"], signature, py_annotation(result), op["doc"], py_annotation(result), op["id"], types, args, py_type_literal(result))
        )
    py = (HERE / "templates" / "python.py.tmpl").read_text(encoding="utf-8")
    py = py.replace("@@ERROR_CLASSES@@", classes).replace("@@CLASS_TABLE@@", class_table)
    py = py.replace("@@FUNCTIONS@@", "\n\n".join(functions)).replace("@@ALL@@", ", ".join(repr(n) for n in exports))
    py = py.replace("@@SCHEMA_DIGEST@@", str(digest))
    files = {}
    py_dir = out / "python" / "oa"
    files[py_dir / "__init__.py"] = py
    files[py_dir / "py.typed"] = ""
    # The native module is compiled, so the type checker learns its one function from a stub.
    files[py_dir / "_oa_native.pyi"] = "def call(op: int, payload: bytes) -> bytes: ...\n"

    # JavaScript: Node and the browser share one codec and differ only in the adapter around it.
    js_classes = "\n".join(
        "class %s extends OaError {}\n%s.prototype.name = %s;" % (e["name"], e["name"], json.dumps(e["name"])) for e in errors
    )
    js_table = ", ".join("%d: %s" % (e["code"], e["name"]) for e in errors)
    js_functions = []
    declarations = ["// Generated by gen/generate.py from the schema file. Do not edit.", "",
                    "export class OaError extends Error {", "  readonly code: number;", "  constructor(code: number, message: string);", "}",
                    "/** A wire value: what an `any` parameter accepts and an `any` result is. A plain object is not one; use a Map. */",
                    "export type Value = null | boolean | bigint | number | string | Uint8Array | Value[] | Map<string, Value>;"]
    for e in errors:
        declarations.append("export class %s extends OaError {}" % e["name"])
    for op in operations:
        params = [(p["name"], parse_type(p["type"])) for p in op["params"]]
        result = parse_type(op["result"])
        names = ", ".join(name for name, _ in params)
        types = ", ".join(js_type_literal(t) for _, t in params)
        if is_integer_call(params, result):
            js_functions.append(js_integer_function(op, params, names))
        else:
            js_functions.append(
                "/** %s */\nfunction %s(%s) {\n  arity(arguments.length, %d, '%s');\n  return call(%d, [%s], [%s], %s);\n}\n"
                % (op["doc"], op["name"], names, len(params), op["name"], op["id"], names, types, js_type_literal(result))
            )
        declarations.append("/** %s */" % op["doc"])
        declarations.append("export function %s(%s): %s;" % (op["name"], ", ".join("%s: %s" % (n, ts_annotation(t)) for n, t in params), ts_annotation(result)))
    codec = (HERE / "templates" / "js-codec.js.tmpl").read_text(encoding="utf-8")
    name_table = ", ".join("%d: %s" % (e["code"], json.dumps(e["name"])) for e in errors)
    codec = codec.replace("@@ERROR_CLASSES@@", js_classes).replace("@@CLASS_TABLE@@", js_table).replace("@@NAME_TABLE@@", name_table)
    codec = codec.replace("@@FUNCTIONS@@", "\n".join(js_functions))
    wasm_call = (HERE / "templates" / "wasm-call.js.tmpl").read_text(encoding="utf-8").replace("@@SCHEMA_DIGEST@@", str(digest))
    names = ["OaError"] + [e["name"] for e in errors] + [op["name"] for op in operations]

    node = (HERE / "templates" / "node.js.tmpl").read_text(encoding="utf-8")
    node = node.replace("@@WASM_CALL@@", wasm_call).replace("@@CODEC@@", codec)
    node = node.replace("@@EXPORTS@@", "\n".join("exports.%s = %s;" % (n, n) for n in names))
    node_declarations = declarations + [
        "export const backend: 'native' | 'wasm';",
        "/** The name of each error class by its code. */",
        "export const errorNames: { [code: number]: string };",
        "/** Sends one encoded request and returns the encoded response, for tests and tools that speak the wire format directly. */",
        "export function rawCall(op: number, request: Uint8Array): Uint8Array;",
        "/** Decodes the result carried by a successful response from rawCall. */",
        "export function decodeResponse(response: Uint8Array): unknown;",
    ]
    files.update(package_files(out / "node" / "oa", "index.js", node, node_declarations, "index.d.ts"))

    web = (HERE / "templates" / "web.mjs.tmpl").read_text(encoding="utf-8")
    web = web.replace("@@WASM_CALL@@", wasm_call).replace("@@CODEC@@", codec).replace("@@EXPORT_NAMES@@", ", ".join(names))
    web_declarations = declarations + [
        "export const backend: 'wasm';",
        "/** The name of each error class by its code. */",
        "export const errorNames: { [code: number]: string };",
        "/** Sends one encoded request and returns the encoded response, for tests and tools that speak the wire format directly. */",
        "export function rawCall(op: number, request: Uint8Array): Uint8Array;",
        "/** Decodes the result carried by a successful response from rawCall. */",
        "export function decodeResponse(response: Uint8Array): unknown;",
        "/** Fetches and instantiates the wasm module; resolves once the operations can be called. `source` defaults to oa.wasm beside the module. */",
        "export function load(source?: string | URL | Request | Response | ArrayBuffer | ArrayBufferView): Promise<void>;",
    ]
    files.update(package_files(out / "web" / "oa", "index.mjs", web, web_declarations, "index.d.mts", module_type=True))
    write_files(files, out)


# The reparse tag of a directory junction, `IO_REPARSE_TAG_MOUNT_POINT` in [MS-FSCC] "Reparse Tags" (https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-fscc/c8e77b37-3909-4fe6-a4ea-2b9d423b1ee4, snapshot http://web.archive.org/web/20261117231129/https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-fscc/c8e77b37-3909-4fe6-a4ea-2b9d423b1ee4); the `stat` module defines it on Windows only, and a Windows-only test checks this value against it.
IO_REPARSE_TAG_MOUNT_POINT = 0xA0000003


def is_junction(status):
    """Whether an `lstat` result describes a Windows directory junction, which `Path.is_symlink` does not report before Python 3.12. Only Windows results carry the attributes this reads, so every other result is not a junction."""
    return bool(getattr(status, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT) and getattr(status, "st_reparse_tag", 0) == IO_REPARSE_TAG_MOUNT_POINT


def is_link(path):
    """Whether `path` is a symbolic link or a directory junction (false for a path that does not exist)."""
    return path.is_symlink() or (os.path.lexists(path) and is_junction(os.lstat(path)))


# POSIX opens a pipe for reading only once a writer has opened it, unless the open is non-blocking; Windows has no such flag and no such pipes in the file system.
OPEN_FOR_READING = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)


def read_schema_file(path):
    """Returns at most `MAX_SCHEMA_BYTES + 1` bytes of the file. A pipe nobody writes to reads as empty, where a plain blocking open would wait for a writer forever."""
    descriptor = os.open(path, OPEN_FOR_READING)
    try:
        if hasattr(os, "O_NONBLOCK"):
            os.set_blocking(descriptor, True)
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            return handle.read(MAX_SCHEMA_BYTES + 1)
    finally:
        os.close(descriptor)


# The claim a run holds inside the output directory while it writes; the file is created exclusively, which is atomic on every platform, and removed when the run ends. A run killed before it could remove it leaves it behind, and the refusal names it.
LOCK_NAME = ".oa-generate.lock"


def write_files(files, root):
    """Writes every generated file, or none of them when a destination is unusable. `files` maps each path to its text, and `root` is the output directory, which may itself be a link. A path that cannot be written (an ancestor that is a file, a target that is a directory, a directory that is not writable) is refused before anything is written, and a write that still fails afterwards removes the files and directories this call created. A file that already existed is overwritten in place and not restored. Two runs into one output directory never overlap: each holds the file `LOCK_NAME` inside the directory while it writes, so every spelling of the directory (a link to it, a relative path) names the same claim, and a run that finds the claim held is refused without touching the directory."""
    for path in files:
        # A link is refused whatever it points at, at the file and at every directory beneath the output directory, so the generator never writes outside the directory it was given and never removes a link it did not create. A file with other hard links is refused for the same reason: writing it would change those too.
        for part in [path, *path.parents]:
            if part == root:
                break
            if is_link(part):
                raise OSError(errno.ELOOP, "a symbolic link or junction stands where a generated file or directory goes", str(part))
        if os.path.lexists(path) and not path.is_file():
            # A pipe would block the write forever and a socket or device is not ours to overwrite; a directory is named separately below.
            if not path.is_dir():
                raise OSError(errno.EINVAL, "something other than a regular file stands where a generated file goes", str(path))
        elif path.is_file() and path.stat().st_nlink > 1:
            raise OSError(errno.EMLINK, "the generated file has other hard links", str(path))
        if path.is_dir():
            raise IsADirectoryError(errno.EISDIR, "a directory stands where a generated file goes", str(path))
        if path.exists() and not os.access(path, os.W_OK):
            raise PermissionError(errno.EACCES, "the generated file is not writable", str(path))
        for ancestor in path.parents:
            if ancestor.exists():
                if not ancestor.is_dir():
                    raise NotADirectoryError(errno.ENOTDIR, "something that is not a directory stands where a generated directory goes", str(ancestor))
                if not os.access(ancestor, os.W_OK | os.X_OK):
                    raise PermissionError(errno.EACCES, "the directory is not writable", str(ancestor))
                break
    created = []
    held = False
    try:
        for parent in reversed(root.parents):
            if not parent.exists():
                parent.mkdir()
                created.append(parent)
        try:
            root.mkdir()
            created.append(root)
        except FileExistsError:
            pass
        claim = root / LOCK_NAME
        try:
            os.close(os.open(claim, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            raise OSError(errno.EBUSY, "another generator run holds this output directory; if none is running, remove the leftover file", str(claim)) from None
        held = True
        for path in files:
            for parent in reversed(path.parents):
                if not parent.exists():
                    parent.mkdir()
                    created.append(parent)
            if not os.path.lexists(path):
                created.append(path)
            path.write_text(files[path], encoding="utf-8")
        claim.unlink()
        held = False
    except OSError:
        # A failed removal must not replace the error that caused the rollback.
        with contextlib.suppress(OSError):
            if held:
                claim.unlink()
        for entry in reversed(created):
            with contextlib.suppress(OSError):
                if entry.is_dir():
                    entry.rmdir()
                else:
                    entry.unlink(missing_ok=True)
        raise


def package_files(directory, entry, source, declarations, declarations_name, module_type=False):
    files = {directory / entry: source, directory / declarations_name: "\n".join(declarations) + "\n"}
    manifest = {"name": "oa", "version": "0.0.0", "main": entry, "types": declarations_name, "private": True}
    if module_type:
        manifest["type"] = "module"
        manifest["exports"] = {".": {"types": "./" + declarations_name, "default": "./" + entry}}
    files[directory / "package.json"] = json.dumps(manifest, indent=2) + "\n"
    return files


def no_duplicate_keys(pairs):
    """A key given twice would let the last one win silently, so the schema file is refused instead."""
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise ValueError("the key %r appears twice in one object" % key)
        seen[key] = value
    return seen


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    for argument, meaning in zip(sys.argv[1:], ("schema file", "output directory")):
        if not argument:
            raise SystemExit("the path of the %s is empty" % meaning)
    try:
        text = read_schema_file(sys.argv[1])
    except OSError as error:
        # A read error carries the descriptor and not the path, so the path is added.
        raise SystemExit("cannot read the schema file %s: %s" % (sys.argv[1], error.strerror or error))
    if len(text) > MAX_SCHEMA_BYTES:
        raise SystemExit("schema rejected: the file is larger than %d bytes" % MAX_SCHEMA_BYTES)
    try:
        schema = json.loads(text.decode("utf-8-sig"), object_pairs_hook=no_duplicate_keys)
    except ValueError as error:
        raise SystemExit("schema rejected: the file is not valid JSON (%s)" % error)
    except RecursionError:
        raise SystemExit("schema rejected: the file nests JSON values too deeply to parse")
    try:
        generate(schema, sys.argv[2], schema_digest(text))
    except OSError as error:
        raise SystemExit("cannot write the generated packages: %s" % error)


if __name__ == "__main__":
    main()
