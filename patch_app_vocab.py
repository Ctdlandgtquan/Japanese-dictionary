"""
patch_app_vocab.py
──────────────────
Cập nhật app.py để đọc vocab từ kanji_train_v2.json thay vì hardcode dict.
Chạy SAU khi đã chạy migrate_vocab.py + generate_vocab_groq.py.

Cách dùng:
    python patch_app_vocab.py
"""

import re, shutil
from pathlib import Path

APP_PY = Path("app.py")
if not APP_PY.exists():
    raise SystemExit("Không tìm thấy app.py — chạy script này cùng thư mục với app.py")

# Backup
backup = Path("app_backup.py")
shutil.copy(APP_PY, backup)
print(f"✅ Backup → {backup}")

src = APP_PY.read_text(encoding="utf-8")

# ── 1. Tìm và xóa VOCAB = { ... } ────────────────────────────────────────────
m = re.search(r'(# ── VOCAB DB[^\n]*\n(?:#[^\n]*\n)*VOCAB\s*=\s*\{|VOCAB\s*=\s*\{)', src)
if not m:
    print("ℹ️  Không tìm thấy VOCAB dict — có thể đã patch rồi, bỏ qua bước này.")
else:
    # Tìm đoạn comment trước VOCAB (nếu có) để xóa cả block
    block_start = src.rfind('\n', 0, m.start()) + 1

    # Đếm ngoặc để tìm điểm kết thúc
    brace_start = src.find('{', m.start())
    depth = 0
    block_end = brace_start
    for idx, ch in enumerate(src[brace_start:], brace_start):
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                block_end = idx + 1
                break

    removed_len = block_end - block_start
    src = (
        src[:block_start]
        + "# Vocab đã chuyển sang kanji_train_v2.json — xem generate_vocab_groq.py\n"
        + src[block_end:].lstrip('\n')
    )
    print(f"✅ Đã xóa VOCAB dict ({removed_len:,} ký tự)")

# ── 2. Thay thế hàm get_vocab() ──────────────────────────────────────────────
# Tìm def get_vocab(...): ... (hết khi gặp def hoặc # ══ ở cột 0)
gv_match = re.search(r'def get_vocab\(.*?\n(?:(?!^def |^# ══).)*', src, re.DOTALL | re.MULTILINE)

NEW_GET_VOCAB = '''def get_vocab(k):
    """Đọc vocab từ field 'vocab' trong JSON db."""
    raw = db.get(k, {}).get("vocab") or []
    result = []
    for v in raw:
        if isinstance(v, dict):
            result.append((v.get("word",""), v.get("reading",""), v.get("nghia_viet","")))
        elif isinstance(v, (list, tuple)) and len(v) >= 3:
            result.append((str(v[0]), str(v[1]), str(v[2])))
    return result

'''

if gv_match:
    src = src[:gv_match.start()] + NEW_GET_VOCAB + src[gv_match.end():]
    print("✅ Đã cập nhật get_vocab()")
else:
    # Tìm kiểu VOCAB.get(k, []) dùng trực tiếp
    src = re.sub(r'VOCAB\.get\((\w+),\s*\[\]\)', r'get_vocab(\1)', src)
    src = re.sub(r'VOCAB\[(\w+)\]', r'get_vocab(\1)', src)
    # Chèn hàm get_vocab vào sau load_data
    insert_after = src.find('\ndb, hv_idx')
    if insert_after > 0:
        src = src[:insert_after] + '\n' + NEW_GET_VOCAB + src[insert_after:]
        print("✅ Đã chèn get_vocab() mới vào app.py")
    else:
        print("⚠️  Không tự patch được get_vocab — thêm tay theo hướng dẫn bên dưới")

# ── 3. Lưu ────────────────────────────────────────────────────────────────────
APP_PY.write_text(src, encoding="utf-8")
print(f"✅ Đã lưu {APP_PY}")
print()
print("Kiểm tra: streamlit run app.py")
print()
print("─" * 50)
print("Nếu app lỗi, hãy sửa tay hàm get_vocab() trong app.py thành:")
print("""
def get_vocab(k):
    raw = db.get(k, {}).get("vocab") or []
    result = []
    for v in raw:
        if isinstance(v, dict):
            result.append((v.get("word",""), v.get("reading",""), v.get("nghia_viet","")))
    return result
""")
