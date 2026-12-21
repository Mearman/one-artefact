#!/usr/bin/env python3
"""Tests for the facade generator: every valid schema shape yields code that parses in all three languages, and every name that would shadow something the facades rely on is rejected before anything is written.

Usage: test_generate.py
"""
import ast
import copy
import errno
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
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


def assert_generated_packages_type_check(testcase, work):
    """The Python package passes mypy --strict and the declarations pass tsc --strict, the two checks the gate holds every generated facade to."""
    result = subprocess.run(
        [sys.executable, "-m", "mypy", "--strict", "--no-incremental", "--python-executable", sys.executable, str(Path(work) / "python" / "oa")],
        capture_output=True,
        text=True,
    )
    testcase.assertEqual(result.returncode, 0, result.stdout[-1500:] + result.stderr[-500:])
    tsc = shutil.which("tsc")
    testcase.assertIsNotNone(tsc, "tsc is required, as the gate requires it")
    declarations = subprocess.run([tsc, "--noEmit", "--strict", "--target", "es2020", "--lib", "es2020,dom", str(Path(work) / "node" / "oa" / "index.d.ts")], capture_output=True, text=True)
    testcase.assertEqual(declarations.returncode, 0, declarations.stdout[-1500:])
    browser = subprocess.run([tsc, "--noEmit", "--strict", "--target", "es2020", "--lib", "es2020,dom", str(Path(work) / "web" / "oa" / "index.d.mts")], capture_output=True, text=True)
    testcase.assertEqual(browser.returncode, 0, browser.stdout[-1500:])


class DeepestTypeTypeChecks(unittest.TestCase):
    def test_a_type_at_the_depth_limit_yields_packages_that_pass_the_type_checkers(self):
        depth = generate.MAX_TYPE_DEPTH
        schema = schema_with(operation("deep", [("a", "list<" * depth + "i64" + ">" * depth)], result="list<" * depth + "string" + ">" * depth))
        with tempfile.TemporaryDirectory() as work:
            generate_with_digest(schema, work)
            assert_generated_packages_type_check(self, work)


