"""
build_vocab_jmdict.py
─────────────────────
Tự động tải JMdict + ghép từ vựng vào kanji_train_v2.json.
Chạy OFFLINE sau lần tải đầu tiên. Không cần API key, không rate limit.

Cách dùng:
    pip install requests
    python build_vocab_jmdict.py

Lần đầu: tải JMdict_e.gz (~10MB) → giải nén → parse → ghép vào JSON
Lần sau:  dùng file đã cache, xử lý trong vài giây

Kết quả: kanji_train_v2.json có field "vocab" cho mỗi kanji,
          mỗi từ gồm: word, reading, nghia_viet (dịch từ English)
"""

import json, gzip, re, os, sys
from pathlib import Path
from xml.etree import ElementTree as ET
from collections import defaultdict

# ── Config ────────────────────────────────────────────────────────────────────
JSON_PATH    = Path("kanji_train_v2.json")
JMDICT_GZ    = Path("JMdict_e.gz")          # cache sau khi tải
JMDICT_URL   = "http://ftp.edrdg.org/pub/Nihongo/JMdict_e.gz"
MAX_VOCAB    = 15   # tối đa bao nhiêu từ mỗi kanji
MIN_FREQ_TAG = {"news1","news2","ichi1","ichi2","spec1","spec2","gai1"}  # tag phổ biến

# Bảng dịch nghĩa Anh → Việt cho các từ cực phổ biến (bổ sung thêm tùy ý)
EN_VI_PATCH = {
    "one": "một", "two": "hai", "three": "ba", "four": "bốn", "five": "năm",
    "six": "sáu", "seven": "bảy", "eight": "tám", "nine": "chín", "ten": "mười",
    "person": "người", "day": "ngày", "month": "tháng", "year": "năm",
    "water": "nước", "fire": "lửa", "tree": "cây", "mountain": "núi",
    "river": "sông", "sun": "mặt trời", "moon": "mặt trăng", "sky": "bầu trời",
    "rain": "mưa", "flower": "hoa", "big": "to, lớn", "small": "nhỏ",
    "new": "mới", "old": "cũ", "long": "dài", "short": "ngắn",
    "high": "cao", "low": "thấp", "good": "tốt", "bad": "xấu, tệ",
    "white": "trắng", "black": "đen", "red": "đỏ", "blue": "xanh",
    "Japan": "Nhật Bản", "country": "đất nước", "language": "ngôn ngữ",
    "school": "trường học", "student": "học sinh, sinh viên",
    "teacher": "giáo viên", "friend": "bạn bè", "family": "gia đình",
    "father": "cha", "mother": "mẹ", "child": "trẻ em, con",
    "man": "đàn ông, nam", "woman": "phụ nữ, nữ", "eat": "ăn", "drink": "uống",
    "go": "đi", "come": "đến", "see": "thấy, xem", "hear": "nghe",
    "speak": "nói", "read": "đọc", "write": "viết", "buy": "mua",
    "sell": "bán", "work": "làm việc", "study": "học", "play": "chơi",
    "money": "tiền", "time": "thời gian", "place": "nơi chốn",
    "thing": "thứ, vật", "way": "đường, cách", "heart": "tim, lòng",
    "hand": "tay", "eye": "mắt", "mouth": "miệng", "foot": "chân",
    "head": "đầu", "body": "cơ thể", "life": "cuộc sống", "death": "cái chết",
    "love": "tình yêu", "peace": "hòa bình", "war": "chiến tranh",
}

