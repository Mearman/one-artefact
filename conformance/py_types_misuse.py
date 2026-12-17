"""Every line ending in `# error` must be refused by mypy --strict against the generated Python facade, and no other line may be: it shows that the annotations say what the schema says."""
import oa

a: str = oa.add(2, 3)  # error
b: int = oa.concat(["a"])  # error
c: int = oa.sum_f64([1.0])  # error
d: str = oa.checksum(b"abc")  # error
e: str = oa.divide(7, 2)  # error
oa.add("2", 3)  # error
oa.concat("ab")  # error
oa.sum_f64(1.0)  # error
oa.checksum("abc")  # error
f: int = oa.sum_f64([1.0]) + 1  # error
g: float = oa.sum_f64([1.0])
h: int = oa.checksum(b"abc")
