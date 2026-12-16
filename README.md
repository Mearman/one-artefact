# one-artefact

An architecture, a reference implementation and an evaluation for shipping one core to many language ecosystems (Python, Node, browsers and others) from one source and one schema, without a per-ecosystem rewrite and without loader code in the consumer.

The design is derived from requirements, not from any existing tool. Existing tools are prior art, and each is listed with the reason it was kept or rejected.

## Layout

- `docs/requirements.md`: what the architecture must achieve and how each requirement is evaluated.
- `docs/decisions/`: one record per architectural decision, each citing a measurement run in this repository or a primary source, and listing the alternatives rejected.
- `scripts/gate.sh`: the single command that decides whether the repository is in a releasable state.

## Status

The repository is built and evaluated in the open. A decision record is the source of truth for any claim made here, and a measurement is reported as a ratio to a same-machine baseline, never as wall-clock time.
