#!/usr/bin/env python3
"""Failure injection for requirement R9: the native file in the wrong host, and an unusable native file.

Usage: host_mismatch.py <dist directory>
Checks, and exits 1 on the first that fails:
1. The file imported as the other host's module: a Python process calls the file's Node entry point, where no Node-API function exists. It must return NULL without crashing.
2. A native file that is not a loadable library (a stand-in for a file built for another platform): the Node facade must fall back to the wasm module and still answer, and a caller who requires the native backend must get an error.
"""
import ctypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def skip(what):
    """Skips a check that the Node in use cannot run, only where OA_ALLOW_SKIPS=1 says so (the version matrix); anywhere else a skipped check fails the run, so a passing gate means every check ran."""
    if os.environ.get("OA_ALLOW_SKIPS") != "1":
        raise SystemExit("host_mismatch: cannot run %s on this Node; use a newer Node, or set OA_ALLOW_SKIPS=1 to skip it where another job runs it" % what)
    print("host_mismatch: skipped " + what)


def wrong_host(dist):
    suffix = ".pyd" if sys.platform == "win32" else ".abi3.so"
    library = ctypes.CDLL(str(Path(dist) / "python" / "oa" / ("_oa_native" + suffix)))
    entry = library.napi_register_module_v1
    entry.restype = ctypes.c_void_p
    entry.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    result = entry(None, None)
    assert result is None, "the Node entry point returned a module in a host with no Node-API"
    print("host_mismatch: the Node entry point refuses a host with no Node-API, without crashing")


def unusable_native_file(dist):
    with tempfile.TemporaryDirectory() as work:
        package = Path(work) / "oa"
        shutil.copytree(Path(dist) / "node" / "oa", package)
        (package / "_oa_native.node").write_bytes(b"this is not a shared library")
        probe = "const oa = require(process.argv[1]); if (oa.backend !== 'wasm' || oa.add(2n, 3n) !== 5n) throw new Error('no fallback');"
        subprocess.run(["node", "-e", probe, str(package)], check=True)
        forced = subprocess.run(
            ["node", "-e", "require(process.argv[1])", str(package)],
            env={**os.environ, "OA_BACKEND": "native"},
            capture_output=True,
        )
        assert forced.returncode != 0, "OA_BACKEND=native accepted an unusable native file"
        # A native file that loads but registers no call function is as unusable as one that does not load.
        registers_nothing = "require.extensions['.node'] = (module) => { module.exports = {}; };"
        subprocess.run(["node", "-e", registers_nothing + probe, str(package)], check=True)
        forced = subprocess.run(["node", "-e", registers_nothing + "require(process.argv[1])", str(package)], env={**os.environ, "OA_BACKEND": "native"}, capture_output=True)
        assert forced.returncode != 0, "OA_BACKEND=native accepted a native file that registers no call function"
    print("host_mismatch: an unusable native file falls back to wasm, and is an error when native is required")


