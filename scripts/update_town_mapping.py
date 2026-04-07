from __future__ import annotations

import csv
from html.parser import HTMLParser
from pathlib import Path

import httpx


SOURCE_URL = "https://www4.city.kanazawa.lg.jp/soshikikarasagasu/gomigenryosuishinka/gyomuannai/1/3/2/3682.html"
ROOT = Path(__file__).resolve().parent.parent
AREA_CSV_PATH = ROOT / "kanazawa_area_reverse_lookup.csv"
OUTPUT_CSV_PATH = ROOT / "kanazawa_town_district_mapping.csv"


class TableRowParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_table = False
        self.in_row = False
        self.in_cell = False
        self.cell_parts: list[str] = []
        self.current_row: list[str] = []
        self.rows: list[list[str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            self.in_table = True
        elif self.in_table and tag == "tr":
            self.in_row = True
            self.current_row = []
        elif self.in_row and tag in {"td", "th"}:
            self.in_cell = True
            self.cell_parts = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "table" and self.in_table:
            self.in_table = False
        elif tag == "tr" and self.in_row:
            self.in_row = False
            if self.current_row:
                self.rows.append(self.current_row)
        elif tag in {"td", "th"} and self.in_cell:
            self.in_cell = False
            self.current_row.append(" ".join("".join(self.cell_parts).split()))

    def handle_data(self, data: str) -> None:
        if self.in_cell:
            self.cell_parts.append(data)


def normalize_name(value: str) -> str:
    return (
        value.strip()
        .replace("　", "")
        .replace(" ", "")
        .replace("ヶ", "ケ")
        .replace("斎", "斉")
        .replace("（(注意)実際の地区とは異なります）", "")
    )


def load_area_lookup() -> dict[str, tuple[str, int]]:
    lookup: dict[str, tuple[str, int]] = {}
    with AREA_CSV_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            district_name = (row.get("街名") or "").strip()
            area_id = (row.get("area_id") or "").strip()
            if district_name and area_id:
                lookup[normalize_name(district_name)] = (district_name, int(area_id))
    return lookup


def scrape_town_rows() -> list[tuple[str, str, str, str]]:
    html = httpx.get(SOURCE_URL, timeout=20.0).text
    parser = TableRowParser()
    parser.feed(html)
    parser.close()

    results: list[tuple[str, str, str, str]] = []
    current_town = ""

    for row in parser.rows:
        if row == ["町名", "街区", "番号・番地", "校下・地区"]:
            current_town = ""
            continue
        if len(row) == 4:
            current_town, block, address_rule, district_name = row
        elif len(row) == 3 and current_town:
            block, address_rule, district_name = row
        else:
            continue

        results.append((current_town.strip(), block.strip(), address_rule.strip(), district_name.strip()))

    return results


def main() -> None:
    area_lookup = load_area_lookup()
    rows = scrape_town_rows()

    with OUTPUT_CSV_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["town_name", "block", "address_rule", "district_name", "area_id"])

        for town_name, block, address_rule, district_name in rows:
            normalized_district = normalize_name(district_name)
            if normalized_district not in area_lookup:
                raise KeyError(f"district not found in area CSV: {district_name}")
            canonical_name, area_id = area_lookup[normalized_district]
            writer.writerow([town_name, block, address_rule, canonical_name, area_id])

    print(f"Wrote {OUTPUT_CSV_PATH}")


if __name__ == "__main__":
    main()
