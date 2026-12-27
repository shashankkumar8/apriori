"""
Apriori Day-1 Public YouTube Channel Discovery CLI.

Uses at most 20 `search.list` calls (15 configured queries across 5 verticals)
to discover active public Indian creator channels, deduplicates channel IDs,
batch-verifies activity via `channels.list(part="statistics", id=...)`, and
writes ONLY `<vertical>,<UC_channel_id>` lines to `config/seed_channels.txt`.
Never writes raw channel titles or handles to disk.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

ROOT = Path(__file__).resolve().parents[1]
SEED_CHANNELS_PATH = ROOT / "config" / "seed_channels.txt"

MAX_SEARCH_CALLS = 20
MIN_VIDEO_COUNT = 40
MIN_SUBSCRIBER_COUNT = 10_000
TARGET_MAX_PER_VERTICAL = 36

VERTICAL_QUERIES: dict[str, list[str]] = {
    "skincare_beauty": [
        "indian skincare dermatologist",
        "sunscreen review india",
        "skincare routine hindi",
    ],
    "college_lifestyle": [
        "indian college vlog",
        "hostel life india",
        "student productivity india",
    ],
    "tech_gadgets": [
        "budget laptop review india",
        "indian tech reviewer",
        "coding student india",
    ],
    "fitness_nutrition": [
        "indian fitness whey protein",
        "gym beginner diet india",
        "home workout india",
    ],
    "food_beverages": [
        "high protein indian recipes",
        "hostel cooking india",
        "indian food review",
    ],
}


@retry(
    retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError)),
    wait=wait_exponential_jitter(initial=1.0, max=16.0),
    stop=stop_after_attempt(3),
)
def _yt_get(client: httpx.Client, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
    resp = client.get(f"https://www.googleapis.com/youtube/v3/{endpoint}", params=params)
    resp.raise_for_status()
    return resp.json()


def discover_channels(
    out_path: Path = SEED_CHANNELS_PATH,
    min_videos: int = MIN_VIDEO_COUNT,
    min_subs: int = MIN_SUBSCRIBER_COUNT,
    max_per_vertical: int = TARGET_MAX_PER_VERTICAL,
) -> dict[str, list[str]]:
    """Discover and filter active public YouTube channel IDs across all 5 verticals."""
    load_dotenv(ROOT / ".env")
    api_key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not api_key or api_key.startswith("replace-with"):
        raise RuntimeError("Set a valid YOUTUBE_API_KEY in .env before running discover_channels.")

    search_calls = 0
    channel_calls = 0
    seen_ids: dict[str, str] = {}  # channel_id -> first vertical that discovered it
    candidates_by_vertical: dict[str, list[str]] = {v: [] for v in VERTICAL_QUERIES}

    with httpx.Client(timeout=httpx.Timeout(connect=5.0, read=15.0, write=5.0, pool=5.0)) as client:
        for vertical, queries in VERTICAL_QUERIES.items():
            for query in queries:
                if search_calls >= MAX_SEARCH_CALLS:
                    raise RuntimeError(f"Search call cap ({MAX_SEARCH_CALLS}) exceeded.")
                data = _yt_get(
                    client,
                    "search",
                    {
                        "part": "id",
                        "type": "channel",
                        "regionCode": "IN",
                        "maxResults": 50,
                        "q": query,
                        "key": api_key,
                    },
                )
                search_calls += 1
                for item in data.get("items", []):
                    cid = item.get("id", {}).get("channelId", "").strip()
                    if not cid.startswith("UC") or cid in seen_ids:
                        continue
                    seen_ids[cid] = vertical
                    candidates_by_vertical[vertical].append(cid)

        all_candidate_ids = list(seen_ids.keys())
        stats_map: dict[str, dict[str, Any]] = {}
        for i in range(0, len(all_candidate_ids), 50):
            batch = all_candidate_ids[i : i + 50]
            data = _yt_get(
                client,
                "channels",
                {
                    "part": "statistics",
                    "id": ",".join(batch),
                    "key": api_key,
                },
            )
            channel_calls += 1
            for item in data.get("items", []):
                cid = item.get("id", "")
                stats_map[cid] = item.get("statistics", {})

    accepted_by_vertical: dict[str, list[str]] = {}
    lines: list[str] = []

    for vertical, cids in candidates_by_vertical.items():
        qualified: list[tuple[int, str]] = []
        for cid in cids:
            stats = stats_map.get(cid)
            if not stats or stats.get("hiddenSubscriberCount"):
                continue
            video_count = int(stats.get("videoCount", 0))
            sub_count = int(stats.get("subscriberCount", 0))
            if video_count >= min_videos and sub_count >= min_subs:
                qualified.append((video_count, cid))

        # Keep up to target cap per vertical, preferring more active channels (higher videoCount)
        qualified.sort(key=lambda pair: pair[0], reverse=True)
        selected = [cid for _, cid in qualified[:max_per_vertical]]
        accepted_by_vertical[vertical] = selected
        for cid in selected:
            lines.append(f"{vertical},{cid}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

    total_selected = len(lines)
    print(
        f"[OK] Discovered {len(all_candidate_ids)} unique candidate channels -> "
        f"kept {total_selected} active channels -> {out_path}"
    )
    print(
        f"     Quota calls used: search.list={search_calls}/{MAX_SEARCH_CALLS}, "
        f"channels.list={channel_calls} (est. ~{search_calls * 100 + channel_calls} units)"
    )
    for vertical, selected in accepted_by_vertical.items():
        print(f"     - {vertical:20s}: {len(selected)} selected (from {len(candidates_by_vertical[vertical])} unique)")

    return accepted_by_vertical


def main() -> None:
    discover_channels()


if __name__ == "__main__":
    main()
