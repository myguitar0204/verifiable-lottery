# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 專案概述

可驗證公正抽獎系統：利用密碼學（SHA-256 承諾、多方種子 XOR+HMAC、splitmix64 PRNG）確保抽獎不可偽造、不可動手腳、可重現驗證。

兩個使用介面共用同一套演算法，產出的 JSON 檔案可以互相驗證：

- `lottery.py` — 命令列版（Python 3.10+，純標準函式庫）
- `index.html` — 網頁版（單一 HTML 檔案，零依賴，離線執行）

## 執行指令

Windows PowerShell 執行前需設定編碼：

```powershell
$env:PYTHONIOENCODING = "utf-8"
```

三個子命令：

```powershell
python lottery.py setup participants.txt          # 鎖定名單 → commitment_xxx.json
python lottery.py draw commitment_xxx.json -n 3   # 執行抽獎 → draw_xxx.json（互動模式）
python lottery.py draw commitment_xxx.json -n 3 -s "種子A" "種子B"  # 非互動模式
python lottery.py verify commitment_xxx.json draw_xxx.json           # 驗證
```

## 演算法（Python 與 JS 必須保持完全一致）

這是維護時最關鍵的約束：`lottery.py` 和 `index.html` 內的演算法必須產生完全相同的結果。

```
participants_hash  = SHA256(participants.join('\n'))
seed_i_hash        = SHA256(seed_i)                    ← 每個種子各自雜湊
combined_key       = XOR(seed_1_hash, seed_2_hash, …)  ← 逐 byte XOR
final_seed         = HMAC-SHA256(key=combined_key, msg=participants_hash)
prng_state         = final_seed 前 8 bytes → uint64（big-endian）
shuffle            = splitmix64 Fisher-Yates（從尾端往前）
```

### splitmix64 核心（兩邊必須完全相同）

Python（`lottery.py:69-75`）：
```python
state = (state + 0x9E3779B97F4A7C15) & 0xFFFFFFFFFFFFFFFF
z = state
z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
return state, z ^ (z >> 31)
```

JavaScript（`index.html` 的 `sm64` 函式）：
```javascript
state = BigInt.asUintN(64, state + 0x9E3779B97F4A7C15n);
// 其餘相同，但用 BigInt.asUintN(64, ...) 取代 & 0xFFFFFFFFFFFFFFFF
```

修改任何一邊的 PRNG 或洗牌邏輯，都必須同步更新另一邊並執行跨語言驗證。

## JSON 資料格式

### commitment_xxx.json
```json
{
  "phase": "setup",
  "created_at": "<ISO 8601 UTC>",
  "participants_count": 1000,
  "participants_hash": "<SHA-256 hex>",
  "participants": ["王小明", "…"]
}
```

### draw_xxx.json
```json
{
  "phase": "draw",
  "drawn_at": "<ISO 8601 UTC>",
  "participants_hash": "<SHA-256 hex>",
  "seed_count": 3,
  "seed_hashes": ["<SHA-256>", "…"],
  "seeds_plaintext": ["種子1", "…"],
  "final_seed": "<HMAC-SHA256 hex>",
  "draw_count": 3,
  "winners": ["王小明", "…"],
  "algorithm": "XOR-HMAC-SHA256 key derivation + splitmix64 Fisher-Yates shuffle"
}
```

## 名單檔案格式

- 每行一個姓名，`#` 開頭為註解，空行略過，重複姓名自動去重
- 必須 UTF-8 編碼
- 無人數上限（2 萬人實測 < 5 ms）

## 跨語言驗證測試方式

修改演算法後，用 Node.js 快速驗證兩邊結果是否一致：

```powershell
# Python 端產出 final_seed 與 winners
python lottery.py setup participants_example.txt -o _test_cmt.json
python lottery.py draw _test_cmt.json -n 3 -s "測試種子" -o _test_draw.json

# Node.js 端用同樣輸入重算，比對結果
node -e "/* 貼入 index.html 的 deriveFinalSeed + deterministicDraw 邏輯驗算 */"

Remove-Item _test_cmt.json, _test_draw.json
```
