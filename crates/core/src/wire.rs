//! The wire codec. See `docs/wire-format.md` for the format.

use crate::{Code, Error, Value};
use std::collections::BTreeSet;

const NULL: u8 = 0;
const FALSE: u8 = 1;
const TRUE: u8 = 2;
const INT: u8 = 3;
const FLOAT: u8 = 4;
const STR: u8 = 5;
const BYTES: u8 = 6;
const LIST: u8 = 7;
const MAP: u8 = 8;
const FLOATS: u8 = 9;

/// The deepest nesting the decoder accepts, so that a hostile input cannot exhaust the stack.
pub const MAX_DEPTH: usize = 64;

/// The most values one request may decode into. A one-byte element decodes into a whole `Value` several times its size, so without a bound the memory a request needs grows with its length many times over and could exhaust a 32-bit wasm memory or abort a native process. With it the number of decoded values is fixed whatever the input length; the memory is that count times the size of the largest value (a map entry is larger than a plain value) plus the bytes of strings and byte arrays, which the input length bounds (a map key is held twice while its uniqueness is checked, once in the value and once in the set of keys seen), and a vector may hold up to twice what it needs while it grows.
pub const MAX_VALUES: usize = 1 << 22;

/// Appends the encoding of `value`.
///
/// Fails with `Limit` when a string, byte string, list or map is longer than a 32-bit length can describe, so that a long value is never silently truncated.
pub fn encode(value: &Value, out: &mut Vec<u8>) -> Result<(), Error> {
    match value {
        Value::Null => out.push(NULL),
        Value::Bool(false) => out.push(FALSE),
        Value::Bool(true) => out.push(TRUE),
        Value::Int(n) => {
            out.push(INT);
            out.extend_from_slice(&n.to_le_bytes());
        }
        Value::Float(x) => {
            out.push(FLOAT);
            // Every NaN is written as one canonical bit pattern so that backends agree byte for byte.
            let bits = if x.is_nan() {
                0x7ff8_0000_0000_0000u64
            } else {
                x.to_bits()
            };
            out.extend_from_slice(&bits.to_le_bytes());
        }
        Value::Str(s) => {
            out.push(STR);
            put_len(s.len(), out)?;
            out.extend_from_slice(s.as_bytes());
        }
        Value::Bytes(b) => {
            out.push(BYTES);
            put_len(b.len(), out)?;
            out.extend_from_slice(b);
        }
        Value::List(items) => {
            out.push(LIST);
            put_len(items.len(), out)?;
            for item in items {
                encode(item, out)?;
            }
        }
        Value::Floats(values) => {
            out.push(FLOATS);
            put_len(values.len(), out)?;
            for x in values {
                out.extend_from_slice(&canonical_bits(*x).to_le_bytes());
            }
        }
        Value::Map(entries) => {
            out.push(MAP);
            put_len(entries.len(), out)?;
            for (key, item) in entries {
                put_len(key.len(), out)?;
                out.extend_from_slice(key.as_bytes());
                encode(item, out)?;
            }
        }
    }
    Ok(())
}

/// Every NaN is written as one canonical bit pattern so that backends agree byte for byte.
fn canonical_bits(x: f64) -> u64 {
    if x.is_nan() {
        0x7ff8_0000_0000_0000
    } else {
        x.to_bits()
    }
}

fn put_len(len: usize, out: &mut Vec<u8>) -> Result<(), Error> {
    let len = u32::try_from(len)
        .map_err(|_| Error::new(Code::Limit, "value too long for the wire format"))?;
    out.extend_from_slice(&len.to_le_bytes());
    Ok(())
}

/// Decodes exactly one value and rejects trailing bytes.
pub fn decode(input: &[u8]) -> Result<Value, Error> {
    let mut reader = Reader {
        input,
        pos: 0,
        values: 0,
    };
    let value = reader.value(0)?;
    if reader.pos != input.len() {
        return Err(malformed("trailing bytes"));
    }
    Ok(value)
}

fn malformed(message: &str) -> Error {
    Error::new(Code::Malformed, message)
}

