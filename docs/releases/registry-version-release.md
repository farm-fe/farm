# Fixed-main registry-version release

Implementation under local validation; not yet pushed or deployed.

## Trigger and selection

The npm and Cargo source workflows accept a normal push of a fixed SHA to main.
The source gate binds the event SHA, checkout tree and workflow SHA/ref to that
same repository main commit. A PR number, title, branch name or historical PR
head is not publication authorization. Squash commits are ordinary fixed sources.

Pending Changesets (or prerelease state) defer publication. The existing
Changesets Action prepares its version PR without publication credentials. Once
that PR merges, the new main event evaluates the updated versions. The absence
of Changesets is readiness to query registries, not proof that publication is
needed.

For each complete-family package, query its exact name/version. Only an explicit
registry 404 means absent. Authentication, rate limits, timeouts, malformed
metadata, redirects, identity mismatches and checksum failures abort selection.
Already published versions retain their verified public archive identity and
are not uploaded again. npm internal runtime, optional and peer dependency
ranges must accept the selected complete-family versions; published packages use
their registry declarations for this check. Unsupported range syntax fails
closed. Candidate consumer installation remains mandatory.

npm uses the complete source-validated candidate inventory, including every
supported native payload (currently 51 primary packages and 246 payloads). The
existing independently maintained `@farmfe/js-plugin-copy` exclusion is unchanged. Cargo derives its SDK family and current versions
from the fixed Cargo dependency graph (currently the 28-crate SDK closure),
independently of old npm candidate metadata. Cargo source publication remains a separate chain; it neither waits
for npm native outputs nor requires a new npm version PR when no Changesets are
pending.

## Pending Docs 2.0.0 source version

A reviewed pending descriptor reconciles only the live Docs/default theme
source versions. Historical plans, digests and official receipts stay
unchanged. The current version-presence lane projects those versions from the
same committed files during selection, freeze and independent verification.
Its existing two-package bootstrap guard rejects Docs uploads and tag writes
while incomplete and lets unrelated packages continue through their existing
per-package gates. Release-level completion still requires the full family;
neither a missing package nor an unconfirmed tag is recorded as successful.

Legacy and full-source writers do not have that paired guard and cannot use
the pending descriptor. Changesets signing still needs an independently
reviewed retained baseline for the exact pair. The independent Cargo chain
is unchanged. This mechanism does not publish the Docs pair or change tags.

## Refreshing source evidence in feature PRs

After reviewing Cargo version changes, updating exact consumer pins and
regenerating the workspace lock with Cargo, run
`node scripts/refresh-v2-source-inventory.mjs`. It uses the pinned Cargo package
oracle and the official Changesets release plan. It rejects changed Rust source
at the same or an older version, rejects release-family expansion, and requires
pending version changes for every affected native npm owner. Fixture-only and
workspace-lock changes refresh package-input evidence without inventing source
version changes. It does not consume Changesets, change npm versions or payloads,
refresh frozen preparation receipts, or authorize publication.

The MF integration changes CSS, lazy-compilation and runtime Rust source already
published as 2.2.0, so those crates and their compiler consumer advance to 2.2.1.
Core's Rust version and ABI remain unchanged. Core, React, Sass, Tailwind CSS, Vue,
Vue JSX and Worker native npm owners have pending patch Changesets, including
path-only compiler consumers whose own source digest is unchanged. Official
Changesets preparation must later generate their versions and platform payload
versions before publication. The MF packages remain private and
outside the formal npm and Cargo release families.

## Build versus upload

Missing exact npm versions form the upload set. The shared npm/Cargo/custom
repository graph computes its preparation dependency closure. Dependencies may
need building even when their own versions are already published; they must not
be packed as new publication candidates. Selected products build from the fixed
source using the formal recipe. No historical binary or PR artifact replaces
that source build. Ordinary Cargo dependency caches remain permitted.

Changesets performs version changes before this stage. Registry selection never
invents another version bump. Code diff remains applicable to CI tests and
artifact compatibility, not the upload decision. With no missing versions the
release is a no-op; without any successful publication baseline, missing versions
can still form a complete first release.

Cargo packages selected missing crates in dependency order using normal locked,
offline `cargo package` verification. Published prerequisites are fetched as
source dependencies and their exact archive checksums are retained. No
`--no-verify` exemption is introduced.

## Locking and recovery

The existing concurrency groups serialize each chain independently: npm uses
`farm-independent-release`, while Cargo uses `farm-stable-release`. Cargo does not
wait for npm native builds. npm also retains its durable publication lock/fence
and compare-and-swap state pointer. The pointer is a concurrency condition, not a requirement for historical
PR provenance or a successful binary baseline. Under the lock, revalidate retained
registry versions and the frozen plan; preflight every selected version for
absence or exact matching frozen bytes before the first upload.

A transaction freezes its original selected set and archives. Rerunning the
publisher job is read-only with respect to npm: it preserves the producer identity
but rejects uploads, because an earlier submission could still be processing.
Manual dispatch is also verification-only.

After a partial publication, keep every attempt's per-package result and check the
exact versions on the public registry. Treat a version as eligible for a new
release only when its exact registry lookup returns 404 and the history check
finds no possible earlier submission. An explicit, recorded authentication
rejection is different from a timeout or unknown outcome; fix the authorization
first. Do not waive a history failure or retry an unresolved submission.

A new trusted main push evaluates the fixed source and builds only the selected
missing versions and their preparation dependencies. It retains existing public
versions without re-uploading them. The full-family checkpoint labels those
retained versions as registry evidence, without attributing them to the new
producer.

For the old #2330 squash failure, first establish that the source gate failed
before any freeze/upload. A later main commit containing this control fix may
produce a new transaction from its own actual source SHA. It must not label that
build as the old squash SHA. If an old transaction already froze or published,
recover its original bytes and identity; do not replace them with a new build.

## Local acceptance and operational limits

Tests cover exact-version deltas, missing baseline, published dependencies,
registry errors, changed state pointers, frozen partial selections, source/tree
mismatches, squash without PR history, pending Changesets, and Cargo version
updates with stale npm candidate metadata. Existing archive/fence/restore tests
remain required. New tests run in the CI release-contract job.

Mac workflow commands are exported from the current YAML and executed in the
isolated cows worktree. Windows/Linux and actual GitHub security/artifact behavior
are not established by that local execution. Registry publication, tags, Releases
and dispatches are not exercised locally; publication tests use isolated fixtures.
A branch push is for CI only. Merging these workflows into main can publish missing
versions and requires separate user action and working existing registry secrets.
