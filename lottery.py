#!/usr/bin/env python3
"""
可驗證公正抽獎程式（純標準函式庫，無外部相依）

安全機制說明：
  不可偽造   - 抽獎前用 SHA-256 雜湊鎖定名單，公開承諾值，事後無法偷換名單
  不可動手腳 - 多方種子 XOR + HMAC 合併，任何一方只要種子夠隨機，結果就無法被預測
  可驗證性   - 演算法完全確定，給定相同輸入任何人都能重現完全相同的抽獎結果
  保留紀錄   - 完整 JSON 稽核紀錄，含所有輸入參數與推導過程

使用流程：
  Step 1  lottery.py setup 名單.txt              ← 鎖定名單，公開雜湊值
  Step 2  （向所有人公開名單雜湊值，供事後驗證）
  Step 3  lottery.py draw commitment_xxx.json -n 3  ← 各方輸入種子，執行抽獎
  Step 4  lottery.py verify commitment_xxx.json draw_xxx.json  ← 任何人可驗證
"""

import argparse
import hashlib
import hmac as _hmac
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path


# ─────────────────────────── 核心密碼學函式 ───────────────────────────

def sha256_hex(data: str | bytes) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def participants_canonical(participants: list[str]) -> str:
    """名單的標準化字串表示，用於雜湊計算"""
    return "\n".join(participants)


def compute_participants_hash(participants: list[str]) -> str:
    return sha256_hex(participants_canonical(participants))


def derive_final_seed(seeds: list[str], plist_hash: str) -> str:
    """
    從多方種子推導最終亂數種子。

    演算法：
      1. 每個種子分別計算 SHA-256 → 32 bytes
      2. 所有雜湊 XOR 合併 → combined_key（32 bytes）
      3. HMAC-SHA256(key=combined_key, msg=plist_hash) → final_seed

    性質：
      - 任何一方提供真正隨機種子，結果就無法被預測
      - 結果同時與名單雜湊綁定，防止事後換人
    """
    if not seeds:
        raise ValueError("至少需要一個種子")

    hashes = [hashlib.sha256(s.encode("utf-8")).digest() for s in seeds]
    combined = hashes[0]
    for h in hashes[1:]:
        combined = bytes(a ^ b for a, b in zip(combined, h))

    return _hmac.new(combined, plist_hash.encode("utf-8"), hashlib.sha256).hexdigest()


def _splitmix64(state: int) -> tuple[int, int]:
    """splitmix64 PRNG — 與 HTML 版 JavaScript 實作完全相同，結果可互相驗證。"""
    state = (state + 0x9E3779B97F4A7C15) & 0xFFFFFFFFFFFFFFFF
    z = state
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
    return state, z ^ (z >> 31)


def deterministic_draw(participants: list[str], count: int, seed_hex: str) -> list[str]:
    """
    splitmix64 Fisher-Yates shuffle。
    初始狀態：seed_hex 前 16 個字元（8 bytes）解釋為 big-endian uint64。
    與 HTML 版 JavaScript 演算法完全相同，兩者結果可互相驗證。
    """
    prng_state = int(seed_hex[:16], 16)
    pool = participants.copy()
    for i in range(len(pool) - 1, 0, -1):
        prng_state, rand_val = _splitmix64(prng_state)
        j = rand_val % (i + 1)
        pool[i], pool[j] = pool[j], pool[i]
    return pool[:count]


# ─────────────────────────── 檔案工具 ───────────────────────────

def load_participants(filepath: str) -> list[str]:
    """載入名單：每行一個名字，忽略空行與 # 開頭的註解行，自動去重"""
    lines = Path(filepath).read_text(encoding="utf-8").splitlines()
    seen, result = set(), []
    for line in lines:
        name = line.strip()
        if name and not name.startswith("#") and name not in seen:
            seen.add(name)
            result.append(name)
    return result


