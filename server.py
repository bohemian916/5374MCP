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
TOWN_MAPPING_CSV_PATH = Path(__file__).with_name("kanazawa_town_district_mapping.csv")


@dataclass(frozen=True)
class GarbageEntry:
    label: str
    category: str
    rule_and_date: str


@dataclass(frozen=True)
class TownRule:
    town_name: str
    block: str
    address_rule: str
    district_name: str
    area_id: int

    @property
    def has_conditions(self) -> bool:
        return bool(self.block or self.address_rule)

    def describe(self) -> str:
        parts = []
        if self.block:
            parts.append(f"街区: {self.block}")
        if self.address_rule:
            parts.append(f"番号・番地: {self.address_rule}")
        if parts:
            return f"{self.district_name} ({', '.join(parts)})"
        return self.district_name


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
                lookup[normalize_name(town)] = int(area_id)
    return lookup


def load_area_names() -> dict[int, str]:
    names: dict[int, str] = {}
    with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            town = (row.get("街名") or "").strip()
            area_id = (row.get("area_id") or "").strip()
            if town and area_id:
                names[int(area_id)] = town
    return names


def load_town_rules() -> dict[str, list[TownRule]]:
    if not TOWN_MAPPING_CSV_PATH.exists():
        return {}

    lookup: dict[str, list[TownRule]] = {}
    with TOWN_MAPPING_CSV_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            town_name = (row.get("town_name") or "").strip()
            block = (row.get("block") or "").strip()
            address_rule = (row.get("address_rule") or "").strip()
            district_name = (row.get("district_name") or "").strip()
            area_id = (row.get("area_id") or "").strip()
            if not town_name or not district_name or not area_id:
                continue
            key = normalize_name(town_name)
            lookup.setdefault(key, []).append(
                TownRule(
                    town_name=town_name,
                    block=block,
                    address_rule=address_rule,
                    district_name=district_name,
                    area_id=int(area_id),
                )
            )
    return lookup


def normalize_name(value: str) -> str:
    return (
        value.strip()
        .replace("　", "")
        .replace(" ", "")
        .replace("ヶ", "ケ")
        .replace("斎", "斉")
        .replace("（(注意)実際の地区とは異なります）", "")
    )


AREA_LOOKUP = load_area_lookup()
AREA_NAMES = load_area_names()
TOWN_RULES = load_town_rules()
mcp = FastMCP("kanazawa-garbage-calendar")


async def fetch_area_data(area_id: int) -> dict:
    url = BASE_URL.format(area_id=area_id)
    async with httpx.AsyncClient(timeout=20.0) as client:
        response = await client.get(url)
        response.raise_for_status()
        return response.json()


def suggest_towns(name: str, limit: int = 8) -> list[str]:
    normalized = normalize_name(name)
    candidates = set(AREA_NAMES.values())
    for rules in TOWN_RULES.values():
        candidates.update(rule.town_name for rule in rules)

    matches = [town for town in candidates if normalized in normalize_name(town)]
    if matches:
        return sorted(matches)[:limit]

    folded = normalized.lower()
    return sorted([town for town in candidates if folded in normalize_name(town).lower()])[:limit]


def resolve_suggested_area_id(candidates: list[str]) -> tuple[int | None, str | None]:
    area_ids: set[int] = set()
    for candidate in candidates:
        area_id, _ = resolve_area_candidates(candidate)
        if area_id is None:
            return None, None
        area_ids.add(area_id)

    if len(area_ids) != 1:
        return None, None

    area_id = next(iter(area_ids))
    message = "候補は複数ありますが、すべて同じ地区に対応しています。\n"
    message += f"候補: {'、'.join(candidates)}"
    return area_id, message


def extract_first_number(value: str) -> int | None:
    digits = []
    for char in value:
        if char.isdigit():
            digits.append(char)
        elif digits:
            break
    if not digits:
        return None
    return int("".join(digits))


def matches_numeric_rule(value: str, rule: str) -> bool:
    number = extract_first_number(value)
    if number is None:
        return normalize_name(value) == normalize_name(rule)

    normalized_rule = rule.replace(" ", "")
    if "から" in normalized_rule:
        start_text, end_text = normalized_rule.split("から", 1)
        start = extract_first_number(start_text)
        end = extract_first_number(end_text)
        if start is None:
            return False
        if end is None:
            return number >= start
        return start <= number <= end

    if "、" in normalized_rule:
        return any(matches_numeric_rule(value, part) for part in normalized_rule.split("、"))

    exact = extract_first_number(normalized_rule)
    return exact == number if exact is not None else normalize_name(value) == normalize_name(rule)


