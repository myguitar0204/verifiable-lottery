# 可驗證公正抽獎系統 (Verifiable Lottery)

> 利用密碼學承諾與多方種子，讓抽獎結果**不可偽造、不可動手腳、可重現驗證**。

🌐 **線上展示**：<https://myguitar0204.github.io/verifiable-lottery/>

---

## 為什麼需要這個系統？

傳統抽獎常被質疑：
- 主辦方是否偷改名單？
- 中獎名單是不是事後「橋」出來的？
- 程式碼到底有沒有黑箱操作？

本系統用三道密碼學機制解決上述疑慮：

| 機制 | 解決的問題 |
|------|------------|
| **SHA-256 名單承諾** | 抽獎前公開名單雜湊值，事後任何竄改都會被驗證出來 |
| **多方種子 XOR + HMAC** | 任一見證人都能貢獻隨機性，沒有任何單一方能操控結果 |
| **splitmix64 確定性洗牌** | 只要種子相同，任何人都能跑出完全一樣的得獎名單 |

---

## 兩種使用方式

| 介面 | 檔案 | 適用情境 |
|------|------|----------|
| 🌐 **網頁版** | `index.html` | 一般使用者、現場直播抽獎、零安裝 |
| 💻 **命令列版** | `lottery.py` | 工程師、自動化流程、Python 3.10+ 純標準函式庫 |

**兩者使用完全相同的演算法**，產出的 JSON 檔可以互相驗證 —— 在網頁抽完獎後，主辦方可以用 Python 重算一遍；或反之。

---

## 三步驟流程

### Step 1 — 鎖定名單（Setup）

抽獎前公開承諾。產出 `commitment_xxx.json`，內含名單與其 SHA-256 雜湊值。

```bash
python lottery.py setup participants.txt
```

主辦方應於抽獎前公開雜湊值（例如貼在群組、寄信存證），事後任何修改名單都會導致雜湊值對不上。

### Step 2 — 執行抽獎（Draw）

收集多位見證人的隨機種子（任意文字皆可），計算最終種子並執行確定性洗牌。

```bash
python lottery.py draw commitment_xxx.json -n 3 -s "種子A" "種子B" "種子C"
```

產出 `draw_xxx.json`，包含所有種子明文、最終種子、得獎名單與演算法說明。

### Step 3 — 驗證結果（Verify）

任何第三方都可以拿兩份 JSON 獨立驗證：

```bash
python lottery.py verify commitment_xxx.json draw_xxx.json
```

或在網頁版的「步驟三」上傳兩份 JSON，瀏覽器會獨立重算一次並比對結果。

---

## 演算法說明

```
participants_hash  = SHA256(participants.join('\n'))
seed_i_hash        = SHA256(seed_i)                    ← 每個種子各自雜湊
combined_key       = XOR(seed_1_hash, seed_2_hash, …)  ← 逐 byte XOR
final_seed         = HMAC-SHA256(key=combined_key, msg=participants_hash)
prng_state         = final_seed 前 8 bytes → uint64 (big-endian)
winners            = splitmix64 Fisher-Yates 洗牌 → 取前 N 名
```

### 為什麼這樣設計？

- **逐個種子先雜湊再 XOR**：避免「最後加入種子的人」可以選擇種子操控結果（[adaptive adversary 攻擊](https://en.wikipedia.org/wiki/Commitment_scheme)）
- **用名單雜湊當 HMAC 訊息**：把名單繫結進最終種子，名單一改種子就變
- **splitmix64 + Fisher-Yates**：跨語言實作相容、確定性、$O(n)$ 時間複雜度

實測 2 萬人名單在瀏覽器內抽獎 < 5 ms。

---

## 網頁版功能特色

- ✅ **零依賴**：單一 HTML 檔，離線可用，可直接 email 寄出
- 🎨 **客製化**：自訂活動名稱、副標題、Logo、色彩主題
- 📊 **CSV 多欄位支援**：上傳 CSV 自動偵測欄位，可選擇用哪一欄當抽獎對象
- 🔍 **即時雜湊**：貼上名單即時計算 SHA-256
- 📥 **JSON 匯出**：承諾檔與稽核紀錄都可下載保存
- ✓ **獨立驗證**：可載入別人產出的 JSON 進行驗證

---

## 檔案結構

```
verifiable-lottery/
├── index.html              # 網頁版（單一檔案，零依賴）
├── lottery.py              # CLI 版（Python 3.10+，純標準函式庫）
├── participants_example.txt # 範例名單（小型）
├── participants_1000.txt    # 壓力測試用 1000 人名單
├── 使用說明書.html          # 詳細使用說明
└── CLAUDE.md               # 開發筆記（演算法細節、跨語言驗證方式）
```

---

## 名單檔案格式

純文字檔，每行一個姓名：

```
# 開頭為註解，會被忽略
王小明
李美玲
張建國
# 空行也會被忽略
陳大華
```

- UTF-8 編碼
- 重複姓名自動去重
- 無人數上限

CSV 檔則由網頁版自動偵測欄位並提供下拉選單選擇。

---

## 跨語言驗證範例

確認 Python 與 JavaScript 兩端結果完全一致：

```powershell
# Windows PowerShell 需先設定編碼
$env:PYTHONIOENCODING = "utf-8"

# Python 端產出
python lottery.py setup participants_example.txt -o _test_cmt.json
python lottery.py draw _test_cmt.json -n 3 -s "測試種子" -o _test_draw.json

# 在網頁版「步驟三」上傳這兩個 JSON 進行驗證
# 結果應顯示「驗證通過」
```

---

## 授權與貢獻

歡迎 issue 與 PR。若用於正式抽獎活動，建議：
1. 於抽獎前數天公開承諾檔雜湊值
2. 邀請 3 名以上獨立見證人各自貢獻種子
3. 抽獎後完整公開 `draw_xxx.json`，讓任何人都能驗證

---

🤖 本專案部分內容由 [Claude Code](https://claude.com/claude-code) 協力產出
