#!/usr/bin/env python3
"""
Tent of Trials - Unified Build Orchestrator.

Build, clean, and manage artifacts for all modules (Rust, Go, C++, etc.).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Union, Dict, Any, Sequence

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DIAGNOSTIC_DIR = Path("diagnostic")

# ---------------------------------------------------------------------------
# Public Helper Functions
# ---------------------------------------------------------------------------


def get_workspace_dir() -> Path:
    """Return the absolute path to the repository root."""
    return Path(__file__).resolve().parent


def run_command(
    cmd: Union[str, List[str]],
    cwd: Optional[Path] = None,
    env: Optional[Dict[str, str]] = None,
    capture_output: bool = False,
) -> subprocess.CompletedProcess:
    """
    Execute a shell command and return its result.

    Args:
        cmd: Command string or list of arguments.
        cwd: Working directory (defaults to workspace root).
        env: Additional environment variables.
        capture_output: If True, capture stdout/stderr.

    Returns:
        subprocess.CompletedProcess object.
    """
    if cwd is None:
        cwd = get_workspace_dir()
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    return subprocess.run(
        cmd,
        cwd=cwd,
        env=merged_env,
        shell=isinstance(cmd, str),
        check=True,
        capture_output=capture_output,
        text=True,
    )


def check_dependencies() -> bool:
    """Check that required build tools are available. Returns True if everything is okay."""
    required: List[str] = ["cargo", "go", "cmake", "node", "npm"]
    missing: List[str] = []
    for tool in required:
        try:
            run_command([tool, "--version"], capture_output=True)
        except (FileNotFoundError, subprocess.CalledProcessError):
            missing.append(tool)
    if missing:
        print(f"Missing dependencies: {', '.join(missing)}")
        return False
    return True


def parse_arguments(args: Optional[Sequence[str]] = None) -> argparse.Namespace:
    """Parse command-line arguments for the build script."""
    parser = argparse.ArgumentParser(
        description="Tent of Trials build orchestrator"
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Clean all build artifacts before building",
    )
    parser.add_argument(
        "--release",
        action="store_true",
        help="Build in release mode (Rust only)",
    )
    parser.add_argument(
        "--module",
        type=str,
        default=None,
        help="Comma-separated list of modules to build (e.g., backend,frontend)",
    )
    return parser.parse_args(args)


def build_module(
    module: str,
    clean: bool = False,
    release: bool = False,
) -> bool:
    """
    Build a single module by name.

    Args:
        module: Module name (e.g., 'backend', 'frontend').
        clean: If True, clean artifacts first.
        release: If True, use release profile.

    Returns:
        True if build succeeded, False otherwise.
    """
    workspace = get_workspace_dir()
    module_dir = workspace / module
    if not module_dir.is_dir():
        print(f"Module directory not found: {module_dir}")
        return False

    build_cmd: Union[str, List[str]]
    if module == "backend":
        build_cmd = ["cargo", "build"]
        if release:
            build_cmd.append("--release")
        if clean:
            shutil.rmtree(module_dir / "target", ignore_errors=True)
    elif module == "frontend":
        build_cmd = ["npm", "run", "build"]
        if clean:
            shutil.rmtree(module_dir / "build", ignore_errors=True)
            shutil.rmtree(module_dir / "node_modules", ignore_errors=True)
    elif module == "market":
        build_cmd = ["go", "build", "./"]
        if clean:
            # Run go clean
            run_command(["go", "clean", "-cache"], cwd=module_dir)
    else:
        print(f"Unknown module: {module}")
        return False

    try:
        run_command(build_cmd, cwd=module_dir)
        return True
    except subprocess.CalledProcessError as e:
        print(f"Build failed for {module}: {e}")
        return False


def build_all(clean: bool = False, release: bool = False) -> bool:
    """Build all known modules."""
    modules: List[str] = ["backend", "frontend", "market"]
    success = True
    for mod in modules:
        if not build_module(mod, clean=clean, release=release):
            success = False
    return success


def clean_all() -> bool:
    """Clean build artifacts from all modules."""
    modules: List[str] = ["backend", "frontend", "market"]
    for mod in modules:
        if not build_module(mod, clean=True):
            return False
    # Also clean diagnostic directory
    if DIAGNOSTIC_DIR.exists():
        shutil.rmtree(DIAGNOSTIC_DIR)
    return True


def write_diagnostic_metadata(
    results: Dict[str, bool],
    password: Optional[str] = None,
) -> None:
    """Write build diagnostic metadata JSON file."""
    DIAGNOSTIC_DIR.mkdir(parents=True, exist_ok=True)
    # Determine commit hash prefix (first 4 bytes of commit)
    commit_hash = "unknown"
    try:
        commit_proc = run_command(
            ["git", "rev-parse", "--short=4", "HEAD"],
            capture_output=True,
        )
        commit_hash = commit_proc.stdout.strip()
    except (FileNotFoundError, subprocess.CalledProcessError):
        pass

    metadata: Dict[str, Any] = {
        "commit": commit_hash,
        "results": results,
        "password": password or "",
    }
    metadata_file = DIAGNOSTIC_DIR / f"build-{commit_hash}-metadata.json"
    with open(metadata_file, "w") as fp:
        json.dump(metadata, fp, indent=2)


def encrypt_diagnostic_data(log_data: str) -> Optional[str]:
    """
    Encrypt diagnostic data using XOR with a random key (placeholder).
    Returns the encrypted hex string, or None on failure.
    """
    # Placeholder implementation – in real scenario would use AES.
    from os import urandom
    key = urandom(16)
    encrypted = bytes(
        ord(c) ^ key[i % len(key)] for i, c in enumerate(log_data)
    )
    # Return hex encoding of encrypted bytes
    return encrypted.hex()


def main() -> int:
    """Entry point for the build script. Returns 0 on success, non-zero on failure."""
    args = parse_arguments()

    if not check_dependencies():
        return 1

    if args.clean:
        success = clean_all()
    elif args.module:
        modules = [m.strip() for m in args.module.split(",")]
        success = all(
            build_module(m, clean=args.clean, release=args.release) for m in modules
        )
    else:
        success = build_all(clean=args.clean, release=args.release)

    # Write diagnostic metadata (even if failed)
    results = {"build": "passed" if success else "failed"}
    write_diagnostic_metadata(results)

    if not success:
        print("Build failed.")
        return 1

    print("Build succeeded.")
    return 0


# ---------------------------------------------------------------------------
# Entry Point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    sys.exit(main())
