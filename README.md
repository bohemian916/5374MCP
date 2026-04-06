# Kanazawa Garbage FastMCP

金沢市の街名を入力すると、5374.jp由来のJSONを取得して直近のゴミ収集予定を返す FastMCP サーバーです。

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
  - 例: `浅野町`

未登録の街名を入れた場合は、近い候補を返します。