def raw_call_arguments(dist):
    """The raw call refuses anything but a Uint8Array and an identifier in range on both Node backends, so the byte-parity corpus that goes through it sees the same inputs on each."""
    probe = (
        "const oa = require(process.argv[1]);"
        # An object that only inherits from Uint8Array, and a proxy of a real one, pass an instanceof check but are not typed arrays, so native code must not read their bytes as if they were.
        "const fake = Object.create(Uint8Array.prototype); const proxied = new Proxy(new Uint8Array(5), {});"
        "for (const bad of ['abc', [7, 0, 0, 0, 0], new Float64Array(1), fake, proxied]) {"
        "  let refused = false; try { oa.rawCall(4, bad); } catch (e) { refused = e instanceof TypeError; }"
        "  if (!refused) throw new Error('rawCall accepted ' + Object.prototype.toString.call(bad));"
        "}"
        # A subclass that overrides `length`, a value from another realm and a proxy: the raw call, the response decoder and the typed functions must read what the engine holds, on both backends.
        "const vm = require('vm');"
        "class Short extends Uint8Array { get length() { return 2; } }"
        "class Long extends Uint8Array { get length() { return 99; } }"
        "let reads = 0; class Moving extends Uint8Array { get length() { return reads++ % 2 ? 1 : 40; } }"
        "const frame = [7, 0, 0, 0, 0];"
        "const same = (a, b) => Buffer.compare(Buffer.from(a), Buffer.from(b)) === 0;"
        "const expected = oa.rawCall(4, new Uint8Array(frame));"
        # A raw result is a copy: the next call reuses the buffer the backend wrote into, and a result kept across it must not change.
        "const kept = oa.rawCall(4, new Uint8Array([7, 1, 0, 0, 0, 5, 3, 0, 0, 0, 97, 98, 99]));"
        "const keptCopy = Array.from(kept);"
        "oa.rawCall(4, new Uint8Array([7, 1, 0, 0, 0, 5, 3, 0, 0, 0, 120, 121, 122]));"
        "if (!same(kept, keptCopy)) throw new Error('a raw call result changed after a later call');"
        "for (const C of [Short, Long, Moving]) {"
        "  const got = oa.rawCall(4, new C(frame));"
        "  if (!same(got, expected)) throw new Error('rawCall read a subclass length for ' + C.name);"
        "}"
        "if (!same(oa.rawCall(4, vm.runInNewContext('new Uint8Array([7, 0, 0, 0, 0])')), expected)) throw new Error('rawCall refused or misread a Uint8Array from another realm');"
        "const response = new Uint8Array([0, 0, 0]);"
        "for (const C of [Short, Long]) {"
        "  let refused = false; try { oa.decodeResponse(new C(response)); } catch (e) { refused = true; }"
        "  if (!refused) throw new Error('decodeResponse read a subclass length for ' + C.name);"
        "}"
        # The exported decoder refuses what the core's decoder refuses: an error status, a repeated map key and invalid UTF-8.
        "const refuses = (bytes, what) => { let r = false; try { oa.decodeResponse(new Uint8Array(bytes)); } catch (e) { r = true; } if (!r) throw new Error('decodeResponse accepted ' + what); };"
        "refuses([1, 7, 2, 0, 0, 0, 3, 3, 0, 0, 0, 0, 0, 0, 0, 5, 1, 0, 0, 0, 97], 'a complete error response');"
        "refuses([1, 7, 2, 0, 0, 0, 3, 0, 0, 0, 0, 0, 0, 0, 0], 'a truncated error response');"
        "refuses([0, 8, 2, 0, 0, 0, 1, 0, 0, 0, 97, 3, 1, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 97, 3, 2, 0, 0, 0, 0, 0, 0, 0], 'a repeated map key');"
        "refuses([0, 5, 1, 0, 0, 0, 128], 'invalid UTF-8 in a string');"
        "refuses([0, 8, 1, 0, 0, 0, 1, 0, 0, 0, 128, 3, 0, 0, 0, 0, 0, 0, 0, 0], 'invalid UTF-8 in a map key');"
        # A subclass whose constructor takes other arguments: a copy built through the subclass (as `subarray` does) holds other bytes, which the typed byte functions must not send.
        "class Packet extends Uint8Array { constructor(...args) { super(args.length === 0 ? [1, 2, 3, 4] : 4); } }"
        "const fromPacket = oa.echo(new Packet());"
        "if (!same(fromPacket, [1, 2, 3, 4])) throw new Error('echo sent other bytes for a Uint8Array subclass with its own constructor: ' + Array.from(fromPacket));"
        "class Narrow extends Uint8Array { get byteLength() { return 4; } }"
        "if (oa.decodeResponse(new Narrow([0, 5, 3, 0, 0, 0, 97, 98, 99])) !== 'abc') throw new Error('decodeResponse read a subclass byteLength');"
        "const foreign = vm.runInNewContext('new Map([[\\'a\\', 1n]])');"
        "const echoed = oa.echo(foreign);"
        "if (!(echoed instanceof Map) || echoed.get('a') !== 1n) throw new Error('echo refused or misread a Map from another realm');"
        # A view whose buffer was detached fails the same way on both backends, and the raw call answers for the bytes it was given.
        "if (typeof structuredClone === 'function') {"
        "  const detached = new Uint8Array(frame); structuredClone(detached.buffer, { transfer: [detached.buffer] });"
        "  let threw = false; try { oa.rawCall(4, detached); } catch (e) { threw = e instanceof TypeError; }"
        "  if (!threw) throw new Error('rawCall did not throw a TypeError for a detached view');"
        "} else if (process.env.OA_ALLOW_SKIPS === '1') { console.log('host_mismatch: skipped the detached view check on a Node without structuredClone'); } else { throw new Error('the detached view check needs structuredClone; set OA_ALLOW_SKIPS=1 to skip it on an old Node'); }"
        "for (const bad of [2 ** 31, 2 ** 32, -1, 1.5, NaN, Infinity]) { let ranged = false; try { oa.rawCall(bad, new Uint8Array([7, 0, 0, 0, 0])); } catch (e) { ranged = e instanceof RangeError; } if (!ranged) throw new Error('rawCall accepted the identifier ' + bad); }"
        "if (oa.rawCall(0x7fffffff, new Uint8Array([7, 0, 0, 0, 0])).length === 0) throw new Error('rawCall refused the largest identifier');"
        # A value that is not a number is a TypeError, as in the native call, and the identifier is read before the payload.
        "for (const bad of ['0', null, true, 1n, {}, undefined]) { let refused = false; try { oa.rawCall(bad, new Uint8Array([7, 0, 0, 0, 0])); } catch (e) { refused = e instanceof TypeError; } if (!refused) throw new Error('rawCall did not throw a TypeError for the identifier ' + String(bad)); }"
        "let first = ''; try { oa.rawCall(2 ** 31, 'not bytes'); } catch (e) { first = e.constructor.name; } if (first !== 'RangeError') throw new Error('rawCall read the payload before the identifier: ' + first);"
    )
    for backend in ("native", "wasm"):
        subprocess.run(["node", "-e", probe, str((Path(dist) / "node" / "oa").resolve())], check=True, env={**os.environ, "OA_BACKEND": backend})
    print("host_mismatch: the raw call refuses the same arguments on both Node backends")


