//! The operations. Identifiers and signatures are defined by `schema/api.json`.

use crate::{Code, Error, Value};

/// Dispatches an operation by identifier.
pub fn call(op: u32, args: Vec<Value>) -> Result<Value, Error> {
    match op {
        0 => add(args),
        1 => sum_f64(args),
        2 => concat(args),
        3 => checksum(args),
        4 => echo(args),
        5 => divide(args),
        _ => Err(Error::new(
            Code::UnknownOperation,
            format!("unknown operation {op}"),
        )),
    }
}

fn bad(message: &str) -> Error {
    Error::new(Code::BadArguments, message)
}

fn one(args: Vec<Value>) -> Result<Value, Error> {
    let mut args = args;
    if args.len() != 1 {
        return Err(bad("expected 1 argument"));
    }
    Ok(args.remove(0))
}

fn two_ints(args: Vec<Value>) -> Result<(i64, i64), Error> {
    match args.as_slice() {
        [Value::Int(a), Value::Int(b)] => Ok((*a, *b)),
        [_, _] => Err(bad("expected two integers")),
        _ => Err(bad("expected 2 arguments")),
    }
}

fn add(args: Vec<Value>) -> Result<Value, Error> {
    let (a, b) = two_ints(args)?;
    a.checked_add(b)
        .map(Value::Int)
        .ok_or_else(|| Error::new(Code::Domain, "integer overflow"))
}

fn divide(args: Vec<Value>) -> Result<Value, Error> {
    let (a, b) = two_ints(args)?;
    if b == 0 {
        return Err(Error::new(Code::Domain, "division by zero"));
    }
    a.checked_div(b)
        .map(Value::Int)
        .ok_or_else(|| Error::new(Code::Domain, "integer overflow"))
}

fn sum_f64(args: Vec<Value>) -> Result<Value, Error> {
    // Both forms add from positive zero in order, so the packed and unpacked results are bit-identical.
    match one(args)? {
        Value::Floats(values) => Ok(Value::Float(values.iter().fold(0.0, |total, x| total + x))),
        Value::List(items) => {
            let mut total = 0.0f64;
            for item in items {
                let Value::Float(x) = item else {
                    return Err(bad("expected a list of floats"));
                };
                total += x;
            }
            Ok(Value::Float(total))
        }
        _ => Err(bad("expected a list")),
    }
}

fn concat(args: Vec<Value>) -> Result<Value, Error> {
    // A packed list of floats is the same list as a tagged one, answered without expanding it: an empty one joins to the empty string and any other holds no strings.
    let items = match one(args)? {
        Value::List(items) => items,
        Value::Floats(values) if values.is_empty() => return Ok(Value::Str(String::new())),
        Value::Floats(_) => return Err(bad("expected a list of strings")),
        _ => return Err(bad("expected a list")),
    };
    let mut joined = String::new();
    for item in items {
        let Value::Str(s) = item else {
            return Err(bad("expected a list of strings"));
        };
        joined.push_str(&s);
    }
    Ok(Value::Str(joined))
}

fn checksum(args: Vec<Value>) -> Result<Value, Error> {
    let Value::Bytes(data) = one(args)? else {
        return Err(bad("expected bytes"));
    };
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    for byte in data {
        hash ^= u64::from(byte);
        hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
    }
    Ok(Value::Int(hash as i64))
}

fn echo(args: Vec<Value>) -> Result<Value, Error> {
    one(args)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn add_reports_overflow_as_domain() {
        let error = call(0, vec![Value::Int(i64::MAX), Value::Int(1)]).unwrap_err();
        assert_eq!(error.code, Code::Domain);
    }

    #[test]
    fn divide_rejects_zero_and_min_over_minus_one() {
        let zero_over_zero = call(5, vec![Value::Int(0), Value::Int(0)]).unwrap_err();
        assert_eq!(zero_over_zero.code, Code::Domain);
        assert!(
            zero_over_zero.message.contains("zero"),
            "{}",
            zero_over_zero.message
        );
        assert_eq!(
            call(5, vec![Value::Int(1), Value::Int(0)])
                .unwrap_err()
                .code,
            Code::Domain
        );
        assert_eq!(
            call(5, vec![Value::Int(i64::MIN), Value::Int(-1)])
                .unwrap_err()
                .code,
            Code::Domain
        );
        assert_eq!(
            call(5, vec![Value::Int(-7), Value::Int(2)]).unwrap(),
            Value::Int(-3)
        );
    }

    #[test]
    fn checksum_matches_the_fnv1a_reference_vector() {
        // FNV-1a 64 of "a" is af63dc4c8601ec8c.
        let hash = call(3, vec![Value::Bytes(b"a".to_vec())]).unwrap();
        assert_eq!(hash, Value::Int(0xaf63_dc4c_8601_ec8cu64 as i64));
    }

    #[test]
    fn a_tagged_list_sums_as_a_packed_one_does() {
        // Both forms add from positive zero, so an empty list and a list of negative zeros give +0.0 in each, and a list that is not of floats is BadArguments, not Domain.
        let bits = |value: Value| match value {
            Value::Float(x) => x.to_bits(),
            other => panic!("expected a float, got {other:?}"),
        };
        for (tagged, packed) in [
            (vec![], vec![]),
            (vec![Value::Float(-0.0)], vec![-0.0]),
            (vec![Value::Float(1.5), Value::Float(-2.5)], vec![1.5, -2.5]),
        ] {
            let from_tagged = bits(call(1, vec![Value::List(tagged)]).unwrap());
            let from_packed = bits(call(1, vec![Value::Floats(packed)]).unwrap());
            assert_eq!(from_tagged, from_packed);
        }
        assert_eq!(
            bits(call(1, vec![Value::List(vec![])]).unwrap()),
            0.0f64.to_bits()
        );
        assert_eq!(
            call(1, vec![Value::List(vec![Value::Int(1)])])
                .unwrap_err()
                .code,
            Code::BadArguments
        );
    }

    #[test]
    fn division_by_zero_is_named_as_such() {
        assert_eq!(
            call(5, vec![Value::Int(1), Value::Int(0)])
                .unwrap_err()
                .message,
            "division by zero"
        );
    }

    #[test]
    fn unknown_operation_and_wrong_arity_are_distinct_errors() {
        assert_eq!(call(99, vec![]).unwrap_err().code, Code::UnknownOperation);
        assert_eq!(
            call(0, vec![Value::Int(1)]).unwrap_err().code,
            Code::BadArguments
        );
        assert_eq!(
            call(0, vec![Value::Int(1), Value::Float(1.0)])
                .unwrap_err()
                .code,
            Code::BadArguments
        );
    }
}