struct Reader<'a> {
    input: &'a [u8],
    pos: usize,
    /// How many values have been started, checked against `MAX_VALUES`.
    values: usize,
}

impl<'a> Reader<'a> {
    fn take(&mut self, n: usize) -> Result<&'a [u8], Error> {
        // Compared by subtraction, which cannot overflow, and not by adding `n` to the position: a length near 2^32 overflows a 32-bit address on wasm32 and not a 64-bit one, so adding first would answer such a frame with a different message on each backend.
        if n > self.input.len() - self.pos {
            return Err(malformed("truncated input"));
        }
        let end = self.pos + n;
        let slice = &self.input[self.pos..end];
        self.pos = end;
        Ok(slice)
    }

    fn u32(&mut self) -> Result<usize, Error> {
        let b = self.take(4)?;
        Ok(u32::from_le_bytes([b[0], b[1], b[2], b[3]]) as usize)
    }

    fn string(&mut self) -> Result<String, Error> {
        let len = self.u32()?;
        let bytes = self.take(len)?;
        String::from_utf8(bytes.to_vec()).map_err(|_| malformed("invalid utf-8"))
    }

    fn value(&mut self, depth: usize) -> Result<Value, Error> {
        if depth > MAX_DEPTH {
            return Err(Error::new(Code::Limit, "nesting too deep"));
        }
        self.values += 1;
        if self.values > MAX_VALUES {
            return Err(Error::new(Code::Limit, "too many values in the request"));
        }
        let tag = self.take(1)?[0];
        match tag {
            NULL => Ok(Value::Null),
            FALSE => Ok(Value::Bool(false)),
            TRUE => Ok(Value::Bool(true)),
            INT => {
                let b = self.take(8)?;
                Ok(Value::Int(i64::from_le_bytes(b.try_into().unwrap())))
            }
            FLOAT => {
                let b = self.take(8)?;
                Ok(Value::Float(f64::from_bits(u64::from_le_bytes(
                    b.try_into().unwrap(),
                ))))
            }
            STR => Ok(Value::Str(self.string()?)),
            BYTES => {
                let len = self.u32()?;
                Ok(Value::Bytes(self.take(len)?.to_vec()))
            }
            LIST => {
                let count = self.u32()?;
                // Each item takes at least one byte, so a count above the remaining input is malformed. This also bounds the allocation.
                if count > self.input.len() - self.pos {
                    return Err(malformed("list count exceeds input"));
                }
                // No reservation from the declared count: nested lists would each reserve it at once. The vector grows as elements are actually read.
                let mut items = Vec::new();
                for _ in 0..count {
                    items.push(self.value(depth + 1)?);
                }
                Ok(Value::List(items))
            }
            FLOATS => {
                let count = self.u32()?;
                // The declared count is checked against the remaining input before anything is allocated.
                if count > (self.input.len() - self.pos) / 8 {
                    return Err(malformed("float count exceeds input"));
                }
                let bytes = self.take(count * 8)?;
                Ok(Value::Floats(
                    bytes
                        .chunks_exact(8)
                        .map(|chunk| f64::from_bits(u64::from_le_bytes(chunk.try_into().unwrap())))
                        .collect(),
                ))
            }
            MAP => {
                let count = self.u32()?;
                // Each entry takes at least five bytes (a key length and a tag).
                if count > (self.input.len() - self.pos) / 5 {
                    return Err(malformed("map count exceeds input"));
                }
                let mut entries = Vec::new();
                // A map decodes into a Python dict and a JavaScript Map, which hold one entry per key, so a repeated key would be dropped silently by every facade while the core kept both; it is refused here instead.
                // An ordered set and not a hash set: on wasm the standard library's hash keys are the same in every instance, so crafted keys could collide and make a hash set quadratic there while it stays linear natively.
                let mut seen = BTreeSet::new();
                for _ in 0..count {
                    let key = self.string()?;
                    if !seen.insert(key.clone()) {
                        return Err(malformed("duplicate map key"));
                    }
                    let item = self.value(depth + 1)?;
                    entries.push((key, item));
                }
                Ok(Value::Map(entries))
            }
            _ => Err(malformed("unknown tag")),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn round_trips_every_variant() {
        let value = Value::List(vec![
            Value::Null,
            Value::Bool(true),
            Value::Bool(false),
            Value::Int(i64::MIN),
            Value::Float(1.5),
            Value::Str("héllo".into()),
            Value::Bytes(vec![0, 255]),
            Value::Map(vec![("k".into(), Value::List(vec![]))]),
        ]);
        let mut out = Vec::new();
        encode(&value, &mut out).unwrap();
        assert_eq!(decode(&out).unwrap(), value);
    }

    #[test]
    fn packed_floats_round_trip_and_canonicalise_nan() {
        let value = Value::Floats(vec![1.5, f64::from_bits(0x7ff8_0000_0000_0001), -0.0]);
        let mut out = Vec::new();
        encode(&value, &mut out).unwrap();
        assert_eq!(out.len(), 1 + 4 + 3 * 8);
        let Value::Floats(back) = decode(&out).unwrap() else {
            panic!("not floats")
        };
        assert_eq!(back[0], 1.5);
        assert_eq!(back[1].to_bits(), 0x7ff8_0000_0000_0000);
        assert!(back[2].is_sign_negative() && back[2] == 0.0);
    }

    #[test]
    fn packed_floats_reject_a_count_beyond_the_input() {
        let mut input = vec![FLOATS];
        input.extend_from_slice(&2u32.to_le_bytes());
        input.extend_from_slice(&[0; 8]);
        assert_eq!(decode(&input).unwrap_err().code, Code::Malformed);
        assert_eq!(
            decode(&[FLOATS, 0xff, 0xff, 0xff, 0xff]).unwrap_err().code,
            Code::Malformed
        );
    }

    #[test]
    fn every_nan_encodes_identically() {
        let mut a = Vec::new();
        let mut b = Vec::new();
        encode(&Value::Float(f64::NAN), &mut a).unwrap();
        encode(&Value::Float(f64::from_bits(0x7ff8_0000_0000_0001)), &mut b).unwrap();
        assert_eq!(a, b);
    }

    #[test]
    fn a_tagged_nan_and_a_packed_nan_encode_to_the_same_bits() {
        let mut tagged = Vec::new();
        let mut packed = Vec::new();
        encode(
            &Value::Float(f64::from_bits(0x7ff8_0000_0000_0007)),
            &mut tagged,
        )
        .unwrap();
        encode(
            &Value::Floats(vec![f64::from_bits(0xfff8_0000_0000_0003)]),
            &mut packed,
        )
        .unwrap();
        assert_eq!(tagged[1..9], packed[5..13]);
    }

    #[test]
    fn rejects_truncated_trailing_and_unknown() {
        assert_eq!(decode(&[INT, 1, 2]).unwrap_err().code, Code::Malformed);
        assert_eq!(decode(&[NULL, NULL]).unwrap_err().code, Code::Malformed);
        assert_eq!(decode(&[99]).unwrap_err().code, Code::Malformed);
        assert_eq!(decode(&[]).unwrap_err().code, Code::Malformed);
    }

    #[test]
    fn a_huge_declared_count_does_not_allocate() {
        let input = [LIST, 0xff, 0xff, 0xff, 0xff];
        assert_eq!(decode(&input).unwrap_err().code, Code::Malformed);
        let input = [MAP, 0xff, 0xff, 0xff, 0xff];
        assert_eq!(decode(&input).unwrap_err().code, Code::Malformed);
    }

    #[test]
    fn rejects_excess_nesting_without_overflowing_the_stack() {
        let mut input = Vec::new();
        for _ in 0..10_000 {
            input.push(LIST);
            input.extend_from_slice(&1u32.to_le_bytes());
        }
        input.push(NULL);
        assert_eq!(decode(&input).unwrap_err().code, Code::Limit);
    }

    #[test]
    fn a_map_with_a_repeated_key_is_malformed() {
        let mut input = vec![MAP, 2, 0, 0, 0];
        for value in [1u8, 2u8] {
            input.extend_from_slice(&[1, 0, 0, 0, b'a', INT]);
            input.extend_from_slice(&(value as i64).to_le_bytes());
        }
        assert_eq!(decode(&input).unwrap_err().code, Code::Malformed);
    }

    #[test]
    fn a_float_count_above_the_remaining_bytes_over_eight_is_malformed_by_its_own_bound() {
        // 100 floats need 800 bytes, so 799 remaining bytes cannot hold them; a looser divisor would let the count through to fail later with another message.
        let mut input = vec![FLOATS];
        input.extend_from_slice(&100u32.to_le_bytes());
        input.resize(5 + 799, 0);
        assert_eq!(
            decode(&input).unwrap_err().message,
            "float count exceeds input"
        );
    }

    #[test]
    fn a_list_count_one_above_the_remaining_bytes_is_malformed_by_its_own_bound() {
        let mut input = vec![LIST];
        input.extend_from_slice(&10u32.to_le_bytes());
        input.resize(5 + 9, NULL);
        assert_eq!(
            decode(&input).unwrap_err().message,
            "list count exceeds input"
        );
    }

    #[test]
    fn a_map_count_above_the_remaining_bytes_over_five_is_malformed_by_its_own_bound() {
        // Each entry takes at least five bytes, so 1000 entries need 5000 and 4999 remaining bytes cannot hold them; a looser divisor would let the count through to fail later with another message.
        let mut input = vec![MAP];
        input.extend_from_slice(&1000u32.to_le_bytes());
        input.resize(5 + 4999, NULL);
        assert_eq!(
            decode(&input).unwrap_err().message,
            "map count exceeds input"
        );
    }

    #[test]
    fn a_list_count_above_the_remaining_bytes_is_malformed_before_the_value_limit_applies() {
        // The count is within the whole input and past the value limit, so comparing it with the whole input instead of what remains would answer Limit.
        let count = MAX_VALUES + 1;
        let mut input = vec![LIST];
        input.extend_from_slice(&(count as u32).to_le_bytes());
        input.resize(5 + count - 1, NULL);
        assert_eq!(decode(&input).unwrap_err().code, Code::Malformed);
    }

    #[test]
    fn a_list_of_many_small_elements_is_refused_before_it_is_decoded() {
        // One byte per element would decode into many times that in memory. The count is accepted by the input-length check, so only the value budget stops it.
        let count = MAX_VALUES + 1;
        let mut input = vec![LIST];
        input.extend_from_slice(&(count as u32).to_le_bytes());
        input.resize(5 + count, NULL);
        assert_eq!(decode(&input).unwrap_err().code, Code::Limit);
        let mut at_limit = vec![LIST];
        at_limit.extend_from_slice(&((MAX_VALUES - 1) as u32).to_le_bytes());
        at_limit.resize(5 + MAX_VALUES - 1, NULL);
        assert!(decode(&at_limit).is_ok());
    }

    #[test]
    fn nested_lists_with_large_declared_counts_stay_small() {
        // Every level declares nearly all of the remaining input as its count. Reserving from those counts at every level at once would need gigabytes from a few megabytes of input.
        let total: usize = 4 << 20;
        let mut input = Vec::new();
        for level in 0..=MAX_DEPTH + 1 {
            input.push(LIST);
            input.extend_from_slice(&((total - 5 * (level + 1)) as u32).to_le_bytes());
        }
        input.resize(total, 0);
        assert_eq!(decode(&input).unwrap_err().code, Code::Limit);
    }

    #[cfg(target_pointer_width = "64")]
    #[test]
    fn a_length_beyond_32_bits_is_an_error_not_a_truncation() {
        let mut out = Vec::new();
        assert!(put_len(u32::MAX as usize, &mut out).is_ok());
        let error = put_len(u32::MAX as usize + 1, &mut out).unwrap_err();
        assert_eq!(error.code, Code::Limit);
    }

    #[test]
    fn rejects_invalid_utf8() {
        let input = [STR, 1, 0, 0, 0, 0xff];
        assert_eq!(decode(&input).unwrap_err().code, Code::Malformed);
    }
}