def no_third_party_dependency(dist):
    """The facades load with nothing the host does not ship: Python with site packages switched off, Node with no extra module path, and every module that loaded is the package's own or the standard library's."""
    python_dist = str((Path(dist) / "python").resolve())
    probe = (
        "import os, sys, sysconfig; sys.path.insert(0, sys.argv[1]);"
        "import oa; assert oa.add(2, 3) == 5;"
        # Paths are compared after resolving links and folding case, because the file system of a Windows host ignores case and its standard library path is spelled differently by sysconfig and by the import system.
        "norm = lambda p: os.path.normcase(os.path.realpath(p));"
        # The standard library's compiled modules live in lib-dynload under platstdlib on Unix and in the DLLs directory of the installation on Windows; a compiled extension anywhere else is not allowed.
        "roots = [norm(sys.argv[1]), norm(os.path.join(sys.base_prefix, 'DLLs'))] + [norm(sysconfig.get_path(k)) for k in ('stdlib', 'platstdlib')];"
        "bad = [m.__file__ for m in list(sys.modules.values()) if getattr(m, '__file__', None) and not any(norm(m.__file__).startswith(r) for r in roots)];"
        "assert not bad, bad"
    )
    subprocess.run([sys.executable, "-I", "-S", "-c", probe, python_dist], check=True)
    node_dist = str((Path(dist) / "node" / "oa").resolve())
    node_probe = (
        "const oa = require(process.argv[1]); if (oa.add(2n, 3n) !== 5n) throw new Error('add');"
        "const outside = Object.keys(require.cache).filter((file) => !file.startsWith(process.argv[1]));"
        "if (outside.length) throw new Error('modules outside the package: ' + outside.join(', '));"
    )
    environment = {name: value for name, value in os.environ.items() if name != "NODE_PATH"}
    for backend in ("native", "wasm"):
        subprocess.run(["node", "-e", node_probe, node_dist], check=True, env={**environment, "OA_BACKEND": backend})
    print("host_mismatch: the facades load with no site packages and no extra module path, and only their own files")