# ── Bước 1: Tải JMdict ────────────────────────────────────────────────────────
def download_jmdict():
    if JMDICT_GZ.exists():
        print(f"✅ Dùng file cache: {JMDICT_GZ} ({JMDICT_GZ.stat().st_size // 1024} KB)")
        return

    print("📥 Đang tải JMdict_e.gz (~10MB) ...")
    try:
        import requests
        r = requests.get(JMDICT_URL, stream=True, timeout=60)
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        downloaded = 0
        with open(JMDICT_GZ, "wb") as f:
            for chunk in r.iter_content(65536):
                f.write(chunk)
                downloaded += len(chunk)
                if total:
                    pct = downloaded * 100 // total
                    print(f"\r   {pct}% ({downloaded // 1024} KB)", end="", flush=True)
        print(f"\n✅ Đã tải: {JMDICT_GZ} ({JMDICT_GZ.stat().st_size // 1024} KB)")
    except ImportError:
        # Fallback dùng urllib
        import urllib.request
        def progress(count, block, total):
            pct = min(count * block * 100 // total, 100) if total else 0
            print(f"\r   {pct}%", end="", flush=True)
        urllib.request.urlretrieve(JMDICT_URL, JMDICT_GZ, reporthook=progress)
        print(f"\n✅ Đã tải: {JMDICT_GZ}")

# ── Bước 2: Parse JMdict XML ──────────────────────────────────────────────────
def parse_jmdict() -> dict[str, list[dict]]:
    """
    Trả về: {kanji_char: [{"word","reading","meaning_en","freq"}, ...]}
    Chỉ lấy entry CÓ chứa ít nhất 1 kanji trong từ điển.
    """
    print("🔍 Parse JMdict XML ...", flush=True)

    with gzip.open(JMDICT_GZ, "rb") as f:
        tree = ET.parse(f)
    root = tree.getroot()

    # Map: mỗi kanji character → list entry liên quan
    kanji_to_entries: dict[str, list] = defaultdict(list)

    total_entries = 0
    for entry in root.findall("entry"):
        total_entries += 1

        # Lấy tất cả dạng viết có kanji (k_ele)
        k_eles = [ke.findtext("keb", "") for ke in entry.findall("k_ele")]
        if not k_eles:
            continue  # bỏ qua entry chỉ có kana

        # Lấy reading đầu tiên (r_ele → reb)
        readings = [re_el.findtext("reb", "") for re_el in entry.findall("r_ele")]
        reading = readings[0] if readings else ""

        # Lấy nghĩa tiếng Anh (sense → gloss, xml:lang không có = English)
        meanings_en = []
        freq_tags   = set()
        for sense in entry.findall("sense"):
            for gloss in sense.findall("gloss"):
                lang = gloss.get("{http://www.w3.org/XML/1998/namespace}lang", "eng")
                if lang == "eng":
                    txt = (gloss.text or "").strip()
                    if txt:
                        meanings_en.append(txt)
            # Thu thập freq tag
            for misc in sense.findall("misc"):
                freq_tags.add(misc.text or "")

        # Freq từ ke_pri / re_pri
        for ke in entry.findall("k_ele"):
            for pri in ke.findall("ke_pri"):
                freq_tags.add(pri.text or "")
        for re_el in entry.findall("r_ele"):
            for pri in re_el.findall("re_pri"):
                freq_tags.add(pri.text or "")

        if not meanings_en:
            continue

        meaning_en = "; ".join(meanings_en[:3])  # tối đa 3 nghĩa
        is_common  = bool(freq_tags & MIN_FREQ_TAG)
        freq_score = len(freq_tags & MIN_FREQ_TAG)  # dùng để sort

        # Ghép vào từng kanji character xuất hiện trong word
        for word in k_eles:
            seen_chars = set()
            for ch in word:
                if "\u4e00" <= ch <= "\u9fff" and ch not in seen_chars:
                    seen_chars.add(ch)
                    kanji_to_entries[ch].append({
                        "word":       word,
                        "reading":    reading,
                        "meaning_en": meaning_en,
                        "is_common":  is_common,
                        "freq_score": freq_score,
                        "word_len":   len(word),
                    })

    print(f"   → Đã parse {total_entries:,} entry, tìm thấy từ cho {len(kanji_to_entries):,} kanji ký tự")
    return kanji_to_entries

# ── Bước 3: Dịch nghĩa Anh → Việt ───────────────────────────────────────────
def translate_meaning(en: str) -> str:
    """
    Dịch đơn giản: thay từ khóa đã biết, giữ nguyên phần còn lại.
    Nghĩa Việt sẽ được cải thiện dần khi bổ sung EN_VI_PATCH.
    """
    # Thử tìm match trực tiếp
    lower = en.lower().strip().rstrip(".")
    if lower in EN_VI_PATCH:
        return EN_VI_PATCH[lower]

    # Thay từng từ khóa
    result = en
    for en_word, vi_word in EN_VI_PATCH.items():
        pattern = r'\b' + re.escape(en_word) + r'\b'
        result = re.sub(pattern, vi_word, result, flags=re.IGNORECASE)

    # Nếu không dịch được gì, giữ tiếng Anh (vẫn có ích)
    return result

# ── Bước 4: Chọn vocab tốt nhất cho mỗi kanji ────────────────────────────────
def pick_best_vocab(entries: list[dict], max_count: int) -> list[dict]:
    """
    Ưu tiên:
    1. Từ phổ biến (is_common)
    2. Từ ngắn (2-4 chữ) — dễ học hơn
    3. Không trùng lặp word
    """
    seen_words = set()
    scored = []
    for e in entries:
        if e["word"] in seen_words:
            continue
        seen_words.add(e["word"])
        # Score: common > ngắn vừa > dài
        length_bonus = 3 if e["word_len"] <= 3 else (2 if e["word_len"] <= 5 else 1)
        score = e["freq_score"] * 10 + (5 if e["is_common"] else 0) + length_bonus
        scored.append((score, e))

    # Sort giảm dần theo score
    scored.sort(key=lambda x: -x[0])

    result = []
    for _, e in scored[:max_count]:
        vi_meaning = translate_meaning(e["meaning_en"])
        result.append({
            "word":       e["word"],
            "reading":    e["reading"],
            "nghia_viet": vi_meaning,
        })
    return result

# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    print("=" * 55)
    print("  JMdict → kanji_train_v2.json vocab builder")
    print("=" * 55)
    print()

    if not JSON_PATH.exists():
        raise SystemExit(f"❌ Không tìm thấy {JSON_PATH}")

    # 1. Tải JMdict
    download_jmdict()

    # 2. Parse
    kanji_to_entries = parse_jmdict()

    # 3. Load JSON kanji
    print(f"\n📖 Đọc {JSON_PATH} ...")
    records = json.loads(JSON_PATH.read_text(encoding="utf-8"))

    # 4. Migrate vocab cũ từ app.py nếu chưa có
    # (Nếu đã chạy migrate_vocab.py trước thì bỏ qua bước này)
    try:
        from migrate_vocab import migrate_from_app
        migrate_from_app(records)
        print("✅ Đã migrate vocab cũ từ app.py")
    except Exception:
        pass  # migrate_vocab.py không bắt buộc

    # 5. Ghép vocab JMdict vào từng kanji còn thiếu
    print("\n🔗 Ghép vocab vào kanji ...")
    added    = 0
    skipped  = 0
    no_data  = 0

    for r in records:
        k = r["kanji"]

        # Nếu đã có vocab từ migrate thì bổ sung thêm từ JMdict
        existing_words = {v["word"] for v in r.get("vocab", [])}

        entries = kanji_to_entries.get(k, [])
        if not entries:
            no_data += 1
            if not r.get("vocab"):
                r["vocab"] = []
            continue

        new_vocab = pick_best_vocab(entries, MAX_VOCAB)

        # Gộp: vocab cũ trước, bổ sung từ JMdict không trùng
        old_vocab = r.get("vocab", [])
        extra     = [v for v in new_vocab if v["word"] not in existing_words]

        r["vocab"] = old_vocab + extra

        # Cắt tổng tối đa MAX_VOCAB
        r["vocab"] = r["vocab"][:MAX_VOCAB]

        if r["vocab"]:
            added += 1
        else:
            skipped += 1

    # 6. Lưu
    print(f"\n💾 Lưu {JSON_PATH} ...")
    JSON_PATH.write_text(
        json.dumps(records, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    # 7. Tổng kết
    total_with = sum(1 for r in records if r.get("vocab"))
    print()
    print("=" * 55)
    print(f"✅ Hoàn thành!")
    print(f"   Kanji có vocab : {total_with} / {len(records)}")
    print(f"   Thêm mới       : {added}")
    print(f"   Không có data  : {no_data}")
    print(f"   File           : {JSON_PATH} ({JSON_PATH.stat().st_size // 1024} KB)")
    print()

    # Preview
    sample_k = next((r for r in records if r.get("vocab") and len(r["vocab"]) >= 3), None)
    if sample_k:
        print(f"Preview — {sample_k['kanji']} ({sample_k.get('han_viet','')}):")
        for v in sample_k["vocab"][:5]:
            print(f"  {v['word']:<8} {v['reading']:<12} {v['nghia_viet']}")

if __name__ == "__main__":
    main()
