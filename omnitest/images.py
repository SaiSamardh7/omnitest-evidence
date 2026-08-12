"""Runtime images, pinned by manifest digest.

A tool that reports on someone else's supply chain cannot float its own. A
mutable tag means two runs a week apart can execute different code and report
different findings with no record of why, and it hands anyone who can push to
the tag a way into the sandbox. The digest is what `docker run` actually
resolves; the version prefix is there so a human can read the pin.

Bumping a pin is a reviewed commit, never automatic: read the tool's release
notes, resolve the new digest (`docker buildx imagetools inspect <image>:<tag>`),
edit this file.

Scanner caveat: pinning fixes the scanner *binary*, not its rule or
vulnerability database. Semgrep and Trivy fetch those at run time, so under
`--network none` they scan with whatever shipped inside the image. Digest pins
therefore make scanner staleness legible rather than removing it — bump the
scanner pins on a schedule, and prefer `--network bridge` when a current
database matters more than network isolation.

Digests resolved 2026-08-12 against Docker Hub and mcr.microsoft.com.
"""

from __future__ import annotations

IMAGES = {
    "python": "python:3.12-slim@sha256:229a2c5bfa27522db7815ea81f9bed70af17ccb9de9fc7ad142b1877b5830d36",
    "node": "node:22-bookworm-slim@sha256:d649c27dae7ba0137b3cef5dd75baa422c08dc3d9e3fc0c23dfb172dc3cc6436",
    "go": "golang:1.24@sha256:d2d2bc1c84f7e60d7d2438a3836ae7d0c847f4888464e7ec9ba3a1339a1ee804",
    "rust": "rust:1.85@sha256:e51d0265072d2d9d5d320f6a44dde6b9ef13653b035098febd68cce8fa7c0bc4",
    "maven": "maven:3.9-eclipse-temurin-21@sha256:c07f7ccfb8ca6c9fa29ee523f00afa7d2ca6132c92f8652c4aebb5ee3491f502",
    "gradle": "gradle:8-jdk21@sha256:b03fcc25d5be98dd0738d4e095804fad2365fb9ad9e50fa10492dcfcf413c750",
    "semgrep": "semgrep/semgrep:1.171.0@sha256:bdf7013b2c3634a487671158da77c554f531742326b543a9464d2adf6c433ac8",
    "trivy": "aquasec/trivy:0.73.0@sha256:7cced7cae583819fc7806d4cbc0dbbc7cad18b99f7d3e235192e6da8c091045c",
    "schemathesis": "schemathesis/schemathesis:4.24.3@sha256:dd1ebf7519958c34c276a65c20f9f2f808dbefb06c86163eb284ff5674c6a9f3",
    "playwright": "mcr.microsoft.com/playwright:v1.62.1-noble@sha256:dcc5531e97840b9b5e794f2814476b21571c5124a3fca2267d73041f56e7580e",
}


def unpinned(images: list[str | None]) -> list[str]:
    """References a run cannot reproduce, for the report's evidence record.

    Owner-supplied `runtime_image` values in .omnitest.json are not under this
    project's control, so the report states which ones floated rather than
    refusing to run them.
    """
    return sorted({str(image) for image in images if image and "@sha256:" not in str(image)})
