"""
Granola API client for fetching data not available in the local cache.

In Granola v4, document panels (AI summaries) and transcripts are stored
server-side and must be fetched via the API.
"""

import json
import gzip
import os
import urllib.request
import urllib.error
from typing import Dict, Any, List, Optional


class GranolaAPIError(Exception):
    """Custom exception for Granola API errors."""
    pass


class GranolaAPI:
    """Client for the Granola AI API."""

    BASE_URL = "https://api.granola.ai/v1"

    def __init__(self, access_token: Optional[str] = None):
        self._access_token = access_token or self._load_token()

    @staticmethod
    def _load_token() -> str:
        """Load access token from Granola's supabase.json."""
        supabase_path = os.path.expanduser(
            "~/Library/Application Support/Granola/supabase.json"
        )
        if not os.path.exists(supabase_path):
            raise GranolaAPIError(f"Supabase config not found: {supabase_path}")

        with open(supabase_path, "r") as f:
            supa = json.load(f)

        tokens = supa.get("workos_tokens", "")
        if isinstance(tokens, str):
            tokens = json.loads(tokens)
        token = tokens.get("access_token", "")
        if not token:
            raise GranolaAPIError("No access token found in supabase.json")
        return token

    def _request(self, endpoint: str, payload: Dict[str, Any]) -> Any:
        """Make an authenticated POST request to the Granola API."""
        url = f"{self.BASE_URL}/{endpoint}"
        data = json.dumps(payload).encode()
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Authorization", f"Bearer {self._access_token}")
        req.add_header("Accept-Encoding", "gzip")

        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read()
                try:
                    raw = gzip.decompress(raw)
                except Exception:
                    pass
                return json.loads(raw)
        except urllib.error.HTTPError as e:
            body = e.read()
            try:
                body = gzip.decompress(body)
            except Exception:
                pass
            raise GranolaAPIError(
                f"API error {e.code} on {endpoint}: {body.decode('utf-8', errors='replace')[:300]}"
            ) from e
        except Exception as e:
            raise GranolaAPIError(f"Request failed for {endpoint}: {e}") from e

    def get_document_panels(self, document_id: str) -> List[Dict[str, Any]]:
        """Fetch document panels (AI summaries) for a meeting."""
        return self._request("get-document-panels", {"document_id": document_id})

    def get_document_transcript(self, document_id: str) -> Any:
        """Fetch transcript for a meeting."""
        return self._request("get-document-transcript", {"document_id": document_id})

    @staticmethod
    def extract_text_from_panels(panels: List[Dict[str, Any]]) -> str:
        """Convert panel ProseMirror JSON to markdown text."""
        all_text = []

        for panel in panels:
            title = panel.get("title", "")
            content = panel.get("content", {})
            if title:
                all_text.append(f"## {title}\n")
            lines = _extract_text(content)
            all_text.append("\n".join(lines))
            all_text.append("")

        return "\n".join(all_text).strip()


def _extract_text(node: Any, depth: int = 0) -> List[str]:
    """Recursively extract markdown text from ProseMirror-style JSON."""
    lines: List[str] = []
    if not isinstance(node, dict):
        return lines

    node_type = node.get("type", "")
    content = node.get("content", [])

    if node_type == "text":
        return [node.get("text", "")]

    if node_type == "heading":
        level = node.get("attrs", {}).get("level", 3)
        prefix = "#" * level + " "
        texts = []
        for child in content:
            texts.extend(_extract_text(child, depth))
        lines.append(prefix + "".join(texts))
        lines.append("")
    elif node_type == "bulletList":
        for child in content:
            lines.extend(_extract_text(child, depth))
    elif node_type == "orderedList":
        for i, child in enumerate(content, 1):
            child_lines = _extract_text(child, depth + 1)
            if child_lines:
                child_lines[0] = f"{'  ' * depth}{i}. {child_lines[0].lstrip('- ')}"
            lines.extend(child_lines)
    elif node_type == "listItem":
        child_texts = []
        sub_lists = []
        for child in content:
            if child.get("type") in ("bulletList", "orderedList"):
                sub_lists.extend(_extract_text(child, depth + 1))
            else:
                child_texts.extend(_extract_text(child, depth))
        if child_texts:
            lines.append(f"{'  ' * depth}- {''.join(child_texts)}")
        lines.extend(sub_lists)
    elif node_type == "paragraph":
        texts = []
        for child in content:
            texts.extend(_extract_text(child, depth))
        lines.append("".join(texts))
    elif node_type == "horizontalRule":
        lines.append("---")
    else:
        for child in content:
            lines.extend(_extract_text(child, depth))

    return lines
