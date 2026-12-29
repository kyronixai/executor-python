"""Built-in local filesystem, terminal, git, and HTTP tools for KyronixExecutor."""

import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict

from .errors import ToolExecutionError
from .types import ToolHandler


def _resolve_path(base_path: Path, target: str) -> Path:
    if not target:
        return base_path.resolve()
    p = Path(target)
    resolved = p.resolve() if p.is_absolute() else (base_path / p).resolve()
    base_resolved = base_path.resolve()
    if resolved != base_resolved and base_resolved not in resolved.parents:
        raise ToolExecutionError(f"Path '{target}' escapes workspace base_path.")
    return resolved


def create_builtin_tools(base_path: str) -> Dict[str, ToolHandler]:
    """Create the standard set of local Kyronix Executor tools scoped to base_path."""
    root = Path(base_path).resolve()

    def read_file(args: Dict[str, str]) -> str:
        p = _resolve_path(root, args["path"])
        return p.read_text(encoding="utf-8")

    def write_file(args: Dict[str, str]) -> str:
        p = _resolve_path(root, args["path"])
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(args.get("content", ""), encoding="utf-8")
        return f"Wrote {p.relative_to(root)}"

    def delete_file(args: Dict[str, str]) -> str:
        p = _resolve_path(root, args["path"])
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
        return f"Deleted {p.relative_to(root)}"

    def move_file(args: Dict[str, str]) -> str:
        src = _resolve_path(root, args["source"])
        dst = _resolve_path(root, args["destination"])
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        return f"Moved {src.relative_to(root)} -> {dst.relative_to(root)}"

    def copy_file(args: Dict[str, str]) -> str:
        src = _resolve_path(root, args["source"])
        dst = _resolve_path(root, args["destination"])
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dst)
        return f"Copied {src.relative_to(root)} -> {dst.relative_to(root)}"

    def list_dir(args: Dict[str, str]) -> str:
        p = _resolve_path(root, args.get("path", "."))
        entries = sorted(
            f"{e.name}{'/' if e.is_dir() else ''}" for e in p.iterdir()
        )
        return "\n".join(entries)

    def create_dir(args: Dict[str, str]) -> str:
        p = _resolve_path(root, args["path"])
        p.mkdir(parents=True, exist_ok=True)
        return f"Created directory {p.relative_to(root)}"

    def read_lines(args: Dict[str, str]) -> str:
        p = _resolve_path(root, args["path"])
        lines = p.read_text(encoding="utf-8").splitlines()
        start = max(1, int(args.get("from", "1")))
        end = min(len(lines), int(args.get("to", str(len(lines)))))
        return "\n".join(lines[start - 1 : end])

    def modify_line_between(args: Dict[str, str]) -> str:
        p = _resolve_path(root, args["path"])
        lines = p.read_text(encoding="utf-8").splitlines()
        start = max(1, int(args["startline"]))
        end = min(len(lines), int(args["endline"]))
        replacement = args.get("content", "").splitlines()
        updated = lines[: start - 1] + replacement + lines[end:]
        p.write_text("\n".join(updated) + ("\n" if updated else ""), encoding="utf-8")
        return f"Modified lines {start}-{end} in {p.relative_to(root)}"

    def delete_line(args: Dict[str, str]) -> str:
        p = _resolve_path(root, args["path"])
        lines = p.read_text(encoding="utf-8").splitlines()
        line_no = int(args["line"])
        if 1 <= line_no <= len(lines):
            lines.pop(line_no - 1)
            p.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        return f"Deleted line {line_no} in {p.relative_to(root)}"

    def write_in_between(args: Dict[str, str]) -> str:
        p = _resolve_path(root, args["path"])
        lines = p.read_text(encoding="utf-8").splitlines()
        after = max(0, int(args["linebefore"]))
        inserted = args.get("content", "").splitlines()
        updated = lines[:after] + inserted + lines[after:]
        p.write_text("\n".join(updated) + ("\n" if updated else ""), encoding="utf-8")
        return f"Inserted lines after line {after} in {p.relative_to(root)}"

    def terminal(args: Dict[str, str]) -> str:
        cwd = _resolve_path(root, args.get("cwd", "."))
        cmd = args["command"]
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            shell=True,
            capture_output=True,
            text=True,
            timeout=120,
        )
        out = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode != 0:
            raise ToolExecutionError(f"Command failed ({proc.returncode}): {out.strip()}")
        return out.strip()

    def git_clone(args: Dict[str, str]) -> str:
        cwd = _resolve_path(root, args.get("cwd", "."))
        cmd = ["git", "clone", args["repository"]]
        if args.get("directory"):
            cmd.append(args["directory"])
        proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)
        if proc.returncode != 0:
            raise ToolExecutionError(proc.stderr.strip() or proc.stdout.strip())
        return (proc.stdout or proc.stderr).strip()

    def git_branch(args: Dict[str, str]) -> str:
        cwd = _resolve_path(root, args.get("cwd", "."))
        create = args.get("create", "").lower() in ("true", "1", "yes")
        cmd = ["git", "checkout", "-b", args["name"]] if create else ["git", "checkout", args["name"]]
        proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)
        if proc.returncode != 0:
            raise ToolExecutionError(proc.stderr.strip() or proc.stdout.strip())
        return (proc.stdout or proc.stderr).strip()

    def git_commit(args: Dict[str, str]) -> str:
        cwd = _resolve_path(root, args.get("cwd", "."))
        subprocess.run(["git", "add", "."], cwd=str(cwd), check=True, capture_output=True, text=True)
        proc = subprocess.run(
            ["git", "commit", "-m", args["message"]],
            cwd=str(cwd),
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise ToolExecutionError(proc.stderr.strip() or proc.stdout.strip())
        return (proc.stdout or proc.stderr).strip()

    def http_request(args: Dict[str, str]) -> str:
        url = args["url"]
        method = (args.get("method") or "GET").upper()
        headers = {}
        if args.get("headers"):
            headers = json.loads(args["headers"])
        body_bytes = args["body"].encode("utf-8") if args.get("body") else None
        req = urllib.request.Request(url, data=body_bytes, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as err:
            return f"HTTP {err.code}: {err.read().decode('utf-8', errors='replace')}"

    return {
        "read_file": read_file,
        "write_file": write_file,
        "delete_file": delete_file,
        "move_file": move_file,
        "copy_file": copy_file,
        "list_dir": list_dir,
        "create_dir": create_dir,
        "read_lines": read_lines,
        "modify_line_between": modify_line_between,
        "delete_line": delete_line,
        "write_in_between": write_in_between,
        "terminal": terminal,
        "git_clone": git_clone,
        "git_branch": git_branch,
        "git_commit": git_commit,
        "http_request": http_request,
    }
