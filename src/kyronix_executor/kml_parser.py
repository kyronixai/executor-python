"""KML (Kyronix Markup Language) parser and step extractor."""

import re
from typing import Dict, List, Optional, Tuple

from .errors import ToolExecutionError
from .types import KMLNode, KMLStep

_TAG_START_RE = re.compile(r"^<([\w:-]+)([^>]*)>")
_ATTR_RE = re.compile(r'([\w:-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')


class KMLParser:
    """Parses Kyronix KML responses into an AST and structured KMLSteps."""

    def parse(self, kml_string: str) -> KMLNode:
        trimmed = kml_string.strip()
        if not trimmed:
            return KMLNode(tag="kml_root")
        wrapped = (
            trimmed
            if trimmed.startswith("<kml_root>") and trimmed.endswith("</kml_root>")
            else f"<kml_root>{trimmed}</kml_root>"
        )
        return self._parse_node(wrapped)

    def _parse_attributes(self, raw_attrs: str) -> Dict[str, str]:
        attrs: Dict[str, str] = {}
        for match in _ATTR_RE.finditer(raw_attrs):
            attrs[match.group(1)] = match.group(2) if match.group(2) is not None else match.group(3)
        return attrs

    def _find_matching_end_tag(self, text: str, tag: str) -> int:
        open_pattern = re.compile(rf"<{re.escape(tag)}(?=[\s/>])")
        close_tag = f"</{tag}>"
        depth = 0
        idx = 0
        while idx < len(text):
            if text.startswith(close_tag, idx):
                depth -= 1
                if depth == 0:
                    return idx
                idx += len(close_tag)
                continue
            m = open_pattern.match(text, idx)
            if m:
                gt = text.find(">", idx)
                if gt != -1 and not text[idx:gt].rstrip().endswith("/"):
                    depth += 1
                idx = (gt + 1) if gt != -1 else (idx + 1)
                continue
            idx += 1
        return -1

    def _parse_node(self, kml: str) -> KMLNode:
        match = _TAG_START_RE.match(kml)
        if not match:
            raise ToolExecutionError(f'Invalid KML format near "{kml[:30]}..."')

        tag = match.group(1)
        raw_attrs = match.group(2)
        attrs = self._parse_attributes(raw_attrs)
        end_tag = f"</{tag}>"

        if raw_attrs.rstrip().endswith("/") and kml.strip() == match.group(0):
            return KMLNode(tag=tag, attributes=attrs, children=[])

        if not kml.endswith(end_tag):
            if kml.endswith("/>"):
                return KMLNode(tag=tag, attributes=attrs, children=[])
            raise ToolExecutionError(f'Invalid KML format: missing closing tag "{end_tag}"')

        content = kml[len(match.group(0)) : len(kml) - len(end_tag)].strip()
        children: List[KMLNode | str] = []
        idx = 0

        while idx < len(content):
            while idx < len(content) and content[idx].isspace():
                idx += 1
            if idx >= len(content):
                break

            remaining = content[idx:]
            if remaining.startswith("<"):
                child_match = _TAG_START_RE.match(remaining)
                if child_match:
                    child_tag = child_match.group(1)
                    child_attrs = child_match.group(2)
                    if child_attrs.rstrip().endswith("/"):
                        child_str = child_match.group(0)
                        children.append(self._parse_node(child_str))
                        idx += len(child_str)
                        continue
                    end_idx = self._find_matching_end_tag(remaining, child_tag)
                    if end_idx != -1:
                        child_str = remaining[: end_idx + len(f"</{child_tag}>")]
                        children.append(self._parse_node(child_str))
                        idx += len(child_str)
                        continue

            next_lt = remaining.find("<")
            if next_lt != -1:
                txt = remaining[:next_lt].strip()
                if txt:
                    children.append(txt)
                idx += next_lt
            else:
                txt = remaining.strip()
                if txt:
                    children.append(txt)
                break

        return KMLNode(tag=tag, attributes=attrs, children=children)

    def node_text(self, node: KMLNode) -> str:
        parts: List[str] = []
        for child in node.children:
            if isinstance(child, str):
                parts.append(child)
            else:
                parts.append(self.node_text(child))
        return "".join(parts).strip()

    def find_tool_nodes(self, root: KMLNode) -> List[KMLNode]:
        found: List[KMLNode] = []
        if root.tag == "tool":
            found.append(root)
        for child in root.children:
            if isinstance(child, KMLNode):
                found.extend(self.find_tool_nodes(child))
        return found

    def extract_tool_args(self, tool_node: KMLNode) -> Tuple[str, Dict[str, str]]:
        tool_name = tool_node.attributes.get("name", "").strip()
        args: Dict[str, str] = {}
        for child in tool_node.children:
            if isinstance(child, KMLNode):
                args[child.tag] = self.node_text(child)
        return tool_name, args

    def get_steps(self, kml_response: str) -> List[KMLStep]:
        root = self.parse(kml_response)
        steps: List[KMLStep] = []

        def walk(node: KMLNode) -> None:
            if node.tag == "plan":
                text = self.node_text(node)
                items = [
                    line.lstrip("-* ").strip()
                    for line in text.splitlines()
                    if line.strip()
                ]
                steps.append(
                    KMLStep(
                        index=len(steps),
                        type="plan",
                        status="completed",
                        content=text,
                        plan_items=items,
                    )
                )
                return
            if node.tag == "tool":
                tool_name, args = self.extract_tool_args(node)
                steps.append(
                    KMLStep(
                        index=len(steps),
                        type="tool",
                        status="pending",
                        tool=tool_name,
                        args=args,
                    )
                )
                return
            if node.tag in ("summary", "status"):
                steps.append(
                    KMLStep(
                        index=len(steps),
                        type=node.tag,  # type: ignore[arg-type]
                        status="completed",
                        content=self.node_text(node),
                    )
                )
                return
            for child in node.children:
                if isinstance(child, KMLNode):
                    walk(child)

        walk(root)
        return steps
