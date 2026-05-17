"""
migrate_vocab.py
────────────────
Bước 1: Trích xuất VOCAB dict từ app.py → ghi field "vocab" vào kanji_train_v2.json.
Chạy script này TRƯỚC generate_vocab.py.

Cách dùng:
    python migrate_vocab.py
"""

import json, re, ast
from pathlib import Path

APP_PY   = Path("app.py")
JSON_IN  = Path("kanji_train_v2.json")
JSON_OUT = Path("kanji_train_v2.json")   # ghi đè luôn (backup trước nếu cần)

# ── 1. Trích VOCAB dict từ app.py ─────────────────────────────────────────────
print("Đọc app.py ...")
src = APP_PY.read_text(encoding="utf-8")

m = re.search(r'(VOCAB\s*=\s*\{)', src)
if not m:
    raise SystemExit("Không tìm thấy VOCAB dict trong app.py")

start = m.start(1)
# Tìm dấu } đóng bằng cách đếm ngoặc
depth = 0
end   = start
for i, ch in enumerate(src[start:], start):
    if ch == '{': depth += 1
    elif ch == '}':
        depth -= 1
        if depth == 0:
            end = i + 1
            break

vocab_src = src[start:end]
# Bỏ comment #── ... ──
vocab_src = re.sub(r'#[^\n]*', '', vocab_src)

# Eval an toàn
local = {}
exec(vocab_src, {}, local)          # VOCAB = {...}
VOCAB: dict = local["VOCAB"]

print(f"Trích được vocab cho {len(VOCAB)} kanji từ app.py")

# ── 2. Load JSON ───────────────────────────────────────────────────────────────
print("Đọc kanji_train_v2.json ...")
records = json.loads(JSON_IN.read_text(encoding="utf-8"))

# ── 3. Ghi vocab vào từng record ──────────────────────────────────────────────
updated = 0
for r in records:
    k = r["kanji"]
    if k in VOCAB:
        # Chuyển tuple (word, reading, nghia_viet) → dict
        r["vocab"] = [
            {"word": w, "reading": rd, "nghia_viet": nv}
            for w, rd, nv in VOCAB[k]
        ]
        updated += 1

print(f"Đã ghi vocab vào {updated} / {len(records)} kanji")

# ── 4. Lưu lại ────────────────────────────────────────────────────────────────
JSON_OUT.write_text(
    json.dumps(records, ensure_ascii=False, indent=2),
    encoding="utf-8"
)
print(f"✅ Đã lưu: {JSON_OUT}  ({JSON_OUT.stat().st_size // 1024} KB)")
print()
missing = [r["kanji"] for r in records if not r.get("vocab")]
print(f"Còn {len(missing)} kanji chưa có vocab → chạy generate_vocab.py tiếp theo")
