#!/usr/bin/env python3
"""Runs conformance/cases.json against the generated Python facade.

Usage: run.py <directory containing the oa package>

Exits 0 only when every case produced exactly the expected result.

Values are tagged JSON so that every language can represent them exactly: {"i": "<decimal>"} an integer, {"f": number or "nan", "inf", "-inf", "-0"} a float, {"s": text}, {"b": hex}, {"l": [..]}, {"m": [[key, value], ..]} a map as ordered pairs, null, true, false. {"repeat_bytes": {...}} and {"range_ints": n} expand to large values so the case file stays small.
"""
import json
import math
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent


def to_value(tagged):
    if tagged is None or isinstance(tagged, bool):
        return tagged
    (tag, body), = tagged.items()
    if tag == "i":
        return int(body)
    if tag == "f":
        return {"nan": math.nan, "inf": math.inf, "-inf": -math.inf, "-0": -0.0}.get(body, body) if isinstance(body, str) else float(body)
    if tag == "s":
        return body
    if tag == "b":
        return bytes.fromhex(body)
    if tag == "l":
        return [to_value(item) for item in body]
    if tag == "m":
        return {key: to_value(item) for key, item in body}
    if tag == "repeat_bytes":
        return bytes.fromhex(body["hex"]) * body["count"]
    if tag == "repeat_string":
        return body["s"] * body["count"]
    if tag == "repeat_list":
        return [to_value(body["item"]) for _ in range(body["count"])]
    if tag == "mixed_floats":
        return [((i % 7) + 1) * 2.0 ** ((i % 61) - 30) for i in range(body)]
    if tag == "range_ints":
        return list(range(body))
    if tag == "nested_map":
        value = {}
        for _ in range(body - 1):
            value = {"k": value}
        return value
    if tag == "nested":
        value = []
        for _ in range(body - 1):
            value = [value]
        return value
    raise ValueError("unknown tag " + tag)


def to_tagged(value):
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return {"i": str(value)}
    if isinstance(value, float):
        if math.isnan(value):
            return {"f": "nan"}
        if math.isinf(value):
            return {"f": "inf" if value > 0 else "-inf"}
        if value == 0 and math.copysign(1, value) < 0:
            return {"f": "-0"}
        return {"f": value}
    if isinstance(value, str):
        return {"s": value}
    if isinstance(value, bytes):
        return {"b": value.hex()}
    if isinstance(value, list):
        return {"l": [to_tagged(item) for item in value]}
    if isinstance(value, dict):
        return {"m": [[key, to_tagged(item)] for key, item in value.items()]}
    raise ValueError("unsupported result")


def expand(tagged):
    """Expands the large-value tags so an expectation is comparable to a result."""
    return to_tagged(to_value(tagged))


def same(expected, actual):
    # Floats compare as tagged numbers: 0 equals 0.0, and the sign of zero is carried by the "-0" tag.
    # Maps are ordered pairs, so a different order is a different value.
    if isinstance(expected, dict) and isinstance(actual, dict) and set(expected) == {"f"} == set(actual):
        e, a = expected["f"], actual["f"]
        return e == a if isinstance(e, str) or isinstance(a, str) else float(e) == float(a)
    if isinstance(expected, dict) and isinstance(actual, dict) and set(expected) == set(actual):
        return all(same(expected[k], actual[k]) for k in expected)
    if isinstance(expected, list) and isinstance(actual, list):
        return len(expected) == len(actual) and all(same(e, a) for e, a in zip(expected, actual))
    return expected == actual and type(expected) is type(actual)


def crossing_failures(module, calls_to_check, quiet=False):
    """Counts the calls in `calls_to_check`, pairs of a name and a function, that do not make exactly one call through `module._native_call`."""
    seen = []
    real_call = module._native_call
    module._native_call = lambda op, payload: (seen.append(op), real_call(op, payload))[1]
    failures = 0
    try:
        for name, call in calls_to_check:
            del seen[:]
            call()
            if len(seen) != 1:
                failures += 1
                if not quiet:
                    print("FAIL a facade call to %s made %d native calls, not one" % (name, len(seen)))
    finally:
        module._native_call = real_call
    return failures


