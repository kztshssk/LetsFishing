"""顧客への納品物（ソースのスナップショット）を zip に書き出す。

許可リストに載せたパスだけを、指定したコミットから `git archive` で取り出す。
社内専用のファイル（CLAUDE.md、.claude/ など）は許可リストに載せないことで納品物から外す。

使い方:
    uv run python scripts/export_delivery.py [--ref HEAD] [--output dist/letsfishing-<sha>.zip]

テスト（納品物に含めないため tests/ ではなく scripts/tests/ に置く）:
    uv run pytest scripts
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath

REPO_ROOT = Path(__file__).resolve().parent.parent
ARCHIVE_PREFIX = "letsfishing/"

# 納品するパス。ここにないものは納品しない
ALLOWLIST = (
    "app",
    "tests",
    "pyproject.toml",
    "uv.lock",
    ".kiro/specs",
    ".kiro/steering",
)

# 許可リストの誤りで紛れ込んでも、納品物に含まれていれば失敗にするパス
FORBIDDEN_NAMES = frozenset({".claude", "CLAUDE.md"})
FORBIDDEN_PREFIXES = (".kiro/settings",)


class ExportError(Exception):
    pass


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, encoding="utf-8"
    )
    if result.returncode != 0:
        raise ExportError(f"git {' '.join(args)} が失敗した: {result.stderr.strip()}")
    return result.stdout


def resolve_commit(ref: str) -> str:
    return git("rev-parse", "--verify", f"{ref}^{{commit}}").strip()


def missing_paths(commit: str) -> list[str]:
    """許可リストのうち、コミットに存在しないパスを返す。"""
    return [path for path in ALLOWLIST if not git("ls-tree", commit, "--", path).strip()]


def excluded_top_level(commit: str) -> list[str]:
    """許可リストに含まれない（＝納品しない）トップレベルのパスを返す。"""
    entries = git("ls-tree", "--name-only", commit).splitlines()
    allowed_tops = {PurePosixPath(path).parts[0] for path in ALLOWLIST}
    excluded = [entry for entry in entries if entry not in allowed_tops]
    # .kiro のように一部だけを納品するディレクトリは、許可リストにない子を列挙する
    for top in sorted(allowed_tops):
        allowed_children = [p for p in ALLOWLIST if p.startswith(f"{top}/")]
        if not allowed_children:
            continue
        for child in git("ls-tree", "--name-only", commit, f"{top}/").splitlines():
            if child not in allowed_children:
                excluded.append(child)
    return excluded


def forbidden_entries(names: list[str]) -> list[str]:
    found = []
    for name in names:
        path = PurePosixPath(name.removeprefix(ARCHIVE_PREFIX))
        posix = path.as_posix()
        if FORBIDDEN_NAMES.intersection(path.parts) or any(
            posix == prefix or posix.startswith(f"{prefix}/") for prefix in FORBIDDEN_PREFIXES
        ):
            found.append(name)
    return found


def export(ref: str, output: Path | None) -> Path:
    commit = resolve_commit(ref)
    missing = missing_paths(commit)
    if missing:
        raise ExportError(f"許可リストのパスがコミット {commit[:12]} にない: {', '.join(missing)}")

    output = output or REPO_ROOT / "dist" / f"letsfishing-{commit[:12]}.zip"
    output.parent.mkdir(parents=True, exist_ok=True)
    git(
        "archive",
        "--format=zip",
        f"--prefix={ARCHIVE_PREFIX}",
        f"--output={output}",
        commit,
        "--",
        *ALLOWLIST,
    )

    with zipfile.ZipFile(output) as archive:
        names = archive.namelist()
    forbidden = forbidden_entries(names)
    if forbidden:
        output.unlink()
        raise ExportError(f"納品してはいけないパスが含まれていた: {', '.join(forbidden)}")
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ref", default="HEAD", help="書き出すコミット（既定: HEAD）")
    parser.add_argument("--output", type=Path, help="出力する zip のパス")
    args = parser.parse_args(argv)

    try:
        commit = resolve_commit(args.ref)
        output = export(commit, args.output)
        excluded = excluded_top_level(commit)
    except ExportError as error:
        print(f"エラー: {error}", file=sys.stderr)
        return 1

    if git("status", "--porcelain").strip():
        print("注意: 未コミットの変更がある。納品物には含まれない。", file=sys.stderr)
    print(f"書き出した: {output}（コミット {commit[:12]}）")
    print("納品しないパス（新しく納品すべきものがないか確認する）:")
    for path in excluded:
        print(f"  - {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
