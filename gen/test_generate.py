#!/usr/bin/env python3
"""Tests for the facade generator: every valid schema shape yields code that parses in all three languages, and every name that would shadow something the facades rely on is rejected before anything is written.

Usage: test_generate.py
"""
import ast
import copy
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import generate  # noqa: E402

BASE = json.loads((HERE.parent / "schema" / "api.json").read_text(encoding="utf-8"))


def operation(name, params, result="i64", op_id=100, doc="Does a thing."):
    return {"id": op_id, "name": name, "doc": doc, "params": [{"name": p, "type": t} for p, t in params], "result": result}


def schema_with(*operations):
    schema = copy.deepcopy(BASE)
    schema["operations"] += list(operations)
    return schema



def generate_with_digest(schema, out_dir):
    """Generates with the fingerprint of the schema's own JSON text, as the command line does with the file's text."""
    generate.generate(schema, out_dir, generate.schema_digest(json.dumps(schema).encode("utf-8")))

class GeneratedCodeTypeChecks(unittest.TestCase):
    def test_a_schema_with_no_errors_yields_a_facade_that_passes_mypy_strict(self):
        schema = copy.deepcopy(BASE)
        schema["errors"] = []
        with tempfile.TemporaryDirectory() as work:
            generate_with_digest(schema, work)
            result = subprocess.run(
                [sys.executable, "-m", "mypy", "--strict", "--no-incremental", "--python-executable", sys.executable, str(Path(work) / "python" / "oa")],
                capture_output=True,
                text=True,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class GeneratedCodeParses(unittest.TestCase):
    def check(self, schema):
        with tempfile.TemporaryDirectory() as work:
            generate_with_digest(schema, work)
            ast.parse((Path(work) / "python" / "oa" / "__init__.py").read_text(encoding="utf-8"))
            if shutil.which("node") is None:
                raise AssertionError("node is required to syntax-check the JavaScript facades")
            subprocess.run(["node", "--check", str(Path(work) / "node" / "oa" / "index.js")], check=True)
            subprocess.run(["node", "--check", "--input-type=module"], input=(Path(work) / "web" / "oa" / "index.mjs").read_bytes(), check=True)

    def test_the_shipped_schema(self):
        self.check(copy.deepcopy(BASE))

    def test_an_integer_operation_with_no_parameters(self):
        self.check(schema_with(operation("zero", [])))

    def test_two_integer_operations_whose_names_extend_one_another(self):
        self.check(schema_with(operation("scale", [("a", "i64")], op_id=100), operation("scale_bytes", [("a", "i64")], op_id=101)))

    def test_parameters_named_like_a_generated_local(self):
        self.check(schema_with(operation("local", [("response", "i64"), ("frame", "i64")])))

    def test_every_generated_javascript_function_checks_its_argument_count(self):
        with tempfile.TemporaryDirectory() as work:
            generate_with_digest(copy.deepcopy(BASE), work)
            source = (Path(work) / "node" / "oa" / "index.js").read_text(encoding="utf-8")
        for op in BASE["operations"]:
            self.assertIn("arity(arguments.length, %d, '%s');" % (len(op["params"]), op["name"]), source)

    def test_every_result_and_parameter_type(self):
        types = ["i64", "f64", "string", "bytes", "any", "list<f64>", "list<list<string>>"]
        self.check(schema_with(*[operation("kind%d" % i, [("a", t)], result=t, op_id=100 + i) for i, t in enumerate(types)]))


class UnsafeSchemasAreRejected(unittest.TestCase):
    def rejected(self, schema):
        with tempfile.TemporaryDirectory() as work:
            with self.assertRaises(SystemExit):
                generate_with_digest(schema, work)
            self.assertEqual(list(Path(work).iterdir()), [], "nothing is written for a rejected schema")

    def test_an_operation_named_like_a_template_function(self):
        for name in ("call", "fail", "array", "struct", "rawCall", "load", "backend", "errorNames", "Writer", "readInt64", "then"):
            with self.subTest(name=name):
                self.rejected(schema_with(operation(name, [("a", "i64")])))

    def test_keywords_and_builtins(self):
        for name in ("class", "if", "import", "None", "int", "bytes", "list", "function", "new", "await"):
            with self.subTest(name=name):
                self.rejected(schema_with(operation(name, [("a", "i64")])))

    def test_a_parameter_that_would_shadow_a_helper(self):
        for name in ("call", "fail", "checkInt", "rawCall", "writeAny"):
            with self.subTest(name=name):
                self.rejected(schema_with(operation("ok", [(name, "i64")])))

    def test_malformed_names(self):
        for name in ("", "_private", "a-b", "1a", "a b", "a.b", "a\n", "probe\n"):
            with self.subTest(name=name):
                self.rejected(schema_with(operation(name or "empty", [(name, "i64")])))

    def test_documentation_that_would_close_a_comment_or_docstring(self):
        for doc in ("ends */ early", 'has """ in it', "back\\slash", "two\nlines"):
            with self.subTest(doc=doc):
                self.rejected(schema_with(operation("documented", [("a", "i64")], doc=doc)))

    def test_documentation_with_a_control_character_or_a_surrogate(self):
        for doc in ("has a nul \u0000 in it", "has a tab \t in it", "has a lone \ud800 surrogate", "has a lone \udc00 surrogate", 7, None):
            with self.subTest(doc=doc):
                self.rejected(schema_with(operation("documented", [("a", "i64")], doc=doc)))

    def test_documentation_that_would_break_a_template(self):
        for doc in ('ends with a quote"', 'says "ok"', "names a @@FUNCTIONS@@ placeholder"):
            with self.subTest(doc=doc):
                self.rejected(schema_with(operation("documented", [("a", "i64")], doc=doc)))

    def test_operation_identifiers_outside_the_range_every_adapter_reads(self):
        for op_id in (-1, 2**31 - 1, 2**31, 2**32, True, "3", 1.5):
            with self.subTest(op_id=op_id):
                self.rejected(schema_with(operation("outside", [("a", "i64")], op_id=op_id)))

    def test_duplicates(self):
        self.rejected(schema_with(operation("add", [("a", "i64")])))
        self.rejected(schema_with(operation("one", [("a", "i64")], op_id=7), operation("two", [("a", "i64")], op_id=7)))
        self.rejected(schema_with(operation("dup", [("a", "i64"), ("a", "i64")])))


class ErrorNamesThatBreakDeclarations(unittest.TestCase):
    def test_an_error_named_like_a_type_the_declarations_use_is_rejected(self):
        for name in ("number", "string", "any", "never", "ArrayBufferView", "Uint8Array", "Response"):
            with self.subTest(name=name):
                schema = copy.deepcopy(BASE)
                schema["errors"].append({"code": 9, "name": name, "doc": "Another."})
                with tempfile.TemporaryDirectory() as work:
                    with self.assertRaises(SystemExit):
                        generate_with_digest(schema, work)
                    self.assertEqual(list(Path(work).iterdir()), [], "nothing is written for a rejected schema")


    def test_every_type_the_declarations_define_is_refused_as_an_error_name(self):
        with tempfile.TemporaryDirectory() as work:
            generate_with_digest(copy.deepcopy(BASE), work)
            declared = set()
            for declarations in Path(work).rglob("*.d.*ts"):
                declared.update(re.findall(r"^export (?:type|interface|class) (\w+)", declarations.read_text(encoding="utf-8"), re.M))
        self.assertTrue(declared, "the declarations define types")
        for name in sorted(declared - {error["name"] for error in BASE["errors"]}):
            with self.subTest(name=name):
                schema = copy.deepcopy(BASE)
                schema["errors"].append({"code": 9, "name": name, "doc": "Another."})
                with tempfile.TemporaryDirectory() as work:
                    with self.assertRaises(SystemExit):
                        generate_with_digest(schema, work)


class ErrorCodesAreIntegers(unittest.TestCase):
    def test_a_code_that_is_not_an_integer_is_rejected(self):
        for code in (4.5, True, -1, 2**31, "6", None):
            with self.subTest(code=code):
                schema = copy.deepcopy(BASE)
                schema["errors"].append({"code": code, "name": "Other", "doc": "Another."})
                with tempfile.TemporaryDirectory() as work:
                    with self.assertRaises(SystemExit):
                        generate_with_digest(schema, work)
                    self.assertEqual(list(Path(work).iterdir()), [], "nothing is written for a rejected schema")


class FacadeNestingLimit(unittest.TestCase):
    """The facade refuses nesting at the depth the core does, counting the argument list as level 0, also for an `any` inside a typed list."""

    def test_an_item_of_a_list_of_any_is_one_level_deeper_than_an_argument(self):
        def nested(levels):
            value = []
            for _ in range(levels - 1):
                value = [value]
            return value

        with tempfile.TemporaryDirectory() as work:
            generate_with_digest(schema_with(operation("items", [("values", "list<any>")])), work)
            # The facade imports its native module and asks it for its schema fingerprint, but encoding needs nothing else, so a stand-in that answers that one question is enough.
            digest = generate.schema_digest(json.dumps(schema_with(operation("items", [("values", "list<any>")]))).encode("utf-8"))
            (Path(work) / "python" / "oa" / "_oa_native.py").write_text(
                "import struct\n\n\ndef call(op, payload, *rest):\n    return b'\\x00\\x03' + struct.pack('<q', %d)\n" % digest,
                encoding="utf-8",
            )
            sys.path.insert(0, str(Path(work) / "python"))
            try:
                import oa
                limit = oa._CLASSES[5]
                oa._enc(bytearray(), nested(64), ("any",))
                with self.assertRaises(limit):
                    oa._enc(bytearray(), nested(65), ("any",))
                oa._enc(bytearray(), [nested(63)], ("list", ("any",)))
                with self.assertRaises(limit):
                    oa._enc(bytearray(), [nested(64)], ("list", ("any",)))
            finally:
                sys.path.remove(str(Path(work) / "python"))
                for name in [name for name in sys.modules if name == "oa" or name.startswith("oa.")]:
                    del sys.modules[name]


class SchemaFingerprintCoversTheFileAsItIsOnDisk(unittest.TestCase):
    """The core hashes the schema file's bytes, so a checkout that translates line endings must not change what the generator bakes into the facades."""

    def test_the_fingerprint_follows_the_bytes_not_the_decoded_text(self):
        schema = json.dumps(schema_with(operation("items", [("values", "list<any>")])), indent=2)
        with tempfile.TemporaryDirectory() as work:
            for label, text in (("lf", schema), ("crlf", schema.replace("\n", "\r\n"))):
                source = Path(work) / (label + ".json")
                source.write_bytes(text.encode("utf-8"))
                subprocess.run([sys.executable, str(Path(generate.__file__)), str(source), str(Path(work) / label)], check=True)
                facade = (Path(work) / label / "python" / "oa" / "__init__.py").read_text(encoding="utf-8")
                self.assertIn("_SCHEMA_DIGEST = %d\n" % generate.schema_digest(text.encode("utf-8")), facade)


if __name__ == "__main__":
    unittest.main()
