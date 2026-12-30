#!/usr/bin/env python3
"""AX Odoo manifest and repository hygiene check.

Checks changed Odoo modules in CI, or all modules locally.
No third party dependencies. Manifest files are parsed with ast.literal_eval,
never executed.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

DEFAULT_CONFIG = {
    "odoo_series": "",
    "author": "",
    "website": "",
    "license": "",
    "require_summary": True,
    "require_changelog": False,
    "check_branch_name": True,
}
BRANCH_RE = re.compile(r"^(fix|feat|sync|backup|hotfix|chore|docs|test)-[a-z0-9][a-z0-9._/-]*$")
VERSION_RE_TEMPLATE = r"^{series}\.\d+\.\d+\.\d+$"
CHANGELOG_VERSION_RE = re.compile(r"\[?(\d+\.\d+\.\d+\.\d+\.\d+)\]?")
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules"}


def load_config(root: Path, config_path: str | None) -> dict:
    config = dict(DEFAULT_CONFIG)
    path = Path(config_path) if config_path else root / ".manifest-check.json"
    if path.exists():
        config.update(json.loads(path.read_text(encoding="utf-8")))
    if os.environ.get("ODOO_SERIES"):
        config["odoo_series"] = os.environ["ODOO_SERIES"]
    return config


def git_lines(root: Path, args: list[str]) -> list[str]:
    try:
        result = subprocess.run(
            ["git", *args], cwd=root, text=True, capture_output=True, check=False
        )
    except OSError:
        return []
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def changed_files(root: Path, base: str | None) -> list[Path]:
    candidates: list[str] = []
    if base:
        candidates = git_lines(root, ["diff", "--name-only", f"{base}...HEAD"])
    if not candidates:
        candidates = git_lines(root, ["diff", "--name-only", "HEAD"])
    if not candidates:
        candidates = git_lines(root, ["ls-files", "--others", "--exclude-standard"])
    return [root / item for item in candidates]


def module_root_for(path: Path, root: Path) -> Path | None:
    current = path if path.is_dir() else path.parent
    while current != root.parent and root in [current, *current.parents]:
        if (current / "__manifest__.py").exists():
            return current
        if current == root:
            break
        current = current.parent
    return None


def discover_modules(root: Path) -> list[Path]:
    modules = []
    for manifest in root.rglob("__manifest__.py"):
        if any(part in SKIP_DIRS for part in manifest.parts):
            continue
        modules.append(manifest.parent)
    return sorted(modules)


def parse_manifest(path: Path, errors: list[str]) -> dict:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in tree.body:
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Dict):
                value = ast.literal_eval(node.value)
                if isinstance(value, dict):
                    return value
        errors.append(f"{path}: manifest must contain one dict literal")
    except Exception as exc:
        errors.append(f"{path}: cannot parse manifest: {exc}")
    return {}


def check_module(module: Path, root: Path, config: dict) -> list[str]:
    errors: list[str] = []
    manifest_path = module / "__manifest__.py"
    manifest = parse_manifest(manifest_path, errors)
    if not manifest:
        return errors

    rel = manifest_path.relative_to(root)
    series = str(config["odoo_series"]).strip()
    if not series:
        errors.append(f"{rel}: odoo_series missing in .manifest-check.json, set repo Odoo series explicitly")
        return errors
    version = str(manifest.get("version", "")).strip()
    version_re = re.compile(VERSION_RE_TEMPLATE.format(series=re.escape(series)))
    if not version:
        errors.append(f"{rel}: missing version, expected {series}.x.y.z")
    elif not version_re.match(version):
        errors.append(
            f"{rel}: version '{version}' is wrong, expected {series}.x.y.z "
            f"for Odoo {series}"
        )

    if config.get("require_summary") and not str(manifest.get("summary", "")).strip():
        errors.append(f"{rel}: missing summary")

    for key in ("author", "website", "license"):
        expected = str(config.get(key, "")).strip()
        actual = str(manifest.get(key, "")).strip()
        if expected and actual != expected:
            errors.append(f"{rel}: {key} '{actual or 'missing'}' must be '{expected}'")

    depends = manifest.get("depends", [])
    if depends is not None and not isinstance(depends, (list, tuple)):
        errors.append(f"{rel}: depends must be a list")

    for key in ("data", "demo"):
        files = manifest.get(key, []) or []
        if not isinstance(files, (list, tuple)):
            errors.append(f"{rel}: {key} must be a list")
            continue
        for item in files:
            if not (module / str(item)).exists():
                errors.append(f"{rel}: {key} file does not exist: {item}")

    changelog = None
    for name in ("CHANGELOG.md", "changelog.md", "CHANGELOG.rst", "changelog.rst"):
        if (module / name).exists():
            changelog = module / name
            break
    if config.get("require_changelog") and changelog is None:
        errors.append(f"{module.relative_to(root)}: missing CHANGELOG.md")
    if changelog is not None and version:
        text = changelog.read_text(encoding="utf-8", errors="ignore")
        versions = CHANGELOG_VERSION_RE.findall(text)
        if versions and version not in versions:
            errors.append(
                f"{changelog.relative_to(root)}: changelog version {versions[0]} "
                f"does not match manifest version {version}"
            )

    for py_file in module.rglob("*.py"):
        if any(part in SKIP_DIRS for part in py_file.parts):
            continue
        try:
            compile(py_file.read_text(encoding="utf-8"), str(py_file), "exec")
        except Exception as exc:
            errors.append(f"{py_file.relative_to(root)}: Python syntax error: {exc}")

    for xml_file in module.rglob("*.xml"):
        if any(part in SKIP_DIRS for part in xml_file.parts):
            continue
        try:
            ET.parse(xml_file)
        except Exception as exc:
            errors.append(f"{xml_file.relative_to(root)}: XML parse error: {exc}")

    return errors


def check_repo(root: Path, config: dict, base: str | None, all_modules: bool) -> list[str]:
    errors: list[str] = []

    tracked = git_lines(root, ["ls-files"])
    for item in tracked:
        if Path(item).name == ".DS_Store":
            errors.append(f"{item}: .DS_Store must be removed and added to .gitignore")

    branch = os.environ.get("GITHUB_HEAD_REF") or os.environ.get("BRANCH_NAME", "")
    if config.get("check_branch_name") and branch and branch not in {"main", "dev", "master"}:
        if not BRANCH_RE.match(branch):
            errors.append(
                f"branch '{branch}': use fix- for fixes, feat- for new features, "
                "lowercase with hyphens"
            )

    if all_modules:
        modules = discover_modules(root)
    else:
        modules_set = set()
        for path in changed_files(root, base):
            module = module_root_for(path, root)
            if module is not None:
                modules_set.add(module)
        modules = sorted(modules_set)
        if not modules:
            print("No changed Odoo modules found.")
            return errors

    print(f"Checking {len(modules)} module(s), Odoo series {config['odoo_series']}:")
    for module in modules:
        print(f"- {module.relative_to(root)}")
        errors.extend(check_module(module, root, config))
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    parser.add_argument("--config", default=None)
    parser.add_argument("--base", default=os.environ.get("BASE_SHA") or None)
    parser.add_argument("--all", action="store_true", help="check all modules")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    config = load_config(root, args.config)
    errors = check_repo(root, config, args.base, args.all)
    if errors:
        print("\nManifest check failed:")
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    print("\nManifest check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