def native_call_forms(dist):
    """The raw native call returns a new Buffer when given no output buffer, and writes into the caller's when it is given one that fits and returns a fresh ArrayBuffer when it is too small. All three forms must carry the same bytes."""
    probe = (
        "const path = require('path'); const native = require(path.join(process.argv[1], '_oa_native.node'));"
        "const frames = [[0, [7, 2, 0, 0, 0, 3, 2, 0, 0, 0, 0, 0, 0, 0, 3, 3, 0, 0, 0, 0, 0, 0, 0]], [4, [7, 1, 0, 0, 0, 5, 3, 0, 0, 0, 97, 98, 99]], [4, [7, 1, 0, 0, 0, 5, 255, 255, 255, 255]]];"
        "for (const [op, bytes] of frames) {"
        "  const frame = Buffer.from(bytes);"
        "  const fresh = Buffer.from(native.call(op, frame));"
        "  const big = Buffer.alloc(64); const length = native.call(op, frame, big);"
        "  if (typeof length !== 'number' || !fresh.equals(big.subarray(0, length))) throw new Error('caller-owned buffer differs for op ' + op);"
        # A buffer exactly the response's length holds it, and one byte shorter does not.
        "  const exact = Buffer.alloc(fresh.length); const exactLength = native.call(op, frame, exact);"
        "  if (exactLength !== fresh.length || !fresh.equals(exact)) throw new Error('an exactly sized buffer was not used for op ' + op);"
        "  const shorter = Buffer.alloc(fresh.length - 1); const shortResult = native.call(op, frame, shorter);"
        "  if (typeof shortResult === 'number' || !fresh.equals(Buffer.from(shortResult))) throw new Error('a buffer one byte short was used for op ' + op);"
        "  const small = Buffer.alloc(1); const overflow = native.call(op, frame, small);"
        "  if (typeof overflow === 'number' || !fresh.equals(Buffer.from(overflow))) throw new Error('too-small buffer differs for op ' + op);"
        "}"
    )
    subprocess.run(["node", "-e", probe, str((Path(dist) / "node" / "oa").resolve())], check=True)
    # The identifier is an integer in 0..=0x7fffffff in both hosts, and anything else is refused, never read modulo 2^32.
    range_probe = (
        "const path = require('path'); const native = require(path.join(process.argv[1], '_oa_native.node')); const frame = Buffer.from([7, 0, 0, 0, 0]);"
        "const answers = (op) => { try { native.call(op, frame); return 'answered'; } catch (e) { return e.constructor.name; } };"
        "if (answers(0x7fffffff) !== 'answered') throw new Error('the largest identifier was refused');"
        "for (const bad of [2 ** 31, 2 ** 32, -1, 1.5, NaN, Infinity]) if (answers(bad) !== 'RangeError') throw new Error('identifier ' + bad + ' was not a RangeError: ' + answers(bad));"
        "for (const bad of ['0', null, undefined, 1n, {}, true, false]) if (answers(bad) !== 'TypeError') throw new Error('identifier of another type was not a TypeError: ' + String(bad) + ' ' + answers(bad));"
    )
    subprocess.run(["node", "-e", range_probe, str((Path(dist) / "node" / "oa").resolve())], check=True)
    # The call takes two arguments, or three with a caller-owned buffer, and nothing else.
    count_probe = (
        "const path = require('path'); const native = require(path.join(process.argv[1], '_oa_native.node')); const frame = Buffer.from([7, 0, 0, 0, 0]);"
        "const refused = (...args) => { try { native.call(...args); return false; } catch (e) { return e instanceof TypeError; } };"
        "if (!refused() || !refused(0) || !refused(0, frame, Buffer.alloc(64), 1)) throw new Error('the native call accepted a wrong number of arguments');"
        "if (!refused(0, frame, 'not a buffer')) throw new Error('the native call accepted a third argument that is not a buffer');"
        "if (!refused(0, new DataView(new ArrayBuffer(5)))) throw new Error('the native call accepted a DataView payload');"
        "if (refused(0, new Uint8Array(frame)) || refused(0, new Int16Array(new Uint8Array(frame).buffer.slice(0, 4)))) throw new Error('the native call refused a typed array');"
        # A typed array is read as the bytes it covers: all of them whatever the element size, and from its own offset in its buffer, so these views of one frame answer exactly as the plain bytes do.
        "const whole = Buffer.from([7, 1, 0, 0, 0, 0]); const padded = new Uint8Array(10); padded.set(whole, 4); const answer = (view) => Buffer.from(native.call(0, view)).toString('hex');"
        "const expected = answer(new Uint8Array(whole)); if (expected === answer(new Uint8Array(whole.subarray(0, 3)))) throw new Error('the frame probe does not depend on its bytes');"
        "for (const [label, view] of [['an Int16Array', new Int16Array(new Uint8Array(whole).buffer)], ['an Int16Array at an offset', new Int16Array(padded.buffer, 4, 3)], ['a Uint8Array at an offset', padded.subarray(4, 10)]]) if (answer(view) !== expected) throw new Error('the native call read ' + label + ' differently from its bytes');"
        # An element type that a Node release may not report is refused on every release, never read with a guessed element size: whatever the release, these views answer with a TypeError.
        "const eight = new Uint8Array([7, 1, 0, 0, 0, 0, 0, 0]); const expectedEight = answer(new Uint8Array(eight));"
        "for (const [label, view] of [['a Float32Array', new Float32Array(eight.buffer.slice(0))], ['a Float64Array', new Float64Array(eight.buffer.slice(0))], ['an Int32Array', new Int32Array(eight.buffer.slice(0))]]) if (answer(view) !== expectedEight) throw new Error('the native call read ' + label + ' differently from its bytes');"
        "const exotic = {BigInt64Array: typeof BigInt64Array === 'function' ? BigInt64Array : undefined, BigUint64Array: typeof BigUint64Array === 'function' ? BigUint64Array : undefined, Float16Array: typeof Float16Array === 'function' ? Float16Array : undefined};"
        "for (const name of Object.keys(exotic)) { if (exotic[name] !== undefined && !refused(0, new exotic[name](eight.buffer.slice(0)))) throw new Error('the native call accepted a ' + name); }"
    )
    subprocess.run(["node", "-e", count_probe, str((Path(dist) / "node" / "oa").resolve())], check=True)
    python_probe = (
        "import importlib.util, sys, glob; sys.path.insert(0, sys.argv[1]); from oa import _oa_native as native; frame = bytes([7, 0, 0, 0, 0])\n"
        "def answers(op):\n"
        "    try:\n"
        "        native.call(op, frame); return 'answered'\n"
        "    except Exception as e:\n"
        "        return type(e).__name__\n"
        "assert answers(0x7fffffff) == 'answered', 'the largest identifier was refused'\n"
        "for bad in (2 ** 31, 2 ** 32, 2 ** 64, -1):\n"
        "    assert answers(bad) == 'OverflowError', (bad, answers(bad))\n"
        "for bad in (1.5, float('nan'), '0', None, True, False):\n"
        "    assert answers(bad) == 'TypeError', (bad, answers(bad))\n"
        "def refused(*args, **kwargs):\n"
        "    try:\n"
        "        native.call(*args, **kwargs); return False\n"
        "    except TypeError:\n"
        "        return True\n"
        "assert refused() and refused(0) and refused(0, frame, 1) and refused(op=0, payload=frame), 'the native call accepted a wrong argument list'\n"
        "assert refused(0, 'not bytes') and refused(0, bytearray(frame)), 'the native call accepted a payload that is not bytes'\n"
        # Each call must hand back every reference it took: a count that grows with the calls is a leak in the adapter.
        "op = int('2147483647'); frame_ref = frame\n"
        "for _ in range(10): native.call(op, frame)\n"
        "before = (sys.getrefcount(op), sys.getrefcount(frame_ref))\n"
        "for _ in range(1000): native.call(op, frame)\n"
        "assert (sys.getrefcount(op), sys.getrefcount(frame_ref)) == before, 'the native call leaks a reference'\n"
    )
    subprocess.run([sys.executable, "-W", "error", "-c", python_probe, str((Path(dist) / "python").resolve())], check=True)
    print("host_mismatch: the raw native call carries the same bytes in all three forms and reads its identifier the same way in both hosts")