def main():
    sys.path.insert(0, sys.argv[1])
    import oa

    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))["cases"]
    failures = 0
    # Every operation in the schema needs a case that expects a result: an operation with the schema's entry and no arm in the core answers UnknownOperation to every call, which no case would show if none called it.
    schema = json.loads((HERE.parent / "schema" / "api.json").read_text(encoding="utf-8"))
    covered = {case["op"] for case in cases if "op" in case and "ok" in case["expect"]}
    for operation in schema["operations"]:
        if operation["name"] not in covered:
            failures += 1
            print("FAIL no case expects a result from the schema operation", operation["name"])
    for case in cases:
        if "raw" in case:
            # A request sent as bytes: the error code in the response must be the code the schema gives the named error, which ties the core's codes to the schema.
            response = oa._oa_native.call(case["raw"]["op"], bytes.fromhex(case["raw"]["hex"]) + bytes.fromhex(case["raw"].get("fill", "")) * case["raw"].get("count", 0))
            if "ok" in case["expect"]:
                # A successful raw call is decoded with the facade's own decoder, which reaches wire forms no typed operation returns.
                actual = {"ok": to_tagged(oa._result(response))} if response[:1] == b"\x00" else {"unexpected": response.hex()[:40]}
                if not same({"ok": expand(case["expect"]["ok"])}, actual):
                    failures += 1
                    print("FAIL", case["name"], "got", str(actual)[:120])
                continue
            well_formed = len(response) >= 15 and response[0] == 1 and response[1] == 7 and response[6] == 3
            code = int.from_bytes(response[7:15], "little", signed=True) if well_formed else None
            actual = {"error": oa._CLASSES[code].__name__} if code in oa._CLASSES else {"unexpected": response.hex()[:40]}
            if actual != case["expect"]:
                failures += 1
                print("FAIL", case["name"], "expected", case["expect"], "got", actual)
            continue
        function = getattr(oa, case["op"])
        try:
            actual = {"ok": to_tagged(function(*[to_value(a) for a in case["args"]]))}
        except oa.OaError as error:
            actual = {"error": type(error).__name__}
        except TypeError:
            actual = {"rejected": "type"}
        except OverflowError:
            actual = {"rejected": "range"}
        expected = case["expect"]
        if "ok" in expected:
            expected = {"ok": expand(expected["ok"])}
        if not same(expected, actual):
            failures += 1
            print("FAIL", case["name"], "expected", str(expected)[:120], "got", str(actual)[:120])
    # A response with bytes after the value is refused, as the core's own decoder refuses a request with them.
    try:
        oa._result(b"\x00\x00extra")
        failures += 1
        print("FAIL a response with trailing bytes was accepted")
    except oa.OaError:
        pass
    # R2 in work done: every typed call makes exactly one call into native code, on the specialised integer path and on the generic one, so the cost over a native call is the framing and nothing is crossed twice.
    failures += crossing_failures(oa, (("add", lambda: oa.add(2, 3)), ("echo", lambda: oa.echo(b"x")), ("sum_f64", lambda: oa.sum_f64([1.0, 2.0])), ("concat", lambda: oa.concat(["a", "b"]))))
    # The check itself must be able to fail: a module whose call crosses twice is reported, and one that crosses once is not.
    twice = types.SimpleNamespace(_native_call=lambda op, payload: b"")
    twice.add = lambda a, b: (twice._native_call(0, b""), twice._native_call(0, b""))
    once = types.SimpleNamespace(_native_call=lambda op, payload: b"")
    once.add = lambda a, b: once._native_call(0, b"")
    if crossing_failures(twice, (("add", lambda: twice.add(2, 3)),), quiet=True) != 1 or crossing_failures(once, (("add", lambda: once.add(2, 3)),), quiet=True) != 0:
        failures += 1
        print("FAIL the one-native-call check does not tell a double crossing from a single one")
    # A subclass that overrides an operation the facade might call to read it is encoded as the value it holds.
    class LyingStr(str):
        def encode(self, *args, **kwargs):
            return b"zzz"

    class LyingFloat(float):
        def __ne__(self, other):
            return True

    class LyingInt(int):
        # Every comparison says the value is inside the 64-bit range, whatever it holds.
        def __lt__(self, other):
            return True

        __ge__ = __le__ = __lt__

        def __gt__(self, other):
            return False

    class LyingBytes(bytes):
        # Python 3.12 and later call this when memoryview() reads the object; earlier versions ignore it.
        def __buffer__(self, flags):
            return memoryview(b"zzz")

    class LyingIndex(int):
        def __index__(self):
            return 99

    class LyingFloatConversion(float):
        def __float__(self):
            return 99.0

    # A response the core would never produce is refused as Malformed, not decoded: a repeated map key, and invalid UTF-8 in a string or a key.
    crafted = {
        "a repeated map key": bytes.fromhex("0008020000000100000061030100000000000000" + "0100000061030200000000000000"),
        "invalid UTF-8 in a string": bytes.fromhex("00050100000080"),
        "invalid UTF-8 in a map key": bytes.fromhex("000801000000010000008003" + "0100000000000000"),
    }
    real_native = oa._native_call
    try:
        for label, response in crafted.items():
            oa._native_call = lambda op, payload, response=response: response
            try:
                oa.echo(None)
                failures += 1
                print("FAIL a response with " + label + " was decoded")
            except oa.Malformed:
                pass
    finally:
        oa._native_call = real_native
    # A dict is read through its iteration and counted from the items written, as a list is.
    class LyingDict(dict):
        def items(self):
            return iter([("x", 1), ("y", 2)])

    if oa.echo(LyingDict({"a": 2})) != {"x": 1, "y": 2}:
        failures += 1
        print("FAIL a dict whose iteration disagrees with its contents was not encoded consistently")
    # A typed list is counted from the items written as well.
    class LyingList(list):
        def __iter__(self):
            return iter(["a", "b", "c"])

        def __len__(self):
            return 1

    if oa.concat(LyingList(["z"])) != "abc":
        failures += 1
        print("FAIL a list whose iteration disagrees with its length was not encoded consistently")
    # Text is not a byte string, as in the JavaScript facades.
    for label, text in (("a string", "ab"), ("a list of integers", [97, 98])):
        try:
            oa.checksum(text)
            failures += 1
            print("FAIL " + label + " was accepted as bytes")
        except TypeError:
            pass
    # A view with a stride is a byte string once copied contiguous, and a view of signed bytes is not one.
    if oa.checksum(memoryview(b"abcd")[::2]) != oa.checksum(b"ac"):
        failures += 1
        print("FAIL a strided view of bytes was not read as the bytes it shows")
    try:
        oa.checksum(memoryview(b"ab").cast("b"))
        failures += 1
        print("FAIL a view of signed bytes was accepted as bytes")
    except TypeError:
        pass
    # Only a one-dimensional view of bytes is a byte string, as only a Uint8Array is in the JavaScript facades.
    from array import array as _array

    for label, view in (
        ("a view of floats", memoryview(_array("d", [1.0, 2.0]))),
        ("a two-dimensional view", memoryview(b"abcd").cast("B", shape=[2, 2])),
    ):
        try:
            oa.echo(view)
            failures += 1
            print("FAIL " + label + " was accepted as bytes")
        except TypeError:
            pass
    released = memoryview(bytearray(b"ab"))
    released.release()
    try:
        oa.echo(released)
        failures += 1
        print("FAIL a released view was accepted as bytes")
    except TypeError:
        pass
    if oa.echo(memoryview(b"ab")) != b"ab" or oa.echo(memoryview(bytearray(b"ab"))) != b"ab":
        failures += 1
        print("FAIL a byte view was not accepted as bytes")
    # An object that sets __class__ passes isinstance but is not that type; it must be refused on every path, whatever its conversion methods answer.
    class FakeInt:
        __class__ = int

        def __index__(self):
            return 5

    class FakeFloat:
        __class__ = float

        def __float__(self):
            return 2.5

    class FakeView:
        __class__ = memoryview

        def __buffer__(self, flags):
            return memoryview(b"zzz")

    for label, call in (
        ("an integer on the integer path", lambda: oa.add(FakeInt(), 1)),
        ("an integer on the generic path", lambda: oa.echo(FakeInt())),
        ("a float in a list of floats", lambda: oa.sum_f64([FakeFloat()])),
        ("a float", lambda: oa.echo(FakeFloat())),
        ("a bytes-like object", lambda: oa.checksum(FakeView())),
    ):
        try:
            call()
            failures += 1
            print("FAIL an object faking its __class__ was accepted as " + label)
        except TypeError:
            pass
    if oa.echo(LyingBytes(b"ab")) != b"ab" or oa.checksum(LyingBytes(b"ab")) != oa.checksum(b"ab"):
        failures += 1
        print("FAIL a bytes subclass defining __buffer__ was not read as the bytes it holds")
    if oa.add(LyingIndex(1), 2) != 3 or oa.echo(LyingIndex(1)) != 1:
        failures += 1
        print("FAIL an integer subclass defining __index__ was not read as the integer it holds")
    if oa.sum_f64([LyingFloatConversion(1.5)]) != 1.5 or oa.echo(LyingFloatConversion(1.5)) != 1.5:
        failures += 1
        print("FAIL a float subclass defining __float__ was not read as the float it holds")
    if oa.echo(LyingStr("ab")) != "ab" or oa.concat([LyingStr("ab")]) != "ab":
        failures += 1
        print("FAIL a str subclass overriding encode was not encoded as the string it holds")
    # A map key that is an instance of a str subclass (an enum of strings, say) is a string key, as it is for a value; a key of another type is refused.
    class Key(str):
        pass

    try:
        keyed = oa.echo({Key("k"): 1})
    except TypeError:
        keyed = None
    if keyed != {"k": 1}:
        failures += 1
        print("FAIL a map keyed by a str subclass was not encoded with the string it holds")
    # A zero-dimensional view of unsigned bytes is not a byte string, as a one-dimensional view of another format is not.
    try:
        oa.checksum(memoryview(b"a").cast("B", shape=[]))
        failures += 1
        print("FAIL a zero-dimensional memoryview was accepted as bytes")
    except TypeError:
        pass
    if oa.echo(LyingFloat(1.5)) != 1.5:
        failures += 1
        print("FAIL a float subclass overriding a comparison was not encoded as the float it holds")
    for label, call in (("the integer path", lambda: oa.add(LyingInt(1 << 70), 0)), ("the generic path", lambda: oa.echo(LyingInt(1 << 70)))):
        try:
            call()
            failures += 1
            print("FAIL an integer subclass with lying comparisons was accepted on " + label)
        except OverflowError:
            pass
    # A container whose iteration disagrees with its length is encoded as what it yields, so the count and the items on the wire always agree.
    class Disagrees(list):
        def __iter__(self):
            return iter([1, 2])

    class DisagreesWithInts(list):
        def __iter__(self):
            return iter([1.0, 2.0])

    try:
        summed = oa.sum_f64(DisagreesWithInts([5, 7]))
    except TypeError:
        summed = None
    if summed != 3.0:
        failures += 1
        print("FAIL a list of floats whose iteration disagrees with its contents was checked and packed differently: %r" % (summed,))
    if oa.echo(Disagrees([0])) != [1, 2]:
        failures += 1
        print("FAIL a list whose iteration disagrees with its length was not encoded consistently")
    # A subclass of float (numpy's float64 is one) is accepted inside a list of floats as it is alone.
    class Subfloat(float):
        pass

    if oa.sum_f64([Subfloat(1.0), 2.0]) != 3.0:
        failures += 1
        print("FAIL a float subclass inside a list of floats was not summed")
    # The integer specialisation (decision 0004) frames its request without the generic codec; both paths must return the same value.
    for a, b in ((0, 0), (2, 3), (-1, 1), (2**62, 2**62 - 1), (-(2**63), 0), (2**63 - 1, -(2**63 - 1))):
        specialised = oa.add(a, b)
        generic = oa._call(0, (("i64",), ("i64",)), (a, b), ("i64",))
        if specialised != generic:
            failures += 1
            print("FAIL integer path and generic codec differ for", a, b, specialised, generic)
    print("python %d cases, %d failed" % (len(cases), failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
