from __future__ import annotations

import csv
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable

import httpx
from fastmcp import FastMCP


BASE_URL = "https://raw.githubusercontent.com/PhalanXware/scraped-5374/master/save_{area_id}.json"
CSV_PATH = Path(__file__).with_name("kanazawa_area_reverse_lookup.csv")


@dataclass(frozen=True)
class GarbageEntry:
    label: str
    category: str
    rule_and_date: str


class _ScheduleHtmlParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.current_tag: str | None = None
        self.current_classes: set[str] = set()
        self.label = ""
        self.category = ""
        self.rule_and_date = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.current_tag = tag
        attr_map = dict(attrs)
        self.current_classes = set((attr_map.get("class") or "").split())
        if tag == "img":
            self.category = (attr_map.get("alt") or "").strip()

    def handle_endtag(self, tag: str) -> None:
        if self.current_tag == tag:
            self.current_tag = None
            self.current_classes = set()

    def handle_data(self, data: str) -> None:
        text = " ".join(data.split())
        if not text:
            return
        if self.current_tag == "div" and "left-day" in self.current_classes:
            self.label += text
        elif self.current_tag == "p" and "date" in self.current_classes:
            self.rule_and_date += text


def parse_html_entries(items: Iterable[str]) -> list[GarbageEntry]:
    entries: list[GarbageEntry] = []
    for item in items:
        parser = _ScheduleHtmlParser()
        parser.feed(item)
        parser.close()
        entries.append(
            GarbageEntry(
                label=parser.label.strip(),
                category=parser.category.strip(),
                rule_and_date=parser.rule_and_date.strip(),
            )
        )
    return entries


def load_area_lookup() -> dict[str, int]:
    lookup: dict[str, int] = {}
    with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            town = (row.get("街名") or "").strip()
            area_id = (row.get("area_id") or "").strip()
            if town and area_id:
                lookup[town] = int(area_id)
    return lookup


AREA_LOOKUP = load_area_lookup()
mcp = FastMCP("kanazawa-garbage-calendar")


async def fetch_area_data(area_id: int) -> dict:
    url = BASE_URL.format(area_id=area_id)
    async with httpx.AsyncClient(timeout=20.0) as client:
        response = await client.get(url)
        response.raise_for_status()
        return response.json()


def suggest_towns(name: str, limit: int = 8) -> list[str]:
    matches = [town for town in AREA_LOOKUP if name in town]
    if matches:
        return sorted(matches)[:limit]

    folded = name.lower()
    return sorted([town for town in AREA_LOOKUP if folded in town.lower()])[:limit]


@mcp.tool()
async def get_garbage_days(town_name: str) -> str:
    """金沢市の街名から、直近のゴミ収集予定を取得して表示します。"""
    normalized = town_name.strip()
    if not normalized:
        return "街名を入力してください。"

    area_id = AREA_LOOKUP.get(normalized)
    if area_id is None:
        suggestions = suggest_towns(normalized)
        if suggestions:
            return (
                f"「{normalized}」は見つかりませんでした。"
                f"候補: {'、'.join(suggestions)}"
            )
        return f"「{normalized}」は見つかりませんでした。CSVにある街名を指定してください。"

    try:
        payload = await fetch_area_data(area_id)
    except httpx.HTTPError as exc:
        return f"データ取得に失敗しました: {exc}"

    area = payload.get("text", normalized)
    update_at = payload.get("update_at")
    html_entries = payload.get("html") or []
    entries = parse_html_entries(html_entries)

    lines = [
        f"街名: {area}",
        f"area_id: {area_id}",
        f"データ更新時刻(ms): {update_at}",
        "",
        "直近の収集予定:",
    ]

    if not entries:
        lines.append("情報が見つかりませんでした。")
    else:
        for entry in entries:
            detail = f"{entry.label}: {entry.category}"
            if entry.rule_and_date:
                detail += f" ({entry.rule_and_date})"
            lines.append(detail)

    return "\n".join(lines)


if __name__ == "__main__":
    mcp.run()