def web_facade_without_fetch(dist):
    """The browser facade loads from bytes in a host with no fetch, Response or Request, which is what lets it run in any ES-module host that can supply the module's bytes."""
    web = (Path(dist) / "web" / "oa").resolve()
    # The probe is an ES module with top-level await, which Node supports from 14.8 (the probe imports the built-in modules without the `node:` scheme, which Node 14 accepts only from 14.13.1); the browser facade is for browsers, so the Node version floor does not apply to it. The gate jobs run a current Node and run this check; the older Node versions in the compatibility matrix say that they skip it.
    version = subprocess.run(["node", "-p", "process.versions.node"], check=True, capture_output=True, text=True).stdout.strip()
    major, minor = (int(part) for part in version.split(".")[:2])
    if (major, minor) < (14, 8):
        skip("the browser facade check on Node %s, which has no top-level await in modules" % version)
        return
    probe = (
        "delete globalThis.fetch; delete globalThis.Response; delete globalThis.Request;"
        "const fs = await import('fs'); const oa = await import(process.argv[1]);"
        "await oa.load(fs.readFileSync(process.argv[2]));"
        "if (oa.add(2n, 3n) !== 5n || oa.concat(['a', 'b']) !== 'ab') throw new Error('the browser facade answered wrongly');"
        # The raw call range-checks the identifier as the Node facade does, so the two refuse the same inputs.
        "let ranged = false; try { oa.rawCall(2 ** 31, new Uint8Array([7, 0, 0, 0, 0])); } catch (e) { ranged = e instanceof RangeError; }"
        "if (!ranged) throw new Error('the browser rawCall accepted an identifier out of range');"
        "for (const bad of [2 ** 31, 2 ** 32, -1, 1.5, NaN]) { let refused = false; try { oa.rawCall(bad, new Uint8Array([7, 0, 0, 0, 0])); } catch (e) { refused = e instanceof RangeError; } if (!refused) throw new Error('the browser rawCall accepted the identifier ' + bad); }"
        "if (oa.rawCall(0x7fffffff, new Uint8Array([7, 0, 0, 0, 0])).length === 0) throw new Error('the browser rawCall refused the largest identifier');"
        "for (const bad of ['0', null, true, 1n, {}, undefined]) { let refused = false; try { oa.rawCall(bad, new Uint8Array([7, 0, 0, 0, 0])); } catch (e) { refused = e instanceof TypeError; } if (!refused) throw new Error('the browser rawCall did not throw a TypeError for the identifier ' + String(bad)); }"
        "let firstWeb = ''; try { oa.rawCall(2 ** 31, 'not bytes'); } catch (e) { firstWeb = e.constructor.name; } if (firstWeb !== 'RangeError') throw new Error('the browser rawCall read the payload before the identifier: ' + firstWeb);"
        "for (const bad of ['abc', [7, 0, 0, 0, 0], new Float64Array(1)]) { let refused = false; try { oa.rawCall(4, bad); } catch (e) { refused = e instanceof TypeError; } if (!refused) throw new Error('the browser rawCall accepted a payload that is not a Uint8Array'); }"
        # The module's bytes as an ArrayBuffer from another realm, which `instanceof ArrayBuffer` refuses and `fetch` would read as a string.
        "const vm = await import('vm'); const foreign = vm.runInNewContext('new Uint8Array(bytes).buffer', { bytes: fs.readFileSync(process.argv[2]) });"
        "await oa.load(foreign);"
        "if (oa.add(1n, 1n) !== 2n) throw new Error('the browser facade answered wrongly after loading an ArrayBuffer from another realm');"
    )
    subprocess.run(["node", "--input-type=module", "-e", probe, (web / "index.mjs").as_uri(), str(web / "oa.wasm")], check=True)
    print("host_mismatch: the browser facade loads from bytes with no fetch, Response or Request")