def rule_matches(value: str, rule: str) -> bool:
    if not rule:
        return True
    if not value:
        return False
    if any(char.isdigit() for char in rule):
        return matches_numeric_rule(value, rule)
    normalized_value = normalize_name(value)
    normalized_rule = normalize_name(rule)
    return normalized_value == normalized_rule or normalized_value in normalized_rule or normalized_rule in normalized_value


def build_grouped_rule_lines(grouped: dict[int, list[TownRule]]) -> list[str]:
    lines: list[str] = []
    for area_id in sorted(grouped):
        district_name = AREA_NAMES.get(area_id, grouped[area_id][0].district_name)
        lines.append(f"- {district_name} (area_id: {area_id})")
        for rule in grouped[area_id][:5]:
            if rule.has_conditions:
                lines.append(f"  - {rule.describe()}")
        if len(grouped[area_id]) > 5:
            lines.append("  - ほかにも条件があります")
    return lines


def resolve_area_candidates(name: str, block: str = "", address: str = "") -> tuple[int | None, str | None]:
    normalized = normalize_name(name)

    direct_area_id = AREA_LOOKUP.get(normalized)
    if direct_area_id is not None:
        return direct_area_id, None

    rules = TOWN_RULES.get(normalized, [])
    if not rules:
        return None, None

    if block or address:
        filtered = [
            rule
            for rule in rules
            if rule_matches(block, rule.block) and rule_matches(address, rule.address_rule)
        ]
        if filtered:
            rules = filtered
        else:
            return None, f"「{name.strip()}」に対して、指定された街区・番号条件に一致する地区が見つかりませんでした。"

    unique_area_ids = sorted({rule.area_id for rule in rules})
    if len(unique_area_ids) == 1:
        if len(rules) > 1 and any(rule.has_conditions for rule in rules):
            grouped = {unique_area_ids[0]: rules}
            lines = [f"「{name.strip()}」には複数の条件がありますが、すべて同じ地区に対応しています。"]
            lines.extend(build_grouped_rule_lines(grouped))
            lines.append("")
            return unique_area_ids[0], "\n".join(lines)
        return unique_area_ids[0], None

    grouped: dict[int, list[TownRule]] = {}
    for rule in rules:
        grouped.setdefault(rule.area_id, []).append(rule)

    lines = [f"「{name.strip()}」は複数の地区にまたがっています。"]
    lines.extend(build_grouped_rule_lines(grouped))
    lines.append("必要なら `block` と `address` を指定して絞り込んでください。")
    return None, "\n".join(lines)


@mcp.tool()
async def get_garbage_days(town_name: str, block: str = "", address: str = "") -> str:
    """金沢市の町名または地区名から、直近のゴミ収集予定を取得して表示します。"""
    normalized = town_name.strip()
    if not normalized:
        return "街名を入力してください。"

    area_id, resolution_message = resolve_area_candidates(normalized, block=block.strip(), address=address.strip())
    if area_id is None:
        if resolution_message:
            return resolution_message
        suggestions = suggest_towns(normalized)
        if suggestions:
            suggested_area_id, suggestion_message = resolve_suggested_area_id(suggestions)
            if suggested_area_id is not None:
                area_id = suggested_area_id
                resolution_message = f"「{normalized}」は見つかりませんでした。\n{suggestion_message}"
            else:
                return (
                    f"「{normalized}」は見つかりませんでした。"
                    f"候補: {'、'.join(suggestions)}"
                )
        if area_id is None:
            return f"「{normalized}」は見つかりませんでした。CSVにある街名を指定してください。"

    try:
        payload = await fetch_area_data(area_id)
    except httpx.HTTPError as exc:
        return f"データ取得に失敗しました: {exc}"

    area = payload.get("text", normalized)
    update_at = payload.get("update_at")
    html_entries = payload.get("html") or []
    entries = parse_html_entries(html_entries)

    lines = []
    if resolution_message:
        lines.extend([resolution_message.rstrip(), ""])

    lines.extend(
        [
            f"街名: {area}",
            f"area_id: {area_id}",
            f"データ更新時刻(ms): {update_at}",
            "",
            "直近の収集予定:",
        ]
    )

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
