// Compiled by the gate against the generated declarations, so a declaration that does not type-check, or that hides a type the others rely on, fails the gate.
import * as node from '../dist/node/oa/index';
import * as web from '../dist/web/oa/index.mjs';

const bytes: Uint8Array = new Uint8Array(8);
const loaded: Promise<void> = web.load(bytes);
const sum: bigint = node.add(2n, 3n);
const joined: string = node.concat(['a', 'b']);
const total: number = node.sum_f64([1, 2]);
const failure: Error = new node.OaError(1, 'x');

export { loaded, sum, joined, total, failure };