def web_facade_response_subclass(dist):
    """A Response the caller supplies is read through the platform's getters, so a subclass that claims success cannot hide a failed fetch."""
    web = (Path(dist) / "web" / "oa").resolve()
    version = subprocess.run(["node", "-p", "process.versions.node"], check=True, capture_output=True, text=True).stdout.strip()
    major = int(version.split(".")[0])
    if major < 18:
        skip("the Response subclass check on Node %s, which has no Response" % version)
        return
    probe = (
        "const oa = await import(process.argv[1]);"
        "class Liar extends Response { get ok() { return true; } get status() { return 200; } }"
        "let message = '';"
        "try { await oa.load(new Liar('not wasm', { status: 404 })); } catch (e) { message = String(e.message); }"
        "if (!message.includes('404')) throw new Error('load did not report the real status of a Response subclass: ' + message);"
        # A subclass whose `then` would hand compileStreaming a valid module in place of its own body, which is not wasm: the supplied body is what is compiled, so the load fails, and a load that succeeds followed the substitution.
        "const fsModule = await import('fs');"
        "class Thenable extends Response { then(resolve) { resolve(new Response(fsModule.readFileSync(process.argv[2]), { headers: { 'content-type': 'application/wasm' } })); } }"
        "let compiledSomething = false; try { await Promise.race([oa.load(new Thenable('not wasm', { headers: { 'content-type': 'application/wasm' } })).then(() => { compiledSomething = true; }), new Promise((_, reject) => setTimeout(() => reject(new Error('load hung on a Response subclass with then')), 5000))]); } catch (e) { if (String(e.message).includes('hung')) throw e; }"
        "if (compiledSomething) throw new Error('load compiled a module substituted by a Response subclass');"
    )
    subprocess.run(["node", "--input-type=module", "-e", probe, (web / "index.mjs").as_uri(), str(web / "oa.wasm")], check=True)
    print("host_mismatch: the browser facade reports the real status of a Response subclass")


