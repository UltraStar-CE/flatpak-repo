# USCE Flatpak repository

[Install and update USCE](https://ultrastar-ce.github.io/flatpak/).

This repository publishes signed Flatpak updates to GitHub Pages. It takes both
architectures from the latest stable USCE release that supplies them and
verifies each against the release's `SHA256SUMS`. Prereleases are excluded. The
same remote serves x86-64 and ARM64, and the Flatpak client picks the architecture.

The workflow checks for releases hourly and can be dispatched manually. It
updates the remote as a single Pages deployment. Only the latest complete
release is hosted here. GitHub Releases retains the standalone bundles.

The signing job uses a dedicated OpenPGP key in `FLATPAK_SIGNING_KEY` and its full
public fingerprint in `FLATPAK_SIGNING_FINGERPRINT`. Keep the signing key backed
up separately. A key change requires a migration for existing installations.
