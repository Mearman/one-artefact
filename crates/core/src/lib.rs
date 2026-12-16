//! The reference core of the architecture: the value model, the wire codec and the operations.
//!
//! Every backend (the native module for each host and the wasm module) reaches this code through [`handle`], which maps a request frame to a response frame. The wire format is defined in `docs/wire-format.md`; the operations are described by `schema/api.json`, which is also embedded here as [`SCHEMA`].

pub mod ops;
pub mod wire;

/// The interface description that every facade is generated from.
pub const SCHEMA: &str = include_str!("../../../schema/api.json");

/// A value that can cross the boundary.
#[derive(Debug, Clone, PartialEq)]
pub enum Value {
    Null,
    Bool(bool),
    Int(i64),
    Float(f64),
    Str(String),
    Bytes(Vec<u8>),
    List(Vec<Value>),
    /// A packed array of floats: the wire form of a `list<f64>` argument, which lets a host hand over a whole numeric array without per-element framing.
    Floats(Vec<f64>),
    /// A map keeps its entries in insertion order so that encoding is deterministic.
    Map(Vec<(String, Value)>),
}

/// The error codes of the schema. The numeric values are part of the wire contract.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[repr(u32)]
pub enum Code {
    Malformed = 1,
    UnknownOperation = 2,
    BadArguments = 3,
    Domain = 4,
    Limit = 5,
}

/// An operation failure: a schema code and a human-readable message.
#[derive(Debug, Clone, PartialEq)]
pub struct Error {
    pub code: Code,
    pub message: String,
}

impl Error {
    pub fn new(code: Code, message: impl Into<String>) -> Self {
        Self {
            code,
            message: message.into(),
        }
    }
}

/// Handles one request.
///
/// `input` is an encoded list of arguments. The response is a status byte followed by an encoded value: status `0` carries the result, status `1` carries a two-element list of the error code and message. This function never panics on any input; where the target unwinds (the native module), a panic inside an operation is converted to a `Domain` error so that the host process is not taken down. A target that aborts on panic (wasm) cannot do that, so every operation and the decoder must return an error instead of panicking and must not reserve memory from untrusted counts.
pub fn handle(op: u32, input: &[u8]) -> Vec<u8> {
    let outcome = std::panic::catch_unwind(|| run(op, input));
    let result = match outcome {
        Ok(result) => result,
        Err(_) => Err(Error::new(Code::Domain, "internal failure")),
    };
    // An error response is small, so only a success can fail to encode, and then it becomes an error response.
    let encoded = result.and_then(|value| {
        let mut out = vec![0];
        wire::encode(&value, &mut out)?;
        Ok(out)
    });
    encoded.unwrap_or_else(|error| {
        let mut out = vec![1];
        let value = Value::List(vec![
            Value::Int(error.code as i64),
            Value::Str(error.message),
        ]);
        wire::encode(&value, &mut out).expect("an error response is short enough to encode");
        out
    })
}

fn run(op: u32, input: &[u8]) -> Result<Value, Error> {
    let args = match wire::decode(input)? {
        Value::List(args) => args,
        _ => return Err(Error::new(Code::BadArguments, "arguments must be a list")),
    };
    ops::call(op, args)
}
