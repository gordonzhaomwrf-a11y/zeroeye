#!/usr/bin/env python3
"""
Deployment script for Tent of Trials.

Usage:
    python tools/deploy.py --target staging
    python tools/deploy.py --target production --dry-run
"""

import argparse
import os
import sys
import subprocess
import json
from typing import Dict, List, Optional


def redact_env_value(name: str, value: str) -> str:
    """
    Redact sensitive environment variable values.
    Returns "***" if the variable name contains TOKEN, SECRET, KEY, or PASSWORD.
    """
    sensitive_keywords = ["TOKEN", "SECRET", "KEY", "PASSWORD"]
    upper_name = name.upper()
    for kw in sensitive_keywords:
        if kw in upper_name:
            return "***"
    return value


def print_dry_run_command(cmd: List[str], cwd: Optional[str] = None, env: Optional[Dict[str, str]] = None):
    """Print a command that would be executed, with redacted env vars."""
    print("[DRY-RUN] Command:", " ".join(cmd))
    if cwd:
        print(f"[DRY-RUN]   Working directory: {cwd}")
    if env:
        print("[DRY-RUN]   Environment variables:")
        for k, v in env.items():
            redacted = redact_env_value(k, v)
            print(f"[DRY-RUN]     {k}={redacted}")


def print_dry_run_file_action(action: str, src: str, dst: str = None):
    """Print a file operation that would be executed."""
    if dst:
        print(f"[DRY-RUN] File: {action} {src} -> {dst}")
    else:
        print(f"[DRY-RUN] File: {action} {src}")


def run_command(cmd: List[str], dry_run: bool = False,
                cwd: Optional[str] = None,
                env: Optional[Dict[str, str]] = None,
                check: bool = True) -> Optional[int]:
    """
    Run a shell command, or simulate it in dry-run mode.
    Returns None in dry-run, else subprocess return code.
    """
    if dry_run:
        print_dry_run_command(cmd, cwd, env)
        return None
    # Actual execution
    kwargs = {}
    if cwd:
        kwargs["cwd"] = cwd
    if env:
        kwargs["env"] = {**os.environ, **env}
    result = subprocess.run(cmd, check=check, **kwargs)
    return result.returncode


def deploy_via_ssh(host: str, user: str, commands: List[str], dry_run: bool) -> None:
    """Deploy commands over SSH, or log them in dry-run mode."""
    print(f"\n{'='*60}")
    print(f"Deploying to {user}@{host}")
    print(f"{'='*60}")
    for cmd in commands:
        ssh_cmd = ["ssh", f"{user}@{host}", cmd]
        run_command(ssh_cmd, dry_run=dry_run)


def push_docker_image(image_name: str, tag: str, registry: str, dry_run: bool) -> None:
    """Push a Docker image to registry, or log in dry-run mode."""
    print(f"\n[DRY-RUN] Docker push: {image_name}:{tag} -> {registry}" if dry_run else f"\nPushing Docker image...")
    # Simulate docker tag and push
    if dry_run:
        print_dry_run_command(["docker", "tag", f"{image_name}:{tag}", f"{registry}/{image_name}:{tag}"])
        print_dry_run_command(["docker", "push", f"{registry}/{image_name}:{tag}"])
    else:
        subprocess.run(["docker", "tag", f"{image_name}:{tag}", f"{registry}/{image_name}:{tag}"], check=True)
        subprocess.run(["docker", "push", f"{registry}/{image_name}:{tag}"], check=True)


def deploy_file_transfer(src: str, dst: str, host: str, user: str, dry_run: bool) -> None:
    """Transfer a file via scp or rsync, or log in dry-run mode."""
    if dry_run:
        print_dry_run_file_action("scp", src, f"{user}@{host}:{dst}")
    else:
        subprocess.run(["scp", src, f"{user}@{host}:{dst}"], check=True)


def load_config(target: str) -> Dict:
    """Load deployment configuration for a given target."""
    config_path = os.path.join("config", "deploy", f"{target}.json")
    if not os.path.exists(config_path):
        print(f"Error: Configuration file not found: {config_path}")
        sys.exit(1)
    with open(config_path, "r") as f:
        return json.load(f)


def main():
    parser = argparse.ArgumentParser(description="Tent of Trials deployment script")
    parser.add_argument(
        "--target",
        required=True,
        choices=["staging", "production"],
        help="Deployment target (staging or production)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate deployment without making any changes"
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print detailed logs"
    )
    args = parser.parse_args()

    # Load target configuration
    config = load_config(args.target)
    if args.verbose or args.dry_run:
        print(f"Loaded configuration for '{args.target}'")

    # Example environment variables that could be injected
    env_vars = config.get("env", {})
    if args.dry_run:
        print("\n[Dry-run] Environment variables that would be used:")
        for k, v in env_vars.items():
            redacted = redact_env_value(k, v)
            print(f"  {k}={redacted}")

    # 1. Build the project (example)
    print("\nStep 1: Build project")
    run_command(["python3", "build.py", "--release"], dry_run=args.dry_run)

    # 2. Run tests (optional, based on config)
    if config.get("run_tests", True):
        print("\nStep 2: Run tests")
        run_command(["python3", "build.py", "--test"], dry_run=args.dry_run)

    # 3. Docker push if configured
    docker_config = config.get("docker")
    if docker_config:
        print("\nStep 3: Push Docker image")
        push_docker_image(
            image_name=docker_config["image"],
            tag=docker_config["tag"],
            registry=docker_config["registry"],
            dry_run=args.dry_run
        )

    # 4. SSH deployment commands
    ssh_config = config.get("ssh")
    if ssh_config:
        print("\nStep 4: Execute remote commands")
        deploy_via_ssh(
            host=ssh_config["host"],
            user=ssh_config.get("user", "root"),
            commands=ssh_config["commands"],
            dry_run=args.dry_run
        )

    # 5. File transfers
    files = config.get("files", [])
    if files:
        print("\nStep 5: Transfer files")
        for file_entry in files:
            deploy_file_transfer(
                src=file_entry["src"],
                dst=file_entry["dst"],
                host=config["ssh"]["host"],
                user=config["ssh"].get("user", "root"),
                dry_run=args.dry_run
            )

    # 6. Health check (example)
    health_url = config.get("health_url")
    if health_url:
        print("\nStep 6: Health check")
        run_command(["curl", "-f", health_url], dry_run=args.dry_run)

    if args.dry_run:
        print("\n[Dry-run] Deployment simulation complete. No changes were made.")
    else:
        print("\nDeployment completed successfully.")


if __name__ == "__main__":
    main()
