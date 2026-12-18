# BB4Armada ArmadaOS tooling

The scripts here compile the open-source compatibility runtime and package source and runtime tools for Linux ARM64. They do not read user game files or compile user game code in CI. The public updater requires no personal GitHub token.

The workflow in the main project is manual and produces candidate test artifacts only. The runtime baseline is the public fork's pinned android-2.4.2 commit. The orchestration source revision and container image digest are recorded with every build. The container archives the patched source and upstream dependency source trees; bundled RPM libraries are inventoried for license review.

Upstream Core states GPL-2.0-or-later for its code and GPL-3.0-or-later for the combined online build; retain both license texts and all original notices. Bloodframe's code retains its MIT notice. The external model is not bundled by this script. No proprietary game data, executable dumps, keys or generated AOT libraries belong in the package.

The public build has not yet been validated on an ArmadaOS console. Third-party online transport and the complete dependency redistribution inventory remain subject to release review.
