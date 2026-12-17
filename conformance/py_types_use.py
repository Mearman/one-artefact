"""Checked by mypy --strict against the generated Python facade: every operation is called with the types the schema gives it, and each result is bound to the type the schema declares."""
import oa

total: int = oa.add(2, 3)
joined: str = oa.concat(["a", "b"])
summed: float = oa.sum_f64([1.0, 2.0])
digest: int = oa.checksum(b"abc")
echoed: object = oa.echo({"any": "thing"})
quotient: int = oa.divide(7, 2)
error: oa.OaError = oa.Malformed(1, "x")
