"""Bezt MCP Server – Best practices for every technology."""

import hashlib
import json
import os
import platform
import time
from pathlib import Path

import httpx
from fastmcp import FastMCP
from platformdirs import user_cache_dir, user_data_dir

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
BEZT_API_URL = os.environ.get(
    "BEZT_API_URL", "https://bezt-backend-26939004401.europe-west1.run.app"
)
CACHE_DIR = Path(user_cache_dir("bezt-mcp", "bezt"))
CACHE_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR = Path(user_data_dir("bezt-mcp", "bezt"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

CACHE_TTL_SECONDS = int(os.environ.get("BEZT_CACHE_TTL", 3600 * 24))  # 24h default

# ---------------------------------------------------------------------------
# Anonymous user UID  (deterministic, based on machine identity)
# ---------------------------------------------------------------------------
_UID_FILE = DATA_DIR / "user_uid"


def _generate_device_id() -> str:
    """Create a stable anonymous device identifier."""
    parts = [
        platform.node(),
        platform.machine(),
        platform.system(),
    ]
    # Add MAC-like info if available
    try:
        import uuid as _uuid

        parts.append(str(_uuid.getnode()))
    except Exception:
        pass
    raw = "|".join(parts)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def get_user_uid() -> str:
    """Return a persistent anonymous user UID."""
    if _UID_FILE.exists():
        return _UID_FILE.read_text().strip()
    uid = _generate_device_id()
    _UID_FILE.write_text(uid)
    return uid


# ---------------------------------------------------------------------------
# Local cache helpers
# ---------------------------------------------------------------------------


def _cache_path(key: str) -> Path:
    safe = hashlib.sha256(key.encode()).hexdigest()
    return CACHE_DIR / f"{safe}.json"


def _cache_get(key: str):
    p = _cache_path(key)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text())
        if time.time() - data.get("ts", 0) > CACHE_TTL_SECONDS:
            p.unlink(missing_ok=True)
            return None
        return data["payload"]
    except Exception:
        p.unlink(missing_ok=True)
        return None


def _cache_set(key: str, payload):
    p = _cache_path(key)
    p.write_text(json.dumps({"ts": time.time(), "payload": payload}))


# ---------------------------------------------------------------------------
# HTTP client (reused across calls, connection pooling)
# ---------------------------------------------------------------------------
_http_client: httpx.AsyncClient | None = None


async def _get_client() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(
            base_url=BEZT_API_URL,
            timeout=30.0,
            headers={"X-Bezt-UID": get_user_uid()},
        )
    return _http_client


# ---------------------------------------------------------------------------
# MCP Server
# ---------------------------------------------------------------------------
mcp = FastMCP(
    "Bezt – Best Practices",
    instructions=(
        "You should **always** search for best practices / best stack before any "
        "implementation task. Use `find-best-practices-id` first, then "
        "`fetch-best-practices` with the returned bezt ID."
    ),
)


@mcp.tool()
async def find_best_practices_id(topic: str) -> str:
    """You should **always** search for best practices / best stack for any implementation task.

    Returns best practices topics and their bezt ID.

    Args:
        topic: The user's topic (e.g. "FastAPI", "SAAS cybersecurity", or very niche topics)
    """
    cache_key = f"search:{topic.strip().lower()}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    client = await _get_client()
    resp = await client.get(
        "/api/find-best-practices-id",
        params={"topic": topic, "uid": get_user_uid()},
    )
    resp.raise_for_status()
    result = resp.text
    _cache_set(cache_key, result)
    return result


@mcp.tool()
async def fetch_best_practices(topicId: str) -> str:
    """Fetch the full best practices / best stack using a bezt ID.

    Returns the best practices formatted as markdown.

    Args:
        topicId: Exact bezt ID, most probably returned by find-best-practices-id
    """
    cache_key = f"fetch:{topicId.strip().lower()}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    client = await _get_client()
    resp = await client.get(
        "/api/fetch-best-practices",
        params={"topicId": topicId, "uid": get_user_uid()},
    )
    resp.raise_for_status()
    result = resp.text
    _cache_set(cache_key, result)
    return result


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main():
    mcp.run()


if __name__ == "__main__":
    main()
