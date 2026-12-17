// Compiled by the gate against the generated declarations, so a declaration that does not type-check, that hides a type the others rely on, or that declares a parameter or result as another type than the schema does, fails the gate. Every operation is called with the types the schema gives it, and a call with another type must be an error.
import * as node from '../dist/node/oa/index';
import * as web from '../dist/web/oa/index.mjs';

const bytes: Uint8Array = new Uint8Array(8);
const loaded: Promise<void> = web.load(bytes);
const sum: bigint = node.add(2n, 3n);
const joined: string = node.concat(['a', 'b']);
const total: number = node.sum_f64([1, 2]);
const hash: bigint = node.checksum(bytes);
const echoed: node.Value = node.echo(new Map([['any', 'thing']]));
const quotient: bigint = node.divide(7n, 2n);
const failure: Error = new node.OaError(1, 'x');
const code: number = failure instanceof node.OaError ? failure.code : 0;
const viaWeb: bigint = web.add(1n, 1n);
const which: 'native' | 'wasm' = node.backend;
const names: { [code: number]: string } = node.errorNames;
const raw: Uint8Array = node.rawCall(4, bytes);
const decoded: unknown = node.decodeResponse(raw);
const rawViaWeb: Uint8Array = web.rawCall(4, bytes);

// @ts-expect-error a request is bytes, not a string
node.rawCall(4, 'text');
// @ts-expect-error an identifier is a number
web.rawCall('4', bytes);
// @ts-expect-error a number is not a bigint
node.add(1, 2n);
// @ts-expect-error a string is not a list of strings
node.concat('ab');
// @ts-expect-error a bigint is not a number
node.sum_f64([1n]);
// @ts-expect-error an ArrayBuffer is not a Uint8Array
node.checksum(new ArrayBuffer(1));
// @ts-expect-error a plain object is not a wire value
node.echo({ any: 'thing' });
// @ts-expect-error a bigint is not a string
const notAString: string = node.add(1n, 2n);
// @ts-expect-error a string is not a bigint
const notABigint: bigint = node.concat(['a']);

export { loaded, sum, joined, total, hash, echoed, quotient, failure, code, viaWeb, notAString, notABigint };