def write_json(path: str, data: dict) -> None:
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def read_json(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def auto_filename(prefix: str, ext: str = "json") -> str:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{prefix}_{ts}.{ext}"


# ─────────────────────────── 子命令：setup ───────────────────────────

def cmd_setup(args):
    """第一步：鎖定名單，建立承諾檔"""
    participants = load_participants(args.participants_file)
    if not participants:
        sys.exit("錯誤：參與者名單為空")

    phash = compute_participants_hash(participants)
    out = args.output or auto_filename("commitment")

    doc = {
        "phase": "setup",
        "created_at": now_iso(),
        "participants_count": len(participants),
        "participants_hash": phash,
        "participants": participants,
    }
    write_json(out, doc)

    print(f"\n承諾檔已建立：{out}")
    print(f"參與者人數：{len(participants)} 人")
    print()
    print("━" * 64)
    print("【請在抽獎前公開下方名單雜湊值，供所有人記錄備查】")
    print()
    print(f"  名單 SHA-256：{phash}")
    print()
    print("任何人在抽獎後都可以用此雜湊值確認名單未被更動。")
    print("━" * 64)


# ─────────────────────────── 子命令：draw ───────────────────────────

def cmd_draw(args):
    """第二步：各方輸入種子，執行抽獎，儲存完整稽核紀錄"""
    commitment = read_json(args.commitment_file)
    participants = commitment["participants"]
    phash = commitment["participants_hash"]

    # 驗證名單完整性
    actual_hash = compute_participants_hash(participants)
    if actual_hash != phash:
        sys.exit("錯誤：承諾檔中的名單雜湊值不符，名單可能已遭竄改！")

    count = args.count
    if count > len(participants):
        sys.exit(f"錯誤：抽獎人數 {count} 超過參與者人數 {len(participants)}")

    # 收集各方種子
    if args.seeds:
        seeds = args.seeds
    else:
        print()
        print("━" * 64)
        print("【多方種子輸入】")
        print()
        print("每位見證人依序輸入自己的隨機文字（種子），可以是任何內容。")
        print("建議事先各自想好，不讓其他人知道，現場直接輸入。")
        print("輸入完按 Enter，所有人輸入完畢後，最後留空按 Enter 結束。")
        print("━" * 64)
        seeds, i = [], 1
        while True:
            s = input(f"\n  第 {i} 方種子（留空表示完成）：").strip()
            if not s:
                if not seeds:
                    print("  至少需要輸入一個種子！")
                    continue
                break
            seeds.append(s)
            i += 1

    # 推導最終種子
    final_seed = derive_final_seed(seeds, phash)

    # 執行抽獎
    winners = deterministic_draw(participants, count, final_seed)

    # 建立稽核紀錄（種子雜湊 + 明文，明文用於事後驗證）
    record = {
        "phase": "draw",
        "drawn_at": now_iso(),
        "commitment_file": args.commitment_file,
        "participants_hash": phash,
        "participants_count": len(participants),
        "seed_count": len(seeds),
        "seed_hashes": [sha256_hex(s) for s in seeds],
        "seeds_plaintext": seeds,
        "final_seed": final_seed,
        "draw_count": count,
        "winners": winners,
        "algorithm": "XOR-HMAC-SHA256 key derivation + splitmix64 Fisher-Yates shuffle",
        "reproducible_command": (
            f"python lottery.py verify {args.commitment_file} <此檔案>"
        ),
    }

    out = args.output or auto_filename("draw")
    write_json(out, record)

    print()
    print("━" * 64)
    print(f"抽獎結果（共 {count} 名）")
    print("━" * 64)
    for i, w in enumerate(winners, 1):
        print(f"  第 {i:>2} 名：{w}")
    print("━" * 64)
    print()
    print(f"稽核紀錄已儲存：{out}")
    print(f"最終種子（公開）：{final_seed}")
    print()
    print("任何人皆可執行 verify 子命令，以相同輸入重現並驗證本次結果。")


# ─────────────────────────── 子命令：verify ───────────────────────────

def cmd_verify(args):
    """驗證抽獎紀錄的真實性與完整性"""
    commitment = read_json(args.commitment_file)
    record = read_json(args.record_file)
    errors = []

    participants = commitment["participants"]

    # 1. 承諾檔名單雜湊自洽性
    if compute_participants_hash(participants) != commitment["participants_hash"]:
        errors.append("承諾檔名單內容與其雜湊值不符（名單已遭竄改）")

    # 2. 承諾檔與抽獎紀錄名單雜湊一致性
    if commitment["participants_hash"] != record["participants_hash"]:
        errors.append("承諾檔與抽獎紀錄所記載的名單雜湊值不一致")

    # 3. 最終種子可重現性（需有明文種子）
    if "seeds_plaintext" in record:
        recomputed_seed = derive_final_seed(
            record["seeds_plaintext"], record["participants_hash"]
        )
        if recomputed_seed != record["final_seed"]:
            errors.append("依明文種子重新計算的最終種子與紀錄不符")

    # 4. 重現抽獎結果
    redrawn = deterministic_draw(participants, record["draw_count"], record["final_seed"])
    if redrawn != record["winners"]:
        errors.append("依最終種子重新抽獎的結果與紀錄不符")

    print()
    if errors:
        print("✗ 驗證失敗！")
        for e in errors:
            print(f"  • {e}")
        sys.exit(1)
    else:
        print("✓ 驗證通過")
        print(f"  名單雜湊：{record['participants_hash']}")
        print(f"  抽獎時間：{record.get('drawn_at', '未知')}")
        print(f"  種子數量：{record.get('seed_count', '未知')} 方")
        print(f"  得獎者  ：{', '.join(record['winners'])}")
        print()
        print("本次抽獎紀錄完整，未遭竄改，結果可重現。")


# ─────────────────────────── 主程式入口 ───────────────────────────

def main():
    # 確保 Windows 終端機以 UTF-8 輸出，避免中文及符號亂碼
    if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.stderr.encoding and sys.stderr.encoding.lower() not in ("utf-8", "utf8"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description="可驗證公正抽獎程式",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用流程：
  Step 1  python lottery.py setup 名單.txt
          → 鎖定名單，輸出 commitment_xxx.json，公開其中的 participants_hash

  Step 2  （向所有見證人公開名單雜湊值，讓大家記錄起來）

  Step 3  python lottery.py draw commitment_xxx.json -n 3
          → 各方依序輸入隨機種子，抽出 3 名得獎者，輸出 draw_xxx.json

  Step 4  python lottery.py verify commitment_xxx.json draw_xxx.json
          → 任何人皆可執行驗證，確認結果未被竄改且可完全重現
        """,
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("setup", help="【Step 1】鎖定名單，建立承諾檔")
    p.add_argument("participants_file", help="參與者名單（每行一個名字）")
    p.add_argument("-o", "--output", help="承諾檔輸出路徑（預設自動命名）")

    p = sub.add_parser("draw", help="【Step 3】執行抽獎")
    p.add_argument("commitment_file", help="承諾檔路徑")
    p.add_argument("-n", "--count", type=int, default=1, help="抽出人數（預設 1）")
    p.add_argument(
        "-s", "--seeds", nargs="+",
        help="各方種子，空白分隔（省略則進入互動模式）"
    )
    p.add_argument("-o", "--output", help="稽核紀錄輸出路徑（預設自動命名）")

    p = sub.add_parser("verify", help="【Step 4】驗證抽獎結果")
    p.add_argument("commitment_file", help="承諾檔路徑")
    p.add_argument("record_file", help="抽獎紀錄檔路徑")

    args = parser.parse_args()
    {"setup": cmd_setup, "draw": cmd_draw, "verify": cmd_verify}[args.cmd](args)


if __name__ == "__main__":
    main()
