# Docs 2.0.0 retained attestation

The policy evaluator checks the exact signed receipt and original evidence.
The scoped protected-main workflow creates a retention bundle from independent
verification. It cannot publish packages, change tags or authorize release work.

## Retained provenance, not publication authorization

A separate future attestation verifier must verify the actual receipt bytes
with the repository's reviewed pinned CLI and a real cryptographic bundle.
This policy checks fresh verified certificate and statement output, not saved
verdict JSON. Two independently known original package hashes, sizes and
integrities must match the publicly verified retained receipt. The signed
predicate binds the exact first-attempt producer artifact ID and digest. The
signer trust tuple is distinct from the original product source and must name
the approved protected main workflow, caller, signer SHA and run. These
inputs cannot be inferred from the untrusted receipt. The policy grants no
authority to publish or promote. No signer needs an npm credential.

The signed adoption reader requires separate review. Neither the pending
version PR nor the archived signed inventory is modified by this increment.

## Review evidence for the published 2.0.0 pair

The [review record](./v2-docs-retained-review.json) pins the source commit and
tree from #2381, the first-attempt producer artifact, and the original
publisher report. An independent clean npm install of the two exact versions
matched the npm registry tarball bytes, the frozen size, SHA-256 and
integrity, and the package dependency declarations. The two runs are
[freeze #46571343031](https://github.com/farm-fe/farm/actions/runs/46571343031)
and [writer #46572581908](https://github.com/farm-fe/farm/actions/runs/46572581908).

The review record is not a signed receipt or a publication authorization.
The offline test checks that the observed pair yields a retain-only baseline
proposal. It does not authenticate the original artifact or npm by reading
JSON. No release path reads this review record. The original signed inventory
and the pending-source guards stay as they were.

The verification job of [Docs retained proof](../../.github/workflows/docs-retained-proof.yaml)
runs on a first-attempt protected-main push affecting its workflow or review
record. It verifies the exact original producer archive and independently
checks public bytes and a clean install. Its signing job receives only two
digest-bound files from that run, then attests the receipt without publishing
it to the registry. Only the trusted release reader may later accept the
bundle after verifying the signer identity, source, subject and artifact
bindings for Changesets comparison. Regenerate the
Core release PR against that verified comparison; do not merge the stale PR
with the two Docs 0.0.3 entries.
