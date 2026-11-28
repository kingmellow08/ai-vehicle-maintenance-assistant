# 0015 — Build the ARM64 agent image without QEMU emulation

- Status: Accepted (2026-11-26)

## Context
AgentCore Runtime requires a **linux/arm64** container. The dev machine is x86_64 with no binfmt/QEMU handler, and installing one needs a privileged container or root.

## Decision
A two-stage Dockerfile (`application/Dockerfile`):
1. **`deps` stage on `$BUILDPLATFORM`** (native amd64) runs `pip install --target /deps --only-binary=:all: --platform manylinux2014_aarch64 --platform manylinux_2_28_aarch64 --implementation cp --python-version 3.13`. This *downloads* prebuilt aarch64 wheels and never executes ARM code.
2. **Final `linux/arm64` stage** contains only `COPY`, `ENV`, `USER`, `CMD`, with **no `RUN`**, so buildx never needs to execute an arm64 binary. A non-root user is set with a numeric `USER 10001:10001` instead of `RUN useradd`.

Verified 2026-11-26: image `arch=arm64`; all 12 native libraries are `ARM aarch64` (`file`), 0 x86-64. The **same Dockerfile built for amd64** passed a local contract test (`/ping` Healthy, validation error on a bad payload, real KB-grounded answer, session header propagated, uid 10001).

## Alternatives
- QEMU/binfmt (`tonistiigi/binfmt`): needs a privileged container, and builds are slower.
- CodeBuild ARM build: another service and pipeline to maintain.
- AgentCore `code_configuration` (S3 zip): no container, but the brief asks for ECR, and the same cross-platform wheel problem remains.

## Consequences
- Every dependency must ship a manylinux aarch64 **wheel** (`--only-binary=:all:` fails fast if one doesn't). That's true for the current set; keep heavy native or sdist-only packages out of the runtime image.
- The arm64 image can't be *run* locally without emulation; correctness comes from the amd64 twin built from the same Dockerfile, plus the ELF architecture check.
