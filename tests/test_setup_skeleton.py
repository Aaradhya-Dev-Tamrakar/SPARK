"""Tests for the SPARK setup skeleton: CLI entrypoint, portal builder, and workflows."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from gateway import cli
from scripts.build_site import DESIGN_ASSETS, build_site, validate_zero_cdn

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_cli_status_runs_cleanly(capsys: pytest.CaptureFixture[str]) -> None:
    """`spark status` reports version and module tiers without failing."""
    exit_code = cli.main(["status"])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "SPARK v" in captured.out
    assert "numpy" in captured.out
    assert "tensorflow" in captured.out


def test_cli_dispatches_gateway_and_server_help(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`spark gateway --help` and `spark server --help` delegate to subcommands."""
    with pytest.raises(SystemExit) as gateway_exc:
        cli.main(["gateway", "--help"])
    assert gateway_exc.value.code == 0
    assert "SPARK Gateway Incident Ingestion Service" in capsys.readouterr().out

    with pytest.raises(SystemExit) as server_exc:
        cli.main(["server", "--help"])
    assert server_exc.value.code == 0
    assert "SPARK Gateway REST API" in capsys.readouterr().out


def test_build_site_bundles_required_files_and_validates_zero_cdn(tmp_path: Path) -> None:
    """`build_site` copies portal assets, writes `.nojekyll`, and passes zero-CDN checks."""
    out_dir = build_site(tmp_path / "site_out")

    assert (out_dir / "index.html").is_file()
    assert (out_dir / "install.ps1").is_file()
    assert (out_dir / "install.sh").is_file()
    assert (out_dir / ".nojekyll").is_file()

    html_text = (out_dir / "index.html").read_text(encoding="utf-8")
    assert "AaradhyaDT/SPARK" in html_text
    assert "SPARK_MODE" in html_text
    pages_yml = (REPO_ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    for asset in DESIGN_ASSETS:
        assert (out_dir / "assets" / asset.name).is_file()
        assert f"./assets/{asset.name}" in html_text
        # An image change must redeploy the portal.
        assert asset.relative_to(REPO_ROOT).as_posix() in pages_yml
    # And the other way round: every image the page points at must be in the bundle.
    for name in re.findall(r'(?:src|href)="\./assets/([^"]+)"', html_text):
        assert (out_dir / "assets" / name).is_file(), name
    assert "button, input, select, textarea { font-family: inherit; }" in html_text
    assert "BiasAperture" not in html_text


def test_validate_zero_cdn_rejects_external_script(tmp_path: Path) -> None:
    """`validate_zero_cdn` rejects external script tags."""
    bad_html = tmp_path / "bad.html"
    bad_html.write_text('<script src="https://example.com/app.js"></script>', encoding="utf-8")

    with pytest.raises(ValueError, match="Forbidden external CDN reference"):
        validate_zero_cdn(bad_html)


def test_workflows_pin_actions_by_40_hex_sha() -> None:
    """All GitHub Actions `uses:` references in `.github/workflows` must be 40-hex SHA-pinned."""
    uses_re = re.compile(r"uses:\s*[^@\s]+@([0-9a-f]{40})\b")
    for wf in (REPO_ROOT / ".github" / "workflows").glob("*.yml"):
        lines = wf.read_text(encoding="utf-8").splitlines()
        uses_lines = [line for line in lines if "uses:" in line]
        assert uses_lines, f"No uses: lines found in {wf}"
        for line in uses_lines:
            assert uses_re.search(line), f"Unpinned action in {wf.name}: {line.strip()}"


def test_wrapper_script_line_endings() -> None:
    """Windows batch wrappers use CRLF and POSIX shell scripts use LF."""
    for bat_name in ("make.bat", "install.bat"):
        raw = (REPO_ROOT / bat_name).read_bytes()
        assert b"\r\n" in raw, f"{bat_name} must use CRLF line endings for cmd.exe"
        assert b"\n" not in raw.replace(b"\r\n", b""), f"{bat_name} contains bare LF"

    for sh_rel in ("install.sh", "docs/site/install.sh"):
        raw = (REPO_ROOT / sh_rel).read_bytes()
        assert b"\r\n" not in raw, f"{sh_rel} must use LF line endings"
