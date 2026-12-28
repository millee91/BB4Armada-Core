# BB4Armada ArmadaOS tooling

The scripts here compile the open-source compatibility runtime and package source and runtime tools for Linux ARM64. They do not read user game files or compile user game code in CI. The public updater requires no personal GitHub token.

The main project checks stable upstream Android releases on a schedule. Its automatic build publishes a prerelease only after the locked build and separate ARM64 archive verification pass. Manual builds produce test artifacts only. Manual baseline builds use the pinned Core source revision; automatic builds resolve the current official stable Android release to an immutable commit. The orchestration source revision and container image digest are recorded with every build. The container archives the patched source and upstream dependency source trees; bundled RPM libraries are inventoried for license review.

Upstream Core states GPL-2.0-or-later for its code and GPL-3.0-or-later for the combined online build; retain both license texts and all original notices. Bloodframe's code retains its MIT notice. The external model is not bundled by this script. No proprietary game data, executable dumps, keys or generated AOT libraries belong in the package.

Stable runtime builds have been tested on the 12 GB Retroid Pocket 6 running ArmadaOS, including native 4:3 rendering and Vela detection. The Nova-targeted 4:3 display profile is implemented; Nova and 16:10 device testing remain pending. Third-party online transport and the complete dependency redistribution inventory remain subject to release review.

## RP6 build and release checks

The ARM64 base image is pinned by digest in `ci-build.sh`. Its FFmpeg ABI matches the RP6 observed with libavformat 62, libavcodec 62, libavutil 60, libswresample 6 and libswscale 9. The build compares the complete installed RPM name/version inventory to `rp6-build-rpms.lock` after installing build dependencies. Repository drift fails the build; update the lock only after reviewing the new environment.

The main workflow checks the finished archive in a fresh, read-only ARM64 container using the same base image without build packages. `verify-runtime.py` runs ldd on every packaged ARM64 ELF, including libraries loaded at runtime, and rejects missing dependencies. This checks loader compatibility, not gameplay, the GPU driver or external Vela components. Those still require a device test.

For upstream builds, `BB_UPSTREAM_TAG` and `BB_UPSTREAM_SHA` identify the resolved official Android release. The archive records both. A prerelease is published only after the build and separate verification succeed.