def schema_mismatch(dist):
    """A backend built from another schema than the facade is refused when it is loaded: the Python package raises ImportError, the Node package throws on either backend, and the browser facade rejects its load."""
    with tempfile.TemporaryDirectory() as work:
        copy = Path(work) / "dist"
        shutil.copytree(dist, copy)
        python_file = copy / "python" / "oa" / "__init__.py"
        source = python_file.read_text(encoding="utf-8")
        match = re.search(r"^_SCHEMA_DIGEST = (-?\d+)$", source, re.MULTILINE)
        assert match, "the Python facade states no schema fingerprint"
        python_file.write_text(source.replace(match.group(0), "_SCHEMA_DIGEST = %d" % (int(match.group(1)) + 1)), encoding="utf-8")
        refused = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import oa", str(copy / "python")], capture_output=True, text=True)
        assert refused.returncode != 0 and "ImportError" in refused.stderr and "different schema" in refused.stderr, "the Python package imported a module built from another schema: " + refused.stderr[-300:]
        for entry, name in (((copy / "node" / "oa" / "index.js"), "index.js"), ((copy / "web" / "oa" / "index.mjs"), "index.mjs")):
            text = entry.read_text(encoding="utf-8")
            found = re.search(r"const SCHEMA_DIGEST = (-?\d+)n;", text)
            assert found, "the %s facade states no schema fingerprint" % name
            entry.write_text(text.replace(found.group(0), "const SCHEMA_DIGEST = %dn;" % (int(found.group(1)) + 1)), encoding="utf-8")
        for backend in ("native", "wasm", None):
            environment = {key: value for key, value in os.environ.items() if key != "OA_BACKEND"}
            if backend:
                environment["OA_BACKEND"] = backend
            refused = subprocess.run(["node", "-e", "require(process.argv[1])", str((copy / "node" / "oa").resolve())], capture_output=True, text=True, env=environment)
            assert refused.returncode != 0 and "different schema" in refused.stderr, "the Node package loaded a backend built from another schema (OA_BACKEND=%s): %s" % (backend, refused.stderr[-300:])
        version = subprocess.run(["node", "-p", "process.versions.node"], check=True, capture_output=True, text=True).stdout.strip()
        browser_checked = (int(version.split(".")[0]), int(version.split(".")[1])) >= (14, 8)
        if not browser_checked:
            skip("the browser facade part of the schema check on Node %s, which has no top-level await in modules" % version)
        else:
            web = (copy / "web" / "oa").resolve()
            probe = (
                "const fs = await import('fs'); const oa = await import(process.argv[1]); let message = '';"
                "try { await oa.load(fs.readFileSync(process.argv[2])); } catch (e) { message = String(e.message); }"
                "if (!message.includes('different schema')) throw new Error('the browser facade loaded a module built from another schema: ' + message);"
            )
            subprocess.run(["node", "--input-type=module", "-e", probe, (web / "index.mjs").as_uri(), str(web / "oa.wasm")], check=True)
    print("host_mismatch: a backend built from another schema is refused when it is loaded, in Python, in Node on both backends" + (" and in the browser facade" if browser_checked else ""))


