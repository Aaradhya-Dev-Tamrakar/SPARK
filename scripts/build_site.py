#!/usr/bin/env python3
"""Build the static GitHub Pages portal bundle for SPARK."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SITE_SRC = REPO_ROOT / "docs" / "site"
DESIGN_SHEET_SRC = (
    REPO_ROOT / "dev_logs" / "design-assets" / "enclosure_shared_core_arm_waist_adapters.png"
)
DEFAULT_OUT = REPO_ROOT / "dist" / "site"

REQUIRED_SITE_FILES = ("index.html", "install.ps1", "install.sh")

FORBIDDEN_CDN_TOKENS = (
    "https://fonts.googleapis.com",
    "http://fonts.googleapis.com",
    "<script src=",
    '<link rel="stylesheet" href="http',
    '<img src="http',
    "@import url(http",
    "@import url('http",
    '@import url("http',
)


def validate_zero_cdn(html_path: Path) -> None:
    """Assert that a built HTML file loads zero external scripts, stylesheets, or fonts."""
    content = html_path.read_text(encoding="utf-8")
    lower = content.lower()
    for token in FORBIDDEN_CDN_TOKENS:
        if token in lower:
            raise ValueError(f"Forbidden external CDN reference {token!r} found in {html_path}")


def build_site(output_dir: Path | None = None) -> Path:
    """Assemble the static GitHub Pages bundle and validate zero-CDN compliance."""
    target = (output_dir or DEFAULT_OUT).resolve()
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)

    for filename in REQUIRED_SITE_FILES:
        src_file = SITE_SRC / filename
        if not src_file.is_file():
            raise FileNotFoundError(f"Required portal asset missing: {src_file}")
        shutil.copy2(src_file, target / filename)

    if not DESIGN_SHEET_SRC.is_file():
        raise FileNotFoundError(f"Required design sheet missing: {DESIGN_SHEET_SRC}")
    assets_dir = target / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(DESIGN_SHEET_SRC, assets_dir / DESIGN_SHEET_SRC.name)

    # Disable Jekyll processing so .ps1/.sh/dot-assets serve verbatim on GitHub Pages.
    (target / ".nojekyll").write_text("", encoding="utf-8")

    validate_zero_cdn(target / "index.html")
    return target


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for building the SPARK static GitHub Pages bundle."""
    parser = argparse.ArgumentParser(
        description="Build SPARK static GitHub Pages portal & installer bundle."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUT,
        help="Destination directory for built static site (default: dist/site).",
    )
    args = parser.parse_args(argv)
    out = build_site(args.output)
    print(f"Built SPARK web portal at: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
