"""Permission gating for sensitive local tool executions."""

import uuid
from typing import Dict, List, Optional, Set

from .types import PermissionDecision, PermissionHandler, PermissionRequest

SENSITIVE_TOOLS = {"terminal", "delete_file", "git_commit", "git_branch", "git_clone"}


class PermissionManager:
    """Tracks session/always-allow rules and delegates prompts to PermissionHandler."""

    def __init__(self, handler: Optional[PermissionHandler] = None) -> None:
        self._handler = handler
        self._allow_session: Set[str] = set()
        self._allow_always: Set[str] = set()

    def set_handler(self, handler: Optional[PermissionHandler]) -> None:
        self._handler = handler

    def reset_session_permissions(self) -> None:
        self._allow_session.clear()

    def export_always_allow_rules(self) -> List[str]:
        return sorted(self._allow_always)

    def import_always_allow_rules(self, rules: List[str]) -> None:
        self._allow_always.update(rules)

    def _rule_key(self, tool: str, args: Dict[str, str]) -> str:
        if tool == "terminal":
            cmd = (args.get("command") or "").strip().split(" ")[0]
            return f"terminal:{cmd}"
        return tool

    def authorize(self, tool: str, args: Dict[str, str]) -> bool:
        if tool not in SENSITIVE_TOOLS or self._handler is None:
            return True

        key = self._rule_key(tool, args)
        if key in self._allow_always or key in self._allow_session:
            return True

        cmd = args.get("command")
        question = (
            f"Allow running command: {cmd}?"
            if cmd
            else f"Allow executing tool '{tool}'?"
        )
        req = PermissionRequest(
            request_id=f"perm_{uuid.uuid4().hex[:12]}",
            tool=tool,
            args=args,
            command=cmd,
            question=question,
        )
        decision: PermissionDecision = self._handler(req) or "deny"

        if decision == "allow_once":
            return True
        if decision == "allow_session":
            self._allow_session.add(key)
            return True
        if decision == "allow_always":
            self._allow_always.add(key)
            return True
        return False