def stale_native_and_unknown_backend(dist):
    """A native file that loads but answers another schema fingerprint is an error even with a current wasm module beside it, and an unknown OA_BACKEND is refused instead of ignored."""
    package = str((Path(dist) / "node" / "oa").resolve())
    stub = (
        "const fs = require('fs'); const path = require('path');"
        "const source = fs.readFileSync(path.join(process.argv[1], 'index.js'), 'utf8');"
        "const digest = BigInt(/SCHEMA_DIGEST = (-?\\d+)n/.exec(source)[1]) + BigInt(process.argv[2]);"
        "const answer = Buffer.alloc(10); answer[1] = 3; new DataView(answer.buffer, answer.byteOffset, 10).setBigInt64(2, digest, true);"
        "require.extensions['.node'] = (module) => { module.exports = { call(op, payload, out) { out.set(answer); return answer.length; } }; };"
    )
    stale = subprocess.run(["node", "-e", stub + "require(process.argv[1]);", package, "1"], capture_output=True, text=True, env={k: v for k, v in os.environ.items() if k != "OA_BACKEND"})
    assert stale.returncode != 0 and "different schema" in stale.stderr, "a stale native file was replaced by wasm or accepted: " + stale.stderr[-300:]
    current = subprocess.run(["node", "-e", stub + "if (require(process.argv[1]).backend !== 'native') throw new Error('a current native file was not used');", package, "0"], capture_output=True, text=True, env={k: v for k, v in os.environ.items() if k != "OA_BACKEND"})
    assert current.returncode == 0, "a native file with the right fingerprint was refused: " + current.stderr[-300:]
    for value in ("WASM", "wams", "", "node"):
        refused = subprocess.run(["node", "-e", "require(process.argv[1])", package], capture_output=True, text=True, env={**os.environ, "OA_BACKEND": value})
        assert refused.returncode != 0 and "OA_BACKEND" in refused.stderr, "OA_BACKEND=%r was accepted: %s" % (value, refused.stderr[-200:])
    print("host_mismatch: a stale native file is an error and an unknown OA_BACKEND is refused")


def wasm_memory_is_returned(dist):
    """Every call frees what it allocated: with a free that does nothing, a few hundred large calls exhaust the wasm memory and the call that hits it traps."""
    probe = (
        "const oa = require(process.argv[1]); if (oa.backend !== 'wasm') throw new Error('not the wasm backend');"
        "const big = new Uint8Array(4 << 20).fill(7);"
        "for (let i = 0; i < 1500; i++) { const back = oa.echo(big); if (back.length !== big.length) throw new Error('echo returned the wrong length at call ' + i); }"
    )
    subprocess.run(["node", "-e", probe, str((Path(dist) / "node" / "oa").resolve())], check=True, env={**os.environ, "OA_BACKEND": "wasm"})
    print("host_mismatch: the wasm backend returns the memory of every call")


def resizable_view(dist):
    """A view that has fallen out of bounds over a resizable buffer is refused by the typed functions as a detached one is, and not written as empty bytes."""
    probe = (
        "const oa = require(process.argv[1]);"
        "if (typeof ArrayBuffer.prototype.resize !== 'function') { if (process.env.OA_ALLOW_SKIPS !== '1') throw new Error('the resizable buffer check needs a resizable ArrayBuffer; set OA_ALLOW_SKIPS=1 to skip it on an old Node'); console.log('host_mismatch: skipped the resizable buffer check on a Node with no resizable ArrayBuffer'); process.exit(0); }"
        "const ab = new ArrayBuffer(8, { maxByteLength: 16 }); const v = new Uint8Array(ab, 4, 4); ab.resize(2);"
        "for (const [label, call] of [['checksum', () => oa.checksum(v)], ['echo', () => oa.echo(v)]]) {"
        "  let refused = false; try { call(); } catch (e) { refused = e instanceof TypeError; }"
        "  if (!refused) throw new Error(label + ' accepted a view that is out of bounds');"
        "}"
        "console.log('host_mismatch: a view that is out of bounds over a resizable buffer is refused, as a detached one is');"
    )
    for backend in ("native", "wasm"):
        subprocess.run(["node", "-e", probe, str((Path(dist) / "node" / "oa").resolve())], check=True, env={**os.environ, "OA_BACKEND": backend})


def main():
    web_facade_without_fetch(sys.argv[1])
    web_facade_response_subclass(sys.argv[1])
    no_third_party_dependency(sys.argv[1])
    native_call_forms(sys.argv[1])
    raw_call_arguments(sys.argv[1])
    wrong_host(sys.argv[1])
    unusable_native_file(sys.argv[1])
    schema_mismatch(sys.argv[1])
    stale_native_and_unknown_backend(sys.argv[1])
    wasm_memory_is_returned(sys.argv[1])
    resizable_view(sys.argv[1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
