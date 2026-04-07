# Kanazawa Garbage FastMCP

金沢市の町名または地区名を入力すると、5374.jp由来のJSONを取得して直近のゴミ収集予定を返す FastMCP サーバーです。

## セットアップ

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 起動

```bash
source .venv/bin/activate
python server.py
```

`FastMCP` の標準入出力サーバーとして起動します。

## MCPツール

- `get_garbage_days`
  - 引数: `town_name`
  - 任意引数: `block`, `address`
  - 例: `浅野本町`
  - 例: `暁町`, `block="1"`, `address="7"`

未登録の町名を入れた場合は、近い候補を返します。候補が複数あっても全て同じ地区に対応する場合は、候補を案内したうえでその地区のゴミ日を返します。複数地区にまたがる町名では、`block` と `address` を指定すると絞り込めます。

## 町名対応CSVの再生成

```bash
source .venv/bin/activate
python scripts/update_town_mapping.py
```

金沢市公式ページの町名一覧から [kanazawa_town_district_mapping.csv](/Users/bohemia/work/5374MCP/kanazawa_town_district_mapping.csv) を再生成します。
