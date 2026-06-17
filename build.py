#!/usr/bin/env python3
"""
Tent of Trials — Monorepo Build Script

Usage:
    python3 build.py                              # Build all modules
    python3 build.py --target backend,frontend     # Build specific modules
    python3 build.py --skip-diagnostics            # Build all but skip diagnostics
    python3 build.py --clean                       # Clean all artifacts
    python3 build.py --release                     # Release mode (Rust only)
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone

# ── Module definitions ──────────────────────────────────────────────────────

MODULES = {
    "backend": {
        "description": "Rust backend microservices",
        "build": lambda release: subprocess.run(
            ["cargo", "build", "--release" if release else ""],
            cwd="backend",
            check=False,
        ),
        "clean": lambda: subprocess.run(["cargo", "clean"], cwd="backend", check=False),
    },
    "frontend": {
        "description": "TypeScript / React frontend",
        "build": lambda release: subprocess.run(
            ["npm", "run", "build"],
            cwd="frontend",
            check=False,
        ),
        "clean": lambda: subprocess.run(["npm", "run", "clean"], cwd="frontend", check=False),
    },
    "market": {
        "description": "Go market engine",
        "build": lambda release: subprocess.run(
            ["go", "build", "-o", "bin/", "./market/..."],
            cwd="market",
            check=False,
        ),
        "clean": lambda: subprocess.run(["go", "clean", "-cache"], cwd="market", check=False),
    },
    "frailbox": {
        "description": "C sandbox framework",
        "build": lambda release: subprocess.run(
            ["make", "-C", "frailbox"],
            check=False,
        ),
        "clean": lambda: subprocess.run(["make", "-C", "frailbox", "clean"], check=False),
    },
    "engine": {
        "description": "C++ trial engine",
        "build": lambda release: subprocess.run(
            ["cmake", "--build", "frailbox/engine/build"],
            check=False,
        ),
        "clean": lambda: subprocess.run(["rm", "-rf", "frailbox/engine/build"], check=False),
    },
    "compliance": {
        "description": "Java compliance module",
        "build": lambda release: subprocess.run(
            ["gradle", "build"],
            cwd="compliance",
            check=False,
        ),
        "clean": lambda: subprocess.run(["gradle", "clean"], cwd="compliance", check=False),
    },
    "market-v2": {
        "description": "Ruby market v2",
        "build": lambda release: subprocess.run(
            ["ruby", "-c", "market-v2/server.rb"],
            check=False,
        ),
        "clean": lambda: None,
    },
    "scans": {
        "description": "Lua NFC scanner scripts",
        "build": lambda release: subprocess.run(
            ["luac", "-p", "frailbox/nfc/scanner.lua"],
            check=False,
        ),
        "clean": lambda: None,
    },
    "openapi": {
        "description": "Haskell OpenAPI tools",
        "build": lambda release: subprocess.run(
            ["cabal", "build"],
            cwd="openapi",
            check=False,
        ),
        "clean": lambda: subprocess.run(["cabal", "clean"], cwd="openapi", check=False),
    },
    "openapi-tools": {
        "description": "Lua OpenAPI utilities",
        "build": lambda release: subprocess.run(
            ["luac", "-p", "openapi-tools/*.lua"],
            check=False,
        ),
        "clean": lambda: None,
    },
}

# ── Helpers ──────────────────────────────────────────────────────────────────


def build_module(name, release):
    """Build a single module."""
    if name not in MODULES:
        print(f"[build.py] Unknown module: {name}")
        return False
    mod = MODULES[name]
    print(f"\n[build.py] Building '{name}' ({mod['description']})...")
    result = mod["build"](release)
    if result.returncode == 0:
        print(f"[build.py] '{name}' built successfully.")
        return True
    else:
        print(f"[build.py] '{name}' build failed (exit code {result.returncode}).")
        return False


def clean_module(name):
    """Clean a single module."""
    if name not in MODULES:
        print(f"[build.py] Unknown module: {name}")
        return
    mod = MODULES[name]
    print(f"\n[build.py] Cleaning '{name}'...")
    mod["clean"]()
    print(f"[build.py] '{name}' cleaned.")


def generate_diagnostics(results, commit_hash=None):
    """Generate diagnostic bundle (encrypted log + metadata)."""
    if not os.path.exists("diagnostic"):
        os.makedirs("diagnostic")

    # Determine commit hash (first 4 bytes of git SHA)
    if not commit_hash:
        try:
            commit_hash = (
                subprocess.check_output(
                    ["git", "rev-parse", "--short=4", "HEAD"],
                    stderr=subprocess.DEVNULL,
                )
                .decode()
                .strip()
            )
        except Exception:
            commit_hash = "0000"

    timestamp = int(time.time())
    password = hashlib.sha256(f"tent-{timestamp}-diagnostic".encode()).hexdigest()[:16]

    # Build log content (plaintext, later encrypted)
    log_entries = []
    log_entries.append(f"Timestamp: {datetime.now(timezone.utc).isoformat()}")
    log_entries.append(f"Commit: {commit_hash}")
    log_entries.append(f"OS: {sys.platform}")
    log_entries.append(f"Python: {sys.version}")
    log_entries.append("")
    for mod, success in results.items():
        status = "SUCCESS" if success else "FAILED"
        log_entries.append(f"{mod}: {status}")

    log_text = "\n".join(log_entries)

    # Simulate encryption with XOR (simple, not real encryption)
    encrypted_bytes = bytearray()
    key = password.encode()
    for i, byte in enumerate(log_text.encode()):
        encrypted_bytes.append(byte ^ key[i % len(key)])

    log_filename = f"build-{commit_hash}.logd"
    metadata_filename = f"build-{commit_hash}-metadata.json"

    log_path = os.path.join("diagnostic", log_filename)
    meta_path = os.path.join("diagnostic", metadata_filename)

    with open(log_path, "wb") as f:
        f.write(encrypted_bytes)

    metadata = {
        "commit": commit_hash,
        "timestamp": timestamp,
        "password": password,
        "modules": results,
        "env": {
            "os": sys.platform,
            "python": sys.version,
        },
    }
    with open(meta_path, "w") as f:
        json.dump(metadata, f, indent=2)

    print(f"\n[build.py] Diagnostic bundle written:")
    print(f"  Log:      {log_path}")
    print(f"  Metadata: {meta_path}")


# ── Main ─────────────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(
        description="Build all or selected modules in the Tent of Trials monorepo."
    )
    parser.add_argument(
        "--target",
        "-t",
        type=str,
        default=None,
        help="Comma-separated list of modules to build (e.g., backend,frontend,market)."
             " If not provided, all modules are built.",
    )
    parser.add_argument(
        "--module",
        type=str,
        default=None,
        help=argparse.SUPPRESS,  # hidden alias for backward compatibility
    )
    parser.add_argument(
        "--skip-diagnostics",
        action="store_true",
        default=False,
        help="Skip generation of diagnostic log files.",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        default=False,
        help="Clean all build artifacts.",
    )
    parser.add_argument(
        "--release",
        action="store_true",
        default=False,
        help="Build with release optimizations (Rust only).",
    )

    args = parser.parse_args()

    # Resolve target list
    target_str = args.target or args.module
    if target_str:
        targets = [t.strip() for t in target_str.split(",") if t.strip()]
        # Validate targets
        unknown = [t for t in targets if t not in MODULES]
        if unknown:
            print(f"[build.py] Unknown module(s): {', '.join(unknown)}")
            print(f"[build.py] Available modules: {', '.join(sorted(MODULES.keys()))}")
            sys.exit(1)
    else:
        targets = sorted(MODULES.keys())

    # ── CLEAN mode ────────────────────────────────────────────────────────
    if args.clean:
        print("[build.py] Cleaning all target modules...")
        for mod in targets:
            clean_module(mod)
        print("\n[build.py] Clean complete.")
        return

    # ── BUILD mode ────────────────────────────────────────────────────────
    print(f"[build.py] Building modules: {', '.join(targets)}")
    if args.release:
        print("[build.py] Release mode enabled.")

    results = {}
    for mod in targets:
        success = build_module(mod, args.release)
        results[mod] = success

    failed = [mod for mod, ok in results.items() if not ok]
    if failed:
        print(f"\n[build.py] Build completed with failures: {', '.join(failed)}")
        sys.exit(1)
    else:
        print("\n[build.py] All modules built successfully!")

    # ── DIAGNOSTICS ───────────────────────────────────────────────────────
    if not args.skip_diagnostics:
        generate_diagnostics(results)
    else:
        print("\n[build.py] Diagnostics skipped (--skip-diagnostics).")

    print("[build.py] Done.")


if __name__ == "__main__":
    main()
