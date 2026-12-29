"""Local Kyronix KML Executor."""

import json
import os
from typing import Any, Callable, Dict, List, Optional

from .types import KMLStep, PermissionHandler, ToolExecutionResult, ToolHandler
from .builtin_tools import create_builtin_tools
from .kml_parser import KMLParser
from .permissions import PermissionManager


class KyronixExecutor:
    """Executes parsed KML <tool> calls locally with permission gating."""

    def __init__(
        self,
        *,
        base_path: Optional[str] = None,
        on_permission_request: Optional[PermissionHandler] = None,
    ) -> None:
        self.base_path = os.path.abspath(base_path or os.getcwd())
        self._parser = KMLParser()
        self._permissions = PermissionManager(on_permission_request)
        self._tools: Dict[str, ToolHandler] = create_builtin_tools(self.base_path)
        self._close_listeners: List[Callable[[Optional[str]], None]] = []

    def register(self, name: str, handler: ToolHandler) -> None:
        """Register or override a local tool handler."""
        self._tools[name] = handler

    def on_permission_request(self, handler: PermissionHandler) -> None:
        self._permissions.set_handler(handler)

    def reset_session_permissions(self) -> None:
        self._permissions.reset_session_permissions()

    def export_always_allow_rules(self) -> List[str]:
        return self._permissions.export_always_allow_rules()

    def import_always_allow_rules(self, rules: List[str]) -> None:
        self._permissions.import_always_allow_rules(rules)

    def get_steps(self, kml_response: str) -> List[KMLStep]:
        return self._parser.get_steps(kml_response)

    def _run_tool(self, tool_name: str, args: Dict[str, str]) -> ToolExecutionResult:
        handler = self._tools.get(tool_name)
        if handler is None:
            return ToolExecutionResult(
                tool=tool_name,
                success=False,
                error=f"Unknown tool '{tool_name}'",
                args=args,
            )

        if not self._permissions.authorize(tool_name, args):
            return ToolExecutionResult(
                tool=tool_name,
                success=False,
                error="Permission denied by user",
                args=args,
            )

        try:
            out = handler(args)
            output_str = out if isinstance(out, str) else json.dumps(out)
            return ToolExecutionResult(
                tool=tool_name,
                success=True,
                output=output_str,
                args=args,
            )
        except Exception as err:
            return ToolExecutionResult(
                tool=tool_name,
                success=False,
                error=str(err),
                args=args,
            )

    def execute(self, response_xml: str) -> List[ToolExecutionResult]:
        root = self._parser.parse(response_xml)
        tool_nodes = self._parser.find_tool_nodes(root)
        results: List[ToolExecutionResult] = []
        for node in tool_nodes:
            tool_name, args = self._parser.extract_tool_args(node)
            results.append(self._run_tool(tool_name, args))
        return results

    def execute_with_steps(
        self,
        response_xml: str,
        on_step: Optional[Callable[[KMLStep], None]] = None,
    ) -> List[ToolExecutionResult]:
        steps = self.get_steps(response_xml)
        results: List[ToolExecutionResult] = []

        for step in steps:
            if step.type != "tool":
                if on_step:
                    on_step(step)
                continue

            step.status = "running"
            if on_step:
                on_step(step)

            res = self._run_tool(step.tool or "", step.args)
            results.append(res)
            step.status = "completed" if res.success else "failed"
            step.result = res.output if res.success else res.error
            if on_step:
                on_step(step)

        return results

    def handle_ws_message(self, raw_message: str) -> Optional[str]:
        """Handle an incoming Runtime `kml_request` JSON payload and return a `kml_result` JSON string."""
        parsed = json.loads(raw_message)
        if not isinstance(parsed, dict) or parsed.get("type") != "kml_request":
            return None

        execution_id = parsed.get("executionId")
        kml_response = str(parsed.get("kmlResponse") or "")
        results = self.execute(kml_response)
        return json.dumps(
            {
                "type": "kml_result",
                "executionId": execution_id,
                "results": [
                    {
                        "tool": r.tool,
                        "success": r.success,
                        "output": r.output,
                        "error": r.error,
                    }
                    for r in results
                ],
            }
        )

    def on_close(self, listener: Callable[[Optional[str]], None]) -> None:
        self._close_listeners.append(listener)

    def close(self, session_id: Optional[str] = None) -> None:
        for fn in self._close_listeners:
            fn(session_id)
