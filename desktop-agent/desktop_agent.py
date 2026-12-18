#!/usr/bin/env python3
"""
SecureCurtain Thick Client Desktop Agent (Folder Redirection)
Transparently redirects Desktop, Documents, Pictures, and Downloads onto a mounted Dolphin NAS share.
"""
import argparse
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT_FOLDERS = ["Desktop", "Documents", "Pictures", "Downloads"]


def get_local_user_folders(folders: list[str]) -> dict[str, Path]:
    home = Path.home()
    resolved = {}
    for name in folders:
        od_candidate = home / "OneDrive" / name
        std_candidate = home / name
        resolved[name] = (
            od_candidate
            if (platform.system().lower() == "windows" and od_candidate.exists())
            else std_candidate
        )
    return resolved


def create_dir_link(link_path: Path, target_dir: Path) -> None:
    if platform.system().lower() == "windows":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link_path), str(target_dir)], check=True)
    else:
        os.symlink(str(target_dir), str(link_path), target_is_directory=True)


def redirect_folders(nas_root: Path, folders: list[str], dry_run: bool = False) -> None:
    if not nas_root.exists():
        raise SystemExit(f"ERROR: Mounted Dolphin NAS path not found: {nas_root}")

    workstation_vault = nas_root / f"Workstation_{platform.node()}"
    if not dry_run:
        workstation_vault.mkdir(parents=True, exist_ok=True)

    local_map = get_local_user_folders(folders)
    for name, local_path in local_map.items():
        remote_target = workstation_vault / name
        backup_local = local_path.parent / f"{local_path.name}.local_backup"

        if local_path.is_symlink():
            print(f"[SKIP] {local_path} is already redirected -> {os.readlink(local_path)}")
            continue

        print(f"[REDIRECT] {local_path}  ==>  {remote_target}")
        if dry_run:
            continue

        remote_target.mkdir(parents=True, exist_ok=True)
        if local_path.exists():
            for item in local_path.iterdir():
                dest_item = remote_target / item.name
                if item.is_dir():
                    shutil.copytree(item, dest_item, dirs_exist_ok=True)
                elif not dest_item.exists():
                    shutil.copy2(item, dest_item)
            if backup_local.exists():
                shutil.rmtree(backup_local)
            local_path.rename(backup_local)

        create_dir_link(local_path, remote_target)
        print(f"  -> Linked! Original preserved at {backup_local}")


def restore_folders(folders: list[str]) -> None:
    local_map = get_local_user_folders(folders)
    for name, local_path in local_map.items():
        backup_local = local_path.parent / f"{local_path.name}.local_backup"
        if not backup_local.exists():
            print(f"[SKIP] No backup folder found for {local_path}")
            continue
        if local_path.is_symlink() or local_path.exists():
            if platform.system().lower() == "windows":
                subprocess.run(["cmd", "/c", "rmdir", str(local_path)], capture_output=True)
            else:
                local_path.unlink(missing_ok=True)
        backup_local.rename(local_path)
        print(f"[RESTORED] {local_path} restored from {backup_local}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="SecureCurtain Thick Client Desktop Folder Redirection Agent")
    parser.add_argument("--nas-path", help="Path to mounted Dolphin NAS folder (e.g. Z:\\My Private Files or /mnt/nas)")
    parser.add_argument("--folders", nargs="+", default=DEFAULT_FOLDERS, help="Folders to redirect (default: Desktop Documents Pictures Downloads)")
    parser.add_argument("--dry-run", action="store_true", help="Preview redirection plan without modifying folders")
    parser.add_argument("--restore", action="store_true", help="Undo redirection and restore original local folders")
    args = parser.parse_args()

    if args.restore:
        restore_folders(args.folders)
        sys.exit(0)

    if not args.nas_path:
        parser.error("--nas-path is required unless --restore is used")

    redirect_folders(Path(args.nas_path).expanduser().resolve(), args.folders, dry_run=args.dry_run)
