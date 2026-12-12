from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

import pytest

import leika._client_autobuild as autobuild

# The test session replaces this to skip building; these tests use the real one.
ensure_client_is_built = autobuild.ensure_client_is_built


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    client = tmp_path / "client"
    (client / "src").mkdir(parents=True)
    (client / "src/app.ts").write_text("export const value = 1;\n")
    (client / "package-lock.json").write_text("{}")
    build = client / "build"
    monkeypatch.setattr(autobuild, "client_dir", client)
    monkeypatch.setattr(autobuild, "build_dir", build)
    monkeypatch.setattr(autobuild, "_source_stamp", build / ".leika-sources")
    monkeypatch.setattr(autobuild, "_install_stamp", client / "node_modules/.leika-install")
    monkeypatch.setattr(autobuild, "_lock_path", build / ".leika-build.lock")
    monkeypatch.setattr(autobuild.shutil, "which", lambda name: f"/bin/{name}")
    return client


@pytest.fixture
def npm(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Record npm invocations; a build writes every output into its --outDir,
    naming its worker by the call's number where Vite names it by its content."""
    calls: list[list[str]] = []

    def run(command: list[str], *, cwd: Path, check: bool) -> None:
        calls.append(command[1:])
        if command[1] == "ci":
            (cwd / "node_modules").mkdir(exist_ok=True)
        else:
            out_dir = Path(command[command.index("--outDir") + 1])
            (out_dir / "assets").mkdir()
            (out_dir / f"assets/worker-{len(calls)}.js").write_text("built worker")
            for name in ("index.html", "THIRD_PARTY_NOTICES.txt"):
                (out_dir / name).write_text(f"built {name}")

    monkeypatch.setattr(autobuild.subprocess, "run", run)
    return calls


def test_build_installs_only_when_the_lockfile_changes(client: Path, npm: list) -> None:
    autobuild.build_client()
    assert npm == [["ci"], ["run", "build", "--", "--outDir", npm[1][-1]]]
    assert autobuild.is_current()
    assert {path.name for path in (client / "build").iterdir()} == {
        ".leika-build.lock",
        ".leika-sources",
        *autobuild.BUILD_OUTPUTS,
    }

    autobuild.build_client()
    assert len(npm) == 2

    (client / "src/app.ts").write_text("export const value = 2;\n")
    assert not autobuild.is_current()
    autobuild.build_client()
    assert [call[0] for call in npm] == ["ci", "run", "run"]
    # The new page's worker replaces the old one.
    assert [path.name for path in (client / "build/assets").iterdir()] == ["worker-3.js"]

    (client / "package-lock.json").write_text('{"lockfileVersion": 3}')
    autobuild.build_client()
    assert [call[0] for call in npm] == ["ci", "run", "run", "ci", "run"]


def test_a_check_reads_the_sources_only_once_their_stats_change(
    client: Path, npm: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    settled = time.time() - 60
    source = client / "src/app.ts"
    for path in (source, client / "package-lock.json"):
        os.utime(path, (settled, settled))
    autobuild.build_client()
    hashed: list[int] = []
    source_hash = autobuild._source_hash
    monkeypatch.setattr(
        autobuild, "_source_hash", lambda sources: hashed.append(1) or source_hash(sources)
    )
    assert autobuild.is_current() and autobuild.is_current()
    assert hashed == []

    # A new modification time sends the next check to the content, once.
    os.utime(source, (settled + 1, settled + 1))
    assert autobuild.is_current() and autobuild.is_current()
    assert len(hashed) == 1
    # An edit just made is read on every check, as its time may not change.
    source.write_text("export const value = 2;\n")
    assert not autobuild.is_current() and not autobuild.is_current()
    assert len(hashed) == 3


@pytest.mark.parametrize("output", ["index.html", "assets"])
def test_missing_output_is_rebuilt(client: Path, npm: list, output: str) -> None:
    autobuild.build_client()
    path = client / "build" / output
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()
    assert not autobuild.is_current()
    ensure_client_is_built()
    assert (client / "build" / output).exists()


def test_failed_build_keeps_the_previous_outputs_and_stamp(
    client: Path, npm: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    autobuild.build_client()
    stamp = (client / "build/.leika-sources").read_text()
    (client / "src/app.ts").write_text("syntax error\n")

    def fail(command: list[str], *, cwd: Path, check: bool) -> None:
        raise autobuild.subprocess.CalledProcessError(2, command)

    monkeypatch.setattr(autobuild.subprocess, "run", fail)
    with pytest.raises(autobuild.subprocess.CalledProcessError):
        autobuild.build_client()
    assert (client / "build/index.html").read_text() == "built index.html"
    assert (client / "build/.leika-sources").read_text() == stamp


def test_installed_package_without_sources_never_builds(client: Path, npm: list) -> None:
    (client / "src/app.ts").unlink()
    (client / "src").rmdir()
    ensure_client_is_built()
    assert npm == []


def test_missing_npm_is_a_clear_error(client: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(autobuild.shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="needs npm on PATH"):
        autobuild.build_client()