class MalformedSchemas(unittest.TestCase):
    """A schema of the wrong shape is rejected by name before anything is written, never with a traceback."""

    def rejected_with(self, schema, fragment):
        with tempfile.TemporaryDirectory() as work:
            with self.assertRaises(SystemExit) as caught:
                generate_with_digest(schema, work)
            self.assertIn(fragment, str(caught.exception))
            self.assertEqual(list(Path(work).iterdir()), [], "nothing is written for a rejected schema")

    def test_an_operation_with_more_parameters_than_the_limit_is_rejected_by_name(self):
        too_many = [("p%d" % number, "i64") for number in range(generate.MAX_PARAMETERS + 1)]
        self.rejected_with(schema_with(operation("many", too_many)), "has more than %d parameters" % generate.MAX_PARAMETERS)

    def test_every_field_of_the_wrong_json_type_or_missing_is_named(self):
        def without(path):
            schema = copy.deepcopy(BASE)
            target = schema
            for step in path[:-1]:
                target = target[step]
            del target[path[-1]]
            return schema

        def replaced(path, value):
            schema = copy.deepcopy(BASE)
            target = schema
            for step in path[:-1]:
                target = target[step]
            target[path[-1]] = value
            return schema

        cases = [
            ([], "not a JSON object"),
            ({}, "'errors'"),
            (replaced(["errors"], None), "'errors'"),
            (without(["operations"]), "'operations'"),
            (replaced(["operations"], {}), "'operations'"),
            (replaced(["errors", 0], 3), "errors[0] is not an object"),
            (without(["errors", 0, "name"]), "errors[0] has no string 'name'"),
            (without(["errors", 0, "doc"]), "errors[0] has no string 'doc'"),
            (without(["errors", 0, "code"]), "errors[0] has no integer 'code'"),
            (replaced(["errors", 0, "code"], [1]), "errors[0] has no integer 'code'"),
            (replaced(["errors", 0, "code"], {"a": 1}), "errors[0] has no integer 'code'"),
            (replaced(["errors", 0, "code"], "1"), "errors[0] has no integer 'code'"),
            (replaced(["operations", 0], "x"), "operations[0] is not an object"),
            (without(["operations", 0, "doc"]), "operations[0] has no string 'doc'"),
            (without(["operations", 0, "id"]), "operations[0] has no integer 'id'"),
            (replaced(["operations", 0, "id"], [0]), "operations[0] has no integer 'id'"),
            (replaced(["operations", 0, "id"], {"a": 1}), "operations[0] has no integer 'id'"),
            (replaced(["operations", 0, "id"], None), "operations[0] has no integer 'id'"),
            (without(["operations", 0, "params"]), "operations[0] has no list 'params'"),
            (replaced(["operations", 0, "params"], "ab"), "operations[0] has no list 'params'"),
            (replaced(["operations", 0, "params", 0], 5), "operations[0] params[0] is not an object"),
            (without(["operations", 0, "params", 0, "name"]), "params[0] has no string 'name'"),
            (without(["operations", 0, "params", 0, "type"]), "params[0] type is not a string"),
            (replaced(["operations", 0, "params", 0, "type"], 7), "params[0] type is not a string"),
            (replaced(["operations", 0, "params", 0, "type"], "list<>"), "is not a scalar type"),
            (replaced(["operations", 0, "result"], "float"), "result is not a scalar type"),
            (without(["operations", 0, "result"]), "result is not a string"),
        ]
        for schema, fragment in cases:
            with self.subTest(fragment=fragment):
                self.rejected_with(schema, fragment)

    def test_a_list_type_nested_deeper_than_the_limit_is_rejected_and_the_limit_itself_generates(self):
        def nested(depth):
            return "list<" * depth + "i64" + ">" * depth

        schema = copy.deepcopy(BASE)
        schema["operations"].append(operation("deep", [("a", nested(generate.MAX_TYPE_DEPTH))]))
        with tempfile.TemporaryDirectory() as work:
            generate_with_digest(schema, work)
            ast.parse((Path(work) / "python" / "oa" / "__init__.py").read_text(encoding="utf-8"))
        for depth in (generate.MAX_TYPE_DEPTH + 1, 199, 400, 5000):
            with self.subTest(depth=depth):
                self.rejected_with(schema_with(operation("deep", [("a", nested(depth))])), "nests lists more than")

    def test_the_type_depth_limit_leaves_room_inside_the_wire_formats_own_limit(self):
        source = (HERE.parent / "crates" / "core" / "src" / "wire.rs").read_text(encoding="utf-8")
        wire_depth = int(re.search(r"pub const MAX_DEPTH: usize = (\d+);", source).group(1))
        self.assertLessEqual(generate.MAX_TYPE_DEPTH + 2, wire_depth)

    def test_a_file_that_is_not_json_is_rejected_by_the_command_line(self):
        with tempfile.TemporaryDirectory() as work:
            broken = Path(work) / "broken.json"
            broken.write_text("{not json", encoding="utf-8")
            result = subprocess.run([sys.executable, str(HERE / "generate.py"), str(broken), str(Path(work) / "out")], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("schema rejected: the file is not valid JSON", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


class UnusableSchemaFiles(unittest.TestCase):
    """Whatever is wrong with the schema file, the command line says so in one line, writes nothing and prints no traceback."""

    def run_generator(self, schema_path, out_path):
        return subprocess.run([sys.executable, str(HERE / "generate.py"), str(schema_path), str(out_path)], capture_output=True, text=True)

    def test_each_unusable_file_is_refused_by_name(self):
        cases = {
            "nests deeper than the JSON parser can follow": (b"[" * 200000 + b"]" * 200000, "nests JSON values too deeply"),
            "is not UTF-8": (b"\xff\xfe{}", "not valid JSON"),
            "is empty": (b"", "not valid JSON"),
        }
        for label, (content, fragment) in cases.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as work:
                source = Path(work) / "schema.json"
                source.write_bytes(content)
                result = self.run_generator(source, Path(work) / "out")
                self.assertEqual(result.returncode, 1, result.stderr[-300:])
                self.assertIn(fragment, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertFalse((Path(work) / "out").exists(), "nothing is written")

    def test_empty_paths_and_oversized_files_are_refused_by_name(self):
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "schema.json"
            source.write_text(json.dumps(BASE), encoding="utf-8")
            huge = Path(work) / "huge.json"
            huge.write_bytes(b" " * (generate.MAX_SCHEMA_BYTES + 1))
            cases = (
                ("an empty schema path", ["", str(Path(work) / "out")], "path of the schema file is empty"),
                ("an empty output path", [str(source), ""], "path of the output directory is empty"),
                ("a file over the size limit", [str(huge), str(Path(work) / "out")], "larger than"),
            )
            for label, arguments, fragment in cases:
                with self.subTest(label):
                    result = subprocess.run([sys.executable, str(HERE / "generate.py"), *arguments], capture_output=True, text=True, cwd=work)
                    self.assertEqual(result.returncode, 1, result.stderr[-300:])
                    self.assertIn(fragment, result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(sorted(path.name for path in Path(work).iterdir()), ["huge.json", "schema.json"], "nothing is written")

    def test_a_symbolic_link_where_a_generated_file_goes_is_refused_and_kept(self):
        for label, target in (("a broken link", "nowhere"), ("a link to another file", "elsewhere.txt")):
            with self.subTest(label), tempfile.TemporaryDirectory() as work:
                out = Path(work) / "out"
                (out / "web" / "oa").mkdir(parents=True)
                (Path(work) / "elsewhere.txt").write_text("keep", encoding="utf-8")
                link = out / "web" / "oa" / "index.mjs"
                os.symlink(str(Path(work) / target), str(link))
                source = Path(work) / "schema.json"
                source.write_text(json.dumps(BASE), encoding="utf-8")
                result = self.run_generator(source, out)
                self.assertEqual(result.returncode, 1, result.stderr[-300:])
                self.assertIn("cannot write the generated packages", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertTrue(link.is_symlink(), "the link is still there")
                self.assertEqual((Path(work) / "elsewhere.txt").read_text(encoding="utf-8"), "keep")
                self.assertEqual(sorted(path.relative_to(out).as_posix() for path in out.rglob("*")), ["web", "web/oa", "web/oa/index.mjs"], "nothing else is written")

    def test_a_link_at_a_directory_or_a_hard_link_at_a_file_is_refused_and_nothing_outside_is_written(self):
        def link_directory(out, work):
            (Path(work) / "elsewhere").mkdir()
            os.symlink(str(Path(work) / "elsewhere"), str(out / "python"))
            return Path(work) / "elsewhere"

        def hard_link_file(out, work):
            (out / "node" / "oa").mkdir(parents=True)
            (Path(work) / "shared.js").write_text("shared", encoding="utf-8")
            os.link(str(Path(work) / "shared.js"), str(out / "node" / "oa" / "index.js"))
            return Path(work)

        for label, prepare in (("a linked directory", link_directory), ("a hard-linked file", hard_link_file)):
            with self.subTest(label), tempfile.TemporaryDirectory() as work:
                out = Path(work) / "out"
                out.mkdir()
                watched = prepare(out, work)
                source = Path(work) / "schema.json"
                source.write_text(json.dumps(BASE), encoding="utf-8")
                outside_before = sorted(path.name for path in watched.iterdir())
                result = self.run_generator(source, out)
                self.assertEqual(result.returncode, 1, result.stderr[-300:])
                self.assertIn("cannot write the generated packages", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(sorted(path.name for path in watched.iterdir()), outside_before, "nothing is written outside the output directory")
                if label == "a hard-linked file":
                    self.assertEqual((Path(work) / "shared.js").read_text(encoding="utf-8"), "shared")

    @unittest.skipUnless(os.name == "posix", "pipes as files are a POSIX matter")
    def test_a_pipe_as_the_schema_file_never_hangs_and_still_reads_from_a_writer(self):
        import threading

        with tempfile.TemporaryDirectory() as work:
            pipe = Path(work) / "schema.pipe"
            os.mkfifo(str(pipe))
            out = Path(work) / "out"
            # No process has the pipe open for writing: it reads as empty and the schema is refused, where a blocking open waits for a writer forever.
            result = subprocess.run([sys.executable, str(HERE / "generate.py"), str(pipe), str(out)], capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 1, result.stderr[-300:])
            self.assertIn("not valid JSON", result.stderr)
            self.assertFalse(out.exists())

            # A writer that supplies the schema (what process substitution does) is still read.
            def write():
                with open(str(pipe), "w", encoding="utf-8") as handle:
                    handle.write(json.dumps(BASE))

            writer = threading.Thread(target=write)
            writer.start()
            try:
                result = subprocess.run([sys.executable, str(HERE / "generate.py"), str(pipe), str(out)], capture_output=True, text=True, timeout=60)
            finally:
                writer.join(timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr[-300:])
            self.assertTrue((out / "python" / "oa" / "__init__.py").is_file())

    def test_a_windows_directory_junction_is_recognised_as_a_link(self):
        import types

        junction = types.SimpleNamespace(st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_DIRECTORY, st_reparse_tag=generate.IO_REPARSE_TAG_MOUNT_POINT)
        other_reparse_point = types.SimpleNamespace(st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT, st_reparse_tag=0x9000001A)
        plain_directory = types.SimpleNamespace(st_file_attributes=stat.FILE_ATTRIBUTE_DIRECTORY, st_reparse_tag=0)
        if os.name == "nt":
            self.assertEqual(generate.IO_REPARSE_TAG_MOUNT_POINT, stat.IO_REPARSE_TAG_MOUNT_POINT)
        self.assertTrue(generate.is_junction(junction))
        self.assertFalse(generate.is_junction(other_reparse_point))
        self.assertFalse(generate.is_junction(plain_directory))
        self.assertFalse(generate.is_junction(os.lstat(HERE)), "a POSIX result has no Windows attributes")

    def test_a_path_through_a_missing_directory_and_back_out_names_the_directory_it_means(self):
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "schema.json"
            source.write_text(json.dumps(BASE), encoding="utf-8")
            result = subprocess.run([sys.executable, str(HERE / "generate.py"), str(source), "missing/.."], capture_output=True, text=True, timeout=60, cwd=work)
            self.assertEqual(result.returncode, 0, result.stderr[-300:])
            self.assertTrue((Path(work) / "python" / "oa" / "__init__.py").is_file())
            self.assertFalse((Path(work) / "missing").exists())

    # Windows removes a segment and the one before it from the path before any file system lookup, so the lexical and the operating-system readings agree there and there is nothing to refuse (https://learn.microsoft.com/en-us/dotnet/standard/io/file-path-formats, section "Evaluate relative components", snapshot http://web.archive.org/web/20261106102928/https://learn.microsoft.com/en-us/dotnet/standard/io/file-path-formats).
    @unittest.skipUnless(os.name == "posix", "Windows evaluates '..' lexically before it looks anything up")
    def test_a_parent_step_after_a_symbolic_link_is_refused_instead_of_naming_another_directory(self):
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "schema.json"
            source.write_text(json.dumps(BASE), encoding="utf-8")
            inner = Path(work) / "target" / "inner"
            inner.mkdir(parents=True)
            here = Path(work) / "here"
            here.mkdir()
            try:
                (here / "lnk").symlink_to(inner, target_is_directory=True)
            except OSError:
                self.skipTest("symbolic links are not available here")
            result = subprocess.run([sys.executable, str(HERE / "generate.py"), str(source), "lnk/.."], capture_output=True, text=True, timeout=60, cwd=here)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("after a symbolic link", result.stderr)
            self.assertEqual(sorted(entry.name for entry in here.iterdir()), ["lnk"], "nothing is written where the lexical reading points")
            self.assertEqual([entry.name for entry in (Path(work) / "target").iterdir()], ["inner"], "nothing is written where the operating system points")

    @unittest.skipUnless(os.name == "posix", "pipes and sockets as files are a POSIX matter")
    def test_a_pipe_or_a_socket_where_a_generated_file_goes_is_refused_without_writing_or_hanging(self):
        import socket

        def make_pipe(path):
            os.mkfifo(str(path))

        def make_socket(path):
            # A socket path is limited to about a hundred bytes, so it is bound relative to its directory.
            here = os.getcwd()
            os.chdir(str(path.parent))
            try:
                listener = socket.socket(socket.AF_UNIX)
                listener.bind(path.name)
                return listener
            finally:
                os.chdir(here)

        for label, make in (("a pipe", make_pipe), ("a socket", make_socket)):
            with self.subTest(label), tempfile.TemporaryDirectory() as work:
                out = Path(work) / "out"
                (out / "node" / "oa").mkdir(parents=True)
                kept = make(out / "node" / "oa" / "index.js")
                source = Path(work) / "schema.json"
                source.write_text(json.dumps(BASE), encoding="utf-8")
                try:
                    result = subprocess.run([sys.executable, str(HERE / "generate.py"), str(source), str(out)], capture_output=True, text=True, timeout=60)
                finally:
                    if kept is not None:
                        kept.close()
                self.assertEqual(result.returncode, 1, result.stderr[-300:])
                self.assertIn("cannot write the generated packages", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(sorted(path.relative_to(out).as_posix() for path in out.rglob("*")), ["node", "node/oa", "node/oa/index.js"], "nothing else is written")

    @unittest.skipUnless(os.name == "posix" and hasattr(os, "geteuid") and os.geteuid() != 0, "directory permissions are enforced only for an ordinary POSIX user")
    def test_a_read_only_directory_from_an_earlier_run_is_refused_before_anything_is_written(self):
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out"
            generate_with_digest(copy.deepcopy(BASE), out)
            before = {path: path.read_bytes() for path in out.rglob("*") if path.is_file()}
            (out / "web" / "oa").chmod(0o555)
            try:
                source = Path(work) / "schema.json"
                changed = copy.deepcopy(BASE)
                changed["operations"][0]["doc"] = "Changed so that a rewrite would be visible."
                source.write_text(json.dumps(changed), encoding="utf-8")
                result = self.run_generator(source, out)
            finally:
                (out / "web" / "oa").chmod(0o755)
            self.assertEqual(result.returncode, 1, result.stderr[-300:])
            self.assertIn("cannot write the generated packages", result.stderr)
            self.assertEqual({path: path.read_bytes() for path in out.rglob("*") if path.is_file()}, before, "no file is rewritten")

    def test_duplicate_keys_are_refused_and_a_byte_order_mark_is_accepted(self):
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "schema.json"
            text = json.dumps(BASE)
            source.write_text(text.replace('"operations"', '"operations": [], "operations"', 1), encoding="utf-8")
            result = self.run_generator(source, Path(work) / "out")
            self.assertEqual(result.returncode, 1, result.stderr[-300:])
            self.assertIn("appears twice", result.stderr)
            self.assertFalse((Path(work) / "out").exists())
            source.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
            result = self.run_generator(source, Path(work) / "out")
            self.assertEqual(result.returncode, 0, result.stderr[-300:])

    def test_a_missing_schema_file_is_refused_by_name(self):
        with tempfile.TemporaryDirectory() as work:
            result = self.run_generator(Path(work) / "absent.json", Path(work) / "out")
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot read the schema file", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_a_directory_given_as_the_schema_file_is_refused_by_its_path(self):
        with tempfile.TemporaryDirectory() as work:
            result = self.run_generator(Path(work), Path(work) / "out")
        self.assertEqual(result.returncode, 1)
        self.assertIn(str(work), result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_an_output_path_that_cannot_be_created_is_refused_by_name(self):
        with tempfile.TemporaryDirectory() as work:
            blocker = Path(work) / "blocker"
            blocker.write_text("a file where a directory is needed", encoding="utf-8")
            source = Path(work) / "schema.json"
            source.write_text(json.dumps(BASE), encoding="utf-8")
            result = self.run_generator(source, blocker / "out")
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot write the generated packages", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_an_unusable_output_path_leaves_nothing_behind(self):
        """Whichever package the blocked path belongs to, no other package is written and nothing the run created remains."""
        blockers = {
            "a file where python/oa goes": lambda out: (out / "python").mkdir() or (out / "python" / "oa").write_text("x", encoding="utf-8"),
            "a file where node/oa goes": lambda out: (out / "node").mkdir() or (out / "node" / "oa").write_text("x", encoding="utf-8"),
            "a directory where web/oa/index.mjs goes": lambda out: (out / "web" / "oa" / "index.mjs").mkdir(parents=True),
        }
        for label, block in blockers.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as work:
                out = Path(work) / "out"
                out.mkdir()
                block(out)
                before = sorted(str(path.relative_to(out)) for path in out.rglob("*"))
                source = Path(work) / "schema.json"
                source.write_text(json.dumps(BASE), encoding="utf-8")
                result = self.run_generator(source, out)
                self.assertEqual(result.returncode, 1, result.stderr[-300:])
                self.assertIn("cannot write the generated packages", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(sorted(str(path.relative_to(out)) for path in out.rglob("*")), before, "nothing is written")

    def test_a_write_that_fails_after_the_checks_removes_what_the_run_created(self):
        with tempfile.TemporaryDirectory() as work:
            first = Path(work) / "new" / "a.txt"
            second = Path(work) / "new" / "b" / "c.txt"
            real = Path.write_text

            def failing(path, *args, **kwargs):
                if path == second:
                    raise OSError(errno.ENOSPC, "no space left", str(path))
                return real(path, *args, **kwargs)

            Path.write_text = failing
            try:
                with self.assertRaises(OSError):
                    generate.write_files({first: "a", second: "c"}, Path(work))
            finally:
                Path.write_text = real
            self.assertEqual(list(Path(work).iterdir()), [], "the directories and files the run created are gone")

    def test_a_second_run_into_a_directory_in_use_is_refused_without_touching_it(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work) / "out"
            target = root / "a.txt"
            root.mkdir()
            (root / generate.LOCK_NAME).write_text("", encoding="utf-8")
            with self.assertRaises(OSError) as raised:
                generate.write_files({target: "second"}, root)
            self.assertEqual(raised.exception.errno, errno.EBUSY)
            self.assertEqual([entry.name for entry in root.iterdir()], [generate.LOCK_NAME], "the refused run wrote and removed nothing")
            (root / generate.LOCK_NAME).unlink()
            generate.write_files({target: "after"}, root)
            self.assertEqual(target.read_text(encoding="utf-8"), "after")
            self.assertEqual([entry.name for entry in root.iterdir()], ["a.txt"], "the claim is released when a run ends")

    def test_a_link_to_a_directory_in_use_names_the_same_claim(self):
        with tempfile.TemporaryDirectory() as work:
            real = Path(work) / "real"
            real.mkdir()
            (real / generate.LOCK_NAME).write_text("", encoding="utf-8")
            alias = Path(work) / "alias"
            try:
                alias.symlink_to(real, target_is_directory=True)
            except OSError:
                self.skipTest("symbolic links are not available here")
            with self.assertRaises(OSError) as raised:
                generate.write_files({alias / "a.txt": "x"}, alias)
            self.assertEqual(raised.exception.errno, errno.EBUSY)

    def test_a_type_nested_past_the_limit_is_refused_at_the_limit_without_peeling_every_level(self):
        # The text inside is not a scalar, so only a check that stops at the limit reports the depth: peeling all the levels first would copy the rest of the text at each one.
        text = "list<" * (generate.MAX_TYPE_DEPTH + 340) + "bogus" + ">" * (generate.MAX_TYPE_DEPTH + 340)
        self.assertIn("nests lists more than", generate.type_problem(text))

    def test_a_failed_removal_during_the_rollback_does_not_hide_the_original_error(self):
        with tempfile.TemporaryDirectory() as work:
            first = Path(work) / "new" / "a.txt"
            second = Path(work) / "new" / "b.txt"
            real_write = Path.write_text
            real_unlink = Path.unlink

            def failing_write(path, *args, **kwargs):
                if path == second:
                    raise OSError(errno.ENOSPC, "no space left", str(path))
                return real_write(path, *args, **kwargs)

            def failing_unlink(path, *args, **kwargs):
                raise OSError(errno.EBUSY, "in use", str(path))

            Path.write_text, Path.unlink = failing_write, failing_unlink
            try:
                with self.assertRaises(OSError) as raised:
                    generate.write_files({first: "a", second: "b"}, Path(work))
            finally:
                Path.write_text, Path.unlink = real_write, real_unlink
            self.assertEqual(raised.exception.errno, errno.ENOSPC)


class GeneratedCodeTypeChecks(unittest.TestCase):
    def test_a_schema_with_no_errors_yields_a_facade_that_passes_mypy_strict(self):
        schema = copy.deepcopy(BASE)
        schema["errors"] = []
        with tempfile.TemporaryDirectory() as work:
            generate_with_digest(schema, work)
            assert_generated_packages_type_check(self, work)


class GeneratedCodeParses(unittest.TestCase):
    """Every schema checked here yields output that parses, passes node --check and type-checks."""

    def check(self, schema):
        with tempfile.TemporaryDirectory() as work:
            generate_with_digest(schema, work)
            assert_generated_packages_type_check(self, work)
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
        self.check(schema_with(operation("local", [("response", "i64"), ("frame", "i64"), ("value", "i64")])))

    def test_an_operation_with_the_most_parameters_allowed(self):
        names = [("p%d" % number, "i64" if number % 2 else "string") for number in range(generate.MAX_PARAMETERS)]
        self.check(schema_with(operation("many", names)))
        self.check(schema_with(operation("many_ints", [(name, "i64") for name, _ in names])))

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
        for name in ("call", "fail", "array", "struct", "rawCall", "load", "backend", "errorNames", "Writer", "readInt64", "then", "rawLength", "exactCall"):
            with self.subTest(name=name):
                self.rejected(schema_with(operation(name, [("a", "i64")])))

    def test_the_verdict_does_not_depend_on_the_interpreter(self):
        """A builtin of a newer Python is refused on an older one, so the same schema gets the same verdict wherever the generator runs."""
        for name in ("aiter", "anext", "EncodingWarning", "ExceptionGroup", "BaseExceptionGroup", "PythonFinalizationError", "WindowsError", "copyright", "exit"):
            with self.subTest(name=name):
                self.rejected(schema_with(operation(name, [("a", "i64")])))

    def test_every_builtin_the_generated_python_uses_is_reserved(self):
        import builtins

        with tempfile.TemporaryDirectory() as work:
            generate_with_digest(copy.deepcopy(BASE), work)
            tree = ast.parse((Path(work) / "python" / "oa" / "__init__.py").read_text(encoding="utf-8"))
        used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)} & set(dir(builtins))
        self.assertLessEqual(used, generate.reserved_names(), "a builtin the generated code uses is not reserved")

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
        for doc in ("has a nul \u0000 in it", "has a tab \t in it", "has a unit separator \u001f in it", "has a lone \ud800 surrogate", "has a lone \udc00 surrogate", 7, None):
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

    def test_two_errors_with_one_code_are_rejected(self):
        schema = copy.deepcopy(BASE)
        schema["errors"].append({"name": "Twin", "code": schema["errors"][0]["code"], "doc": "Shares a code."})
        self.rejected(schema)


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


class BuildAcceptsOnlyTheCheckedBinaryen(unittest.TestCase):
    """The lowering was checked against one Binaryen release; another can emit an encoding the oldest supported engine refuses while still validating, so the build refuses it before lowering anything."""

    def load_build(self):
        specification = importlib.util.spec_from_file_location("oa_build", HERE.parent / "scripts" / "build.py")
        module = importlib.util.module_from_spec(specification)
        specification.loader.exec_module(module)
        return module

    def lower_with_reported(self, reported):
        build = self.load_build()
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            return subprocess.CompletedProcess(command, 0, stdout=reported, stderr="")

        # The patches name the standard modules the build module shares with this process, so each is undone when the block ends.
        with mock.patch.object(build.shutil, "which", lambda name: "wasm-opt"), mock.patch.object(build.subprocess, "run", fake_run), mock.patch.object(build, "run", lambda *command: calls.append(command)):
            build.lower_wasm("in.wasm", "out.wasm")
        return calls

    def test_another_release_is_refused_before_anything_is_lowered(self):
        build = self.load_build()
        other = str(int(build.BINARYEN_VERSION) + 2)
        with self.assertRaises(SystemExit) as raised:
            self.lower_with_reported("wasm-opt version %s (version_%s)\n" % (other, other))
        self.assertIn("Binaryen %s only" % build.BINARYEN_VERSION, str(raised.exception))

    def test_the_checked_release_is_lowered_with(self):
        build = self.load_build()
        calls = self.lower_with_reported("wasm-opt version %s (version_%s)\n" % (build.BINARYEN_VERSION, build.BINARYEN_VERSION))
        self.assertTrue(any("--mvp-features" in command for command in calls))


if __name__ == "__main__":
    unittest.main()
