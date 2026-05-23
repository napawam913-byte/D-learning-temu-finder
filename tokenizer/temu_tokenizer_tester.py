import csv
import io
import json
import math
import os
import re
import tkinter as tk
from pathlib import Path
from tkinter import filedialog
from tkinter import messagebox
from tkinter import ttk


STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "best",
    "by",
    "for",
    "from",
    "hot",
    "in",
    "is",
    "new",
    "of",
    "on",
    "or",
    "sale",
    "the",
    "to",
    "with",
    "without",
    "temu",
    "的",
    "和",
    "与",
    "及",
    "或",
    "用",
    "为",
    "在",
    "新",
    "热卖",
    "特价",
    "促销",
}

WEAK_PRODUCT_WORDS = {
    "pc",
    "pcs",
    "piece",
    "pieces",
    "set",
    "pack",
    "item",
    "items",
    "个",
    "件",
    "只",
    "支",
    "片",
    "包",
    "组",
    "套",
    "款",
}

BLACKLIST_TERMS = {
    "suitable",
    "perfect",
    "ideal",
    "suitable perfect",
}

ENGLISH_BOUNDARY_WORDS = {
    "as",
    "at",
    "by",
    "for",
    "from",
    "in",
    "of",
    "on",
    "to",
    "with",
    "without",
}

QUANTITY_UNITS = {
    "pc",
    "pcs",
    "piece",
    "pieces",
    "pack",
    "packs",
    "set",
    "sets",
    "item",
    "items",
    "unit",
    "units",
    "pair",
    "pairs",
    "ct",
    "count",
    "qty",
}

NON_SINGULAR_WORDS = {
    "christmas",
    "xmas",
}

ATTRIBUTE_WORDS = {
    "large",
    "big",
    "small",
    "mini",
    "tiny",
    "red",
    "blue",
    "green",
    "black",
    "white",
    "pink",
    "purple",
    "yellow",
    "gold",
    "silver",
    "clear",
    "transparent",
    "christmas",
    "christma",
    "chirstma",
    "chirstmas",
    "xmas",
    "halloween",
    "easter",
    "wooden",
    "stainless",
    "steel",
    "metal",
    "plastic",
    "silicone",
    "leather",
    "cotton",
    "waterproof",
    "portable",
    "foldable",
    "adjustable",
    "reusable",
    "disposable",
    "decorative",
    "cute",
    "soft",
    "hard",
    "heavy",
    "lightweight",
    "round",
    "square",
    "rectangular",
    "duty",
}

PRODUCT_CATEGORY_HEADS = {
    "ball",
    "cup",
    "case",
    "bag",
    "toy",
    "holder",
    "protector",
    "cover",
    "brush",
    "light",
    "lamp",
    "rack",
    "box",
    "organizer",
    "bottle",
    "plate",
    "bowl",
    "spoon",
    "fork",
    "knife",
    "mat",
    "pad",
    "pillow",
    "blanket",
    "towel",
    "cloth",
    "shirt",
    "dress",
    "shoe",
    "sock",
    "hat",
    "cap",
    "glove",
    "sticker",
    "decoration",
    "ornament",
    "tool",
    "protector",
    "charger",
    "cable",
    "adapter",
    "camera",
    "screen",
    "stand",
    "tray",
    "basket",
    "container",
    "hook",
    "wig",
}

PROTECTED_CATEGORY_PHRASES = {
    "wooden ball",
    "stainless steel cup",
    "phone case",
    "silicone case",
    "hellokitty ball",
    "water bottle",
    "dog water bottle",
    "wall hook",
}

MODIFIER_PHRASES = {
    "heavy duty",
    "stainless steel",
}

CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def has_cjk(text):
    return bool(CJK_RE.search(str(text or "")))


def looks_like_header(text):
    value = str(text or "").strip().casefold()
    return any(word in value for word in ("title", "标题", "商品标题", "product"))


def read_excel_titles(path):
    try:
        from openpyxl import load_workbook
    except Exception as exc:
        raise RuntimeError("读取 Excel 需要安装 openpyxl：python -m pip install openpyxl") from exc

    workbook = load_workbook(path, read_only=True, data_only=True)
    worksheet = workbook.worksheets[0]
    titles = []
    first_non_empty_seen = False

    for row in range(1, worksheet.max_row + 1):
        raw_value = worksheet.cell(row=row, column=1).value
        text = str(raw_value or "").strip()
        if not text:
            continue
        if not first_non_empty_seen:
            first_non_empty_seen = True
            if looks_like_header(text):
                continue
        titles.append(text)

    workbook.close()
    return titles


def translate_titles_to_english(titles, progress=None):
    try:
        from deep_translator import GoogleTranslator
    except Exception as exc:
        raise RuntimeError("翻译中文标题需要安装 deep-translator：python -m pip install deep-translator") from exc

    translator = GoogleTranslator(source="auto", target="en")
    cache = {}
    translated = []
    total = len(titles)

    for index, title in enumerate(titles, start=1):
        title = str(title or "").strip()
        if progress:
            progress(index, total, title)
        if not title or not has_cjk(title):
            translated.append(title)
            continue
        if title not in cache:
            cache[title] = str(translator.translate(title) or title).strip()
        translated.append(cache[title])

    return translated


def write_excel_result(path, listings, rows, original_titles=None, translated_titles=None):
    try:
        from openpyxl import Workbook
    except Exception as exc:
        raise RuntimeError("导出 Excel 需要安装 openpyxl：python -m pip install openpyxl") from exc

    original_titles = original_titles or []
    translated_titles = translated_titles or []

    workbook = Workbook()
    listing_sheet = workbook.active
    listing_sheet.title = "listing_keywords"
    listing_sheet.append([
        "original_title",
        "english_title",
        "keywords_json",
        "keywords",
        "final_keywords_json",
        "final_keywords",
        "candidate_keywords_json",
        "keyword_types_json",
        "method",
        "review_needed",
    ])

    for index, item in enumerate(listings):
        original_title = original_titles[index] if index < len(original_titles) else item["title"]
        english_title = translated_titles[index] if index < len(translated_titles) else item["title"]
        terms = item.get("final_terms") or item.get("terms", [])
        candidate_terms = item.get("candidate_terms", [])
        keyword_types = [{"keyword": term, "type": classify_keyword(term)} for term in terms]
        listing_sheet.append([
            original_title,
            english_title,
            json.dumps(terms, ensure_ascii=False),
            "; ".join(terms),
            json.dumps(terms, ensure_ascii=False),
            "; ".join(terms),
            json.dumps(candidate_terms, ensure_ascii=False),
            json.dumps(keyword_types, ensure_ascii=False),
            item.get("method", ""),
            bool(item.get("review_needed", False)),
        ])

    stats_sheet = workbook.create_sheet("keyword_stats")
    stats_sheet.append(["keyword", "keyword_type", "count", "lnSalesSum", "score"])
    for row in rows:
        stats_sheet.append([
            row["keyword"],
            row.get("type") or classify_keyword(row["keyword"]),
            row["count"],
            round(row["weightedScore"], 4),
            round(keyword_score(row), 4),
        ])

    for type_name, sheet_name in [
        ("modifier", "modifiers"),
        ("product_category", "product_categories"),
        ("other", "other_keywords"),
    ]:
        sheet = workbook.create_sheet(sheet_name)
        sheet.append(["keyword", "keyword_type", "count", "lnSalesSum", "score"])
        for row in rows:
            keyword_type = row.get("type") or classify_keyword(row["keyword"])
            if keyword_type != type_name:
                continue
            sheet.append([
                row["keyword"],
                keyword_type,
                row["count"],
                round(row["weightedScore"], 4),
                round(keyword_score(row), 4),
            ])

    workbook.save(path)

SAMPLE_TEXT = """Mechanical fidget spinner with strange face robot gyro toy | 28K+sold
Astronaut Statue Desktop Decoration (Assorted Colors) Colorful Space Decor Small Gift | 1.3K+sold
1pc/2pcs Wooden Boomerang Flying Disc Outdoor Toy | 299sold
透明防摔手机壳 适用于 iPhone 15 Pro Max 保护套 | 2.4K+sold
儿童益智恐龙玩具套装 柔软橡胶弹射小玩具 | 870sold"""


def parse_sold(text):
    value = str(text or "").replace(",", "")
    match = re.search(r"(\d+(?:\.\d+)?)\s*([kKmM])?\+?\s*sold", value, re.I)
    if not match:
        return 0

    number = float(match.group(1))
    unit = (match.group(2) or "").upper()
    if unit == "K":
        return round(number * 1000)
    if unit == "M":
        return round(number * 1000000)
    return round(number)


def normalize_title(title):
    value = str(title or "").lower()
    value = value.replace("&amp;", " and ")
    value = re.sub(r"['’]", "", value)
    value = re.sub(r"[^a-z0-9\u4e00-\u9fff\s]", " ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def normalize_blacklist_term(term):
    return normalize_title(term)


def load_blacklist():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blacklist.json")
    if not os.path.exists(path):
        return

    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError):
        return

    values = data if isinstance(data, list) else []
    if isinstance(data, dict):
        values.extend(data.get("terms", []))
        values.extend(data.get("phrases", []))

    for value in values:
        normalized = normalize_blacklist_term(value)
        if normalized:
            BLACKLIST_TERMS.add(normalized)


def normalize_english_word(word):
    value = str(word or "").lower()
    if value in NON_SINGULAR_WORDS:
        return value
    if len(value) <= 3:
        return value
    if value.endswith("ies") and len(value) > 4:
        return value[:-3] + "y"
    if re.search(r"(ches|shes|xes|zes|ses)$", value) and len(value) > 5:
        return value[:-2]
    if value.endswith("s") and not re.search(r"(ss|us|is)$", value):
        return value[:-1]
    return value


def normalize_class_token(word):
    return normalize_english_word(word)


def is_quantity_unit(word):
    return str(word or "").lower() in QUANTITY_UNITS


def is_quantity_token(word):
    value = str(word or "").lower()
    return bool(re.fullmatch(r"\d+(?:\.\d+)?(?:pc|pcs|piece|pieces|pack|packs|set|sets|item|items|unit|units|pair|pairs|ct|count|qty)", value))


def remove_quantity_parts(parts):
    cleaned = []
    index = 0
    while index < len(parts):
        part = parts[index]
        if re.fullmatch(r"[a-z0-9]+", part):
            value = part.lower()
            next_value = parts[index + 1].lower() if index + 1 < len(parts) else ""
            if is_quantity_token(value) or is_quantity_unit(value):
                index += 1
                continue
            if re.fullmatch(r"\d+(?:\.\d+)?", value) and is_quantity_unit(next_value):
                index += 2
                continue
        cleaned.append(part)
        index += 1
    return cleaned


def normalized_tokens_from_title(title):
    normalized = normalize_title(title)
    parts = remove_quantity_parts(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]+", normalized))
    tokens = []
    for part in parts:
        if not re.fullmatch(r"[a-z0-9]+", part):
            continue
        token = normalize_english_word(part)
        if (
            token
            and token not in STOPWORDS
            and token not in BLACKLIST_TERMS
            and token not in ENGLISH_BOUNDARY_WORDS
            and not is_bad_keyword_token(token)
            and not is_quantity_unit(token)
            and not is_quantity_token(token)
        ):
            tokens.append(token)
    return tokens


def is_bad_keyword_token(token):
    value = str(token or "").lower().strip()
    if not value:
        return True
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        return True
    if re.fullmatch(r"\d+(?:\.\d+)?[a-z]+", value) and not re.fullmatch(r"\d+(?:\.\d+)?d", value):
        return True
    return False


def phrase_tokens(phrase):
    return tuple(normalized_tokens_from_title(phrase))


def phrase_text(tokens):
    return " ".join(tokens).strip()


def phrase_list_from_texts(phrases):
    seen = set()
    result = []
    for phrase in phrases:
        tokens = phrase_tokens(phrase)
        if not tokens or tokens in seen:
            continue
        seen.add(tokens)
        result.append(tokens)
    return sorted(result, key=lambda item: (-len(item), item))


def is_modifier_token(token):
    return normalize_class_token(token) in ATTRIBUTE_WORDS


def match_phrase_at(tokens, phrase, start, locked, allow_modifier_gaps=True, max_gap_modifiers=2):
    if locked[start] or tokens[start] != phrase[0]:
        return None

    used = [start]
    position = start + 1
    for wanted in phrase[1:]:
        skipped_modifiers = 0
        matched = False
        while position < len(tokens):
            if locked[position]:
                return None
            token = tokens[position]
            if token == wanted:
                used.append(position)
                position += 1
                matched = True
                break
            if allow_modifier_gaps and is_modifier_token(token) and skipped_modifiers < max_gap_modifiers:
                skipped_modifiers += 1
                position += 1
                continue
            return None
        if not matched:
            return None
    return used


def add_unique_keyword(output, keyword, used_indices=None):
    if not keyword:
        return
    if any(item["keyword"] == keyword for item in output):
        return
    output.append({"keyword": keyword, "indices": tuple(used_indices or ())})


def apply_phrase_matches(tokens, phrase_list, locked, output, allow_modifier_gaps):
    for phrase in phrase_list:
        if len(phrase) < 2:
            continue
        for start, token in enumerate(tokens):
            if token != phrase[0] or locked[start]:
                continue
            used = match_phrase_at(tokens, phrase, start, locked, allow_modifier_gaps=allow_modifier_gaps)
            if not used:
                continue
            for index in used:
                locked[index] = True
            add_unique_keyword(output, phrase_text(phrase), used)


def apply_fallback_product_matches(tokens, locked, output):
    for index, token in enumerate(tokens):
        if locked[index] or normalize_class_token(token) not in PRODUCT_CATEGORY_HEADS:
            continue

        start = index
        previous = index - 1
        left_count = 0
        while previous >= 0 and left_count < 2:
            previous_token = tokens[previous]
            if locked[previous] or is_modifier_token(previous_token):
                break
            if previous_token in STOPWORDS or previous_token in BLACKLIST_TERMS:
                break
            start = previous
            left_count += 1
            previous -= 1

        if index - start + 1 < 2:
            continue

        used = list(range(start, index + 1))
        if any(locked[item] for item in used):
            continue
        for item in used:
            locked[item] = True
        add_unique_keyword(output, phrase_text(tokens[start : index + 1]), used)


def add_single_modifiers(tokens, locked, output):
    for index, token in enumerate(tokens):
        if locked[index] or not is_modifier_token(token):
            continue
        locked[index] = True
        add_unique_keyword(output, token, [index])


def add_review_fallback_terms(tokens, locked, output):
    return


def split_keyword_layers(title, protected_phrases=None, modifier_phrases=None):
    candidate_keywords = extract_keywords(title)
    tokens = normalized_tokens_from_title(title)
    locked = [False] * len(tokens)
    protected_texts = set(PROTECTED_CATEGORY_PHRASES)
    if protected_phrases:
        protected_texts.update(protected_phrases)
    modifier_texts = set(MODIFIER_PHRASES)
    if modifier_phrases:
        modifier_texts.update(modifier_phrases)

    product_output = []
    modifier_output = []
    other_output = []

    apply_phrase_matches(
        tokens,
        phrase_list_from_texts(protected_texts),
        locked,
        product_output,
        allow_modifier_gaps=True,
    )
    apply_phrase_matches(
        tokens,
        phrase_list_from_texts(modifier_texts),
        locked,
        modifier_output,
        allow_modifier_gaps=False,
    )
    apply_fallback_product_matches(tokens, locked, product_output)
    add_single_modifiers(tokens, locked, modifier_output)

    has_product = bool(product_output)
    if not has_product:
        add_review_fallback_terms(tokens, locked, other_output)

    sort_key = lambda item: item["indices"][0] if item["indices"] else 999999
    modifier_output.sort(key=sort_key)
    product_output.sort(key=sort_key)
    other_output.sort(key=sort_key)

    final_items = modifier_output + product_output + other_output
    final_keywords = []
    for item in final_items:
        keyword = item["keyword"]
        if keyword and keyword not in final_keywords:
            final_keywords.append(keyword)

    review_needed = not has_product or not final_keywords
    return {
        "final_keywords": final_keywords,
        "candidate_keywords": candidate_keywords,
        "method": "protected_modifier_product_v2",
        "review_needed": review_needed,
    }


def classify_keyword(keyword):
    value = " ".join(normalize_class_token(token) for token in normalized_tokens_from_title(keyword))
    if not value:
        return "other"
    if value in MODIFIER_PHRASES:
        return "modifier"
    if value in PROTECTED_CATEGORY_PHRASES:
        return "product_category"

    tokens = value.split()
    if not tokens:
        return "other"
    if len(tokens) == 1:
        token = tokens[0]
        if token in ATTRIBUTE_WORDS:
            return "modifier"
        if token in PRODUCT_CATEGORY_HEADS:
            return "product_category"
        return "other"

    if tokens[-1] in PRODUCT_CATEGORY_HEADS:
        return "product_category"
    if all(token in ATTRIBUTE_WORDS for token in tokens):
        return "modifier"
    return "other"


def split_title_segments(title):
    value = str(title or "").lower()
    value = value.replace("&amp;", " and ")
    value = re.sub(r"['’]", "", value)
    return [
        segment.strip()
        for segment in re.split(r"[\n\r,;:()\[\]{}|/]+|\s+[-–—]+\s+", value)
        if segment.strip()
    ]


def is_bad_phrase(words):
    if not words:
        return True
    if " ".join(words) in BLACKLIST_TERMS:
        return True
    if any(word in BLACKLIST_TERMS for word in words):
        return True
    if words[0] in STOPWORDS or words[-1] in STOPWORDS:
        return True
    if words[0] in WEAK_PRODUCT_WORDS or words[-1] in WEAK_PRODUCT_WORDS:
        return True
    return all(word in STOPWORDS or word in WEAK_PRODUCT_WORDS for word in words)


def extract_keywords(title):
    terms = set()
    for segment in split_title_segments(title):
        normalized = normalize_title(segment)
        parts = remove_quantity_parts(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]+", normalized))
        english_words = []

        for part in parts:
            if re.fullmatch(r"[a-z0-9]+", part):
                normalized_word = normalize_english_word(part)
                if normalized_word in ENGLISH_BOUNDARY_WORDS:
                    terms.update(extract_english_ngrams(english_words))
                    english_words = []
                    continue
                if (
                    normalized_word
                    and normalized_word not in STOPWORDS
                    and not is_bad_keyword_token(normalized_word)
                    and not is_quantity_unit(part)
                    and not is_quantity_token(part)
                    and normalized_word not in BLACKLIST_TERMS
                ):
                    english_words.append(normalized_word)
                continue

            terms.update(extract_english_ngrams(english_words))
            english_words = []

            if re.fullmatch(r"[\u4e00-\u9fff]+", part):
                terms.update(extract_chinese_ngrams(part))

        terms.update(extract_english_ngrams(english_words))

    return sorted(terms)


def extract_english_ngrams(words):
    terms = set()
    for size in range(1, 4):
        for index in range(0, len(words) - size + 1):
            phrase_words = words[index : index + size]
            if is_bad_phrase(phrase_words):
                continue
            if any(is_bad_keyword_token(word) for word in phrase_words):
                continue

            phrase = " ".join(phrase_words)
            if len(phrase) < 3 or re.fullmatch(r"\d+", phrase) or phrase in BLACKLIST_TERMS:
                continue
            terms.add(phrase)

    return terms


def prune_redundant_terms(terms):
    values = set(terms)
    multi_word_terms = [term for term in values if " " in term]
    pruned = set(values)

    for term in values:
        if " " in term:
            continue
        if any(term in phrase.split(" ") for phrase in multi_word_terms):
            pruned.discard(term)

    return pruned


def extract_chinese_ngrams(text):
    terms = set()
    clean = "".join(ch for ch in text if "\u4e00" <= ch <= "\u9fff")
    if len(clean) < 2:
        return terms

    if len(clean) <= 8 and clean not in STOPWORDS and clean not in WEAK_PRODUCT_WORDS:
        terms.add(clean)

    max_size = min(5, len(clean))
    for size in range(2, max_size + 1):
        for index in range(0, len(clean) - size + 1):
            phrase = clean[index : index + size]
            if phrase in STOPWORDS or phrase in WEAK_PRODUCT_WORDS:
                continue
            if phrase[0] in STOPWORDS or phrase[-1] in STOPWORDS:
                continue
            terms.add(phrase)

    return terms


def split_input_line(line):
    raw = line.strip()
    if not raw:
        return "", ""

    if "\t" in raw:
        left, right = raw.rsplit("\t", 1)
        return left.strip(), right.strip()

    pipe_match = re.search(r"\s+\|\s+", raw)
    if pipe_match:
        left = raw[: pipe_match.start()]
        right = raw[pipe_match.end() :]
        return left.strip(), right.strip()

    sold_match = re.search(r"\d+(?:\.\d+)?\s*[kKmM]?\+?\s*sold", raw, re.I)
    if sold_match:
        title = raw[: sold_match.start()] + raw[sold_match.end() :]
        return title.strip(" -|,\t"), sold_match.group(0).strip()

    return raw, ""


def analyze_text(text):
    listings = []
    stats = {}

    for listing_index, line in enumerate(text.splitlines(), start=1):
        title, sold_text = split_input_line(line)
        if not title:
            continue

        sold = parse_sold(sold_text)
        weight = math.log(sold + 1)
        layers = split_keyword_layers(title)
        terms = layers["final_keywords"]
        listing = {
            "title": title,
            "soldText": sold_text,
            "sold": sold,
            "weight": weight,
            "terms": terms,
            "final_terms": terms,
            "candidate_terms": layers["candidate_keywords"],
            "method": layers["method"],
            "review_needed": layers["review_needed"],
        }
        listings.append(listing)

        for term in terms:
            row = stats.setdefault(
                term,
                {
                    "keyword": term,
                    "type": classify_keyword(term),
                    "count": 0,
                    "weightedScore": 0.0,
                    "totalSold": 0,
                    "listingIds": set(),
                },
            )
            row["count"] += 1
            row["weightedScore"] += weight
            row["totalSold"] += sold
            row["listingIds"].add(listing_index)

    sorted_stats = sorted(
        hide_corpus_covered_single_words(list(stats.values())),
        key=lambda row: (-keyword_score(row), -row["count"], row["keyword"]),
    )
    return listings, sorted_stats


def hide_corpus_covered_single_words(rows):
    return [row for row in rows if not is_corpus_covered_single_word(row, rows)]


def is_corpus_covered_single_word(row, rows):
    keyword = row["keyword"]
    if not re.fullmatch(r"[a-z0-9]+", keyword):
        return False
    listing_ids = row.get("listingIds", set())
    if len(listing_ids) < 2:
        return False

    for candidate in rows:
        candidate_keyword = candidate["keyword"]
        if candidate is row or " " not in candidate_keyword:
            continue
        if keyword not in candidate_keyword.split(" "):
            continue
        candidate_ids = candidate.get("listingIds", set())
        if candidate["count"] >= row["count"] and listing_ids.issubset(candidate_ids):
            return True
    return False


def keyword_score(row):
    count = row.get("count", 0)
    if not count:
        return 0.0
    return row.get("weightedScore", 0.0) / count


def make_csv(rows):
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["keyword", "keyword_type", "count", "lnSalesSum", "score"])
    for row in rows:
        writer.writerow(
            [
                row["keyword"],
                row.get("type") or classify_keyword(row["keyword"]),
                row["count"],
                f'{row["weightedScore"]:.4f}',
                f"{keyword_score(row):.4f}",
            ]
        )
    return output.getvalue()


class TokenizerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Temu 分词器测试")
        self.root.geometry("980x680")
        self.rows = []
        self.listings = []
        self.original_titles = []
        self.translated_titles = []
        self.current_excel_path = ""
        self.stat_trees = {}

        self._build_ui()
        self.input_text.insert("1.0", SAMPLE_TEXT)
        self.run_analysis()

    def _build_ui(self):
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        header = ttk.Frame(self.root, padding=(12, 10, 12, 6))
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)

        title = ttk.Label(
            header,
            text="粘贴标题，每行一个；也可以导入只有一列商品标题的 Excel。中文标题会先翻译为英文再分词。",
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        title.grid(row=0, column=0, sticky="w")

        actions = ttk.Frame(header)
        actions.grid(row=0, column=1, sticky="e")
        ttk.Button(actions, text="导入Excel", command=self.import_excel).grid(row=0, column=0, padx=4)
        ttk.Button(actions, text="分词", command=self.run_analysis).grid(row=0, column=1, padx=4)
        ttk.Button(actions, text="导出Excel", command=self.export_excel).grid(row=0, column=2, padx=4)
        ttk.Button(actions, text="复制CSV", command=self.copy_csv).grid(row=0, column=3, padx=4)
        ttk.Button(actions, text="清空", command=self.clear_all).grid(row=0, column=4, padx=4)

        main = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        main.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))

        left = ttk.Frame(main)
        left.columnconfigure(0, weight=1)
        left.rowconfigure(0, weight=1)
        self.input_text = tk.Text(left, wrap="word", undo=True, font=("Consolas", 10))
        input_scroll = ttk.Scrollbar(left, orient="vertical", command=self.input_text.yview)
        self.input_text.configure(yscrollcommand=input_scroll.set)
        self.input_text.grid(row=0, column=0, sticky="nsew")
        input_scroll.grid(row=0, column=1, sticky="ns")
        main.add(left, weight=1)

        right = ttk.Notebook(main)
        main.add(right, weight=1)

        self.stats_frame = ttk.Frame(right)
        self.stats_frame.columnconfigure(0, weight=1)
        self.stats_frame.rowconfigure(1, weight=1)
        right.add(self.stats_frame, text="关键词汇总")

        self.summary_label = ttk.Label(self.stats_frame, padding=(0, 0, 0, 6))
        self.summary_label.grid(row=0, column=0, sticky="ew")

        self.type_notebook = ttk.Notebook(self.stats_frame)
        self.type_notebook.grid(row=1, column=0, sticky="nsew")

        for tab_key, tab_label in [
            ("all", "All"),
            ("modifier", "modifier"),
            ("product_category", "product_category"),
            ("other", "other"),
        ]:
            frame = ttk.Frame(self.type_notebook)
            frame.columnconfigure(0, weight=1)
            frame.rowconfigure(0, weight=1)
            tree = self._create_stats_tree(frame)
            self.type_notebook.add(frame, text=tab_label)
            self.stat_trees[tab_key] = tree

        self.detail_frame = ttk.Frame(right)
        self.detail_frame.columnconfigure(0, weight=1)
        self.detail_frame.rowconfigure(0, weight=1)
        right.add(self.detail_frame, text="单条分词")

        self.detail_text = tk.Text(
            self.detail_frame,
            wrap="word",
            state="disabled",
            font=("Consolas", 10),
        )
        detail_scroll = ttk.Scrollbar(self.detail_frame, orient="vertical", command=self.detail_text.yview)
        self.detail_text.configure(yscrollcommand=detail_scroll.set)
        self.detail_text.grid(row=0, column=0, sticky="nsew")
        detail_scroll.grid(row=0, column=1, sticky="ns")

    def _create_stats_tree(self, parent):
        columns = ("keyword", "type", "count", "score", "sold")
        tree = ttk.Treeview(
            parent,
            columns=columns,
            show="headings",
            height=18,
        )
        tree.heading("keyword", text="keyword")
        tree.heading("type", text="type")
        tree.heading("count", text="count")
        tree.heading("score", text="lnSalesSum")
        tree.heading("sold", text="score")
        tree.column("keyword", width=230, anchor="w")
        tree.column("type", width=112, anchor="w")
        tree.column("count", width=70, anchor="e")
        tree.column("score", width=90, anchor="e")
        tree.column("sold", width=90, anchor="e")

        tree_scroll = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=tree_scroll.set)
        tree.grid(row=0, column=0, sticky="nsew")
        tree_scroll.grid(row=0, column=1, sticky="ns")
        return tree

    def _render_stats_tabs(self, rows):
        for tree in self.stat_trees.values():
            for item in tree.get_children():
                tree.delete(item)

        for row in rows:
            keyword_type = row.get("type") or classify_keyword(row["keyword"])
            values = (
                row["keyword"],
                keyword_type,
                row["count"],
                f'{row["weightedScore"]:.2f}',
                f"{keyword_score(row):.2f}",
            )
            for tab_key in ("all", keyword_type):
                tree = self.stat_trees.get(tab_key)
                if tree:
                    tree.insert("", "end", values=values)

    def run_analysis(self):
        text = self.input_text.get("1.0", "end")
        listings, rows = analyze_text(text)
        self.listings = listings
        self.rows = rows

        self._render_stats_tabs(rows)

        sold_count = sum(1 for item in listings if item["sold"] > 0)
        self.summary_label.configure(
            text=f"Listing: {len(listings)}    有销量: {sold_count}    关键词: {len(rows)}"
        )

        detail_lines = []
        for index, item in enumerate(listings, start=1):
            detail_lines.append(f"[{index}] sold={item['sold']} weight={item['weight']:.4f}")
            detail_lines.append(item["title"])
            detail_lines.append("final: " + (", ".join(item.get("final_terms", item["terms"])) or "(no terms)"))
            detail_lines.append("candidate: " + (", ".join(item.get("candidate_terms", [])) or "(no candidates)"))
            if item.get("review_needed"):
                detail_lines.append("review_needed: True")
            detail_lines.append("")

        self.detail_text.configure(state="normal")
        self.detail_text.delete("1.0", "end")
        self.detail_text.insert("1.0", "\n".join(detail_lines))
        self.detail_text.configure(state="disabled")

    def copy_csv(self):
        if not self.rows:
            self.run_analysis()
        self.root.clipboard_clear()
        self.root.clipboard_append(make_csv(self.rows))
        self.root.update()
        messagebox.showinfo("已复制", "关键词 CSV 已复制到剪贴板。")

    def clear_all(self):
        self.input_text.delete("1.0", "end")
        self.original_titles = []
        self.translated_titles = []
        self.current_excel_path = ""
        self.run_analysis()

    def import_excel(self):
        path = filedialog.askopenfilename(
            title="选择商品标题 Excel",
            filetypes=[
                ("Excel 文件", "*.xlsx *.xlsm"),
                ("所有文件", "*.*"),
            ],
        )
        if not path:
            return

        try:
            titles = read_excel_titles(path)
            if not titles:
                messagebox.showwarning("没有数据", "Excel 第一列没有读取到商品标题。")
                return

            self.root.configure(cursor="watch")
            self.summary_label.configure(text=f"已读取 {len(titles)} 条标题，正在翻译中文标题...")
            self.root.update()

            def progress(index, total, title):
                self.summary_label.configure(text=f"正在翻译 {index}/{total}: {title[:42]}")
                self.root.update_idletasks()

            translated_titles = translate_titles_to_english(titles, progress=progress)
            self.original_titles = titles
            self.translated_titles = translated_titles
            self.current_excel_path = path

            self.input_text.delete("1.0", "end")
            self.input_text.insert("1.0", "\n".join(translated_titles))
            self.run_analysis()
            messagebox.showinfo("处理完成", f"已导入并处理 {len(titles)} 条标题。\n可以点击“导出Excel”保存结果。")
        except Exception as exc:
            messagebox.showerror("Excel 处理失败", str(exc))
        finally:
            self.root.configure(cursor="")

    def export_excel(self):
        if not self.rows or not self.listings:
            self.run_analysis()
        if not self.listings:
            messagebox.showwarning("没有数据", "请先粘贴标题或导入 Excel。")
            return

        current_titles = [item["title"] for item in self.listings]
        original_titles = self.original_titles
        translated_titles = self.translated_titles
        if translated_titles != current_titles:
            original_titles = []
            translated_titles = []

        initial_name = "temu_keywords_result.xlsx"
        if self.current_excel_path:
            initial_name = Path(self.current_excel_path).stem + "_keywords.xlsx"

        path = filedialog.asksaveasfilename(
            title="保存处理结果",
            defaultextension=".xlsx",
            initialfile=initial_name,
            filetypes=[
                ("Excel 文件", "*.xlsx"),
                ("所有文件", "*.*"),
            ],
        )
        if not path:
            return

        try:
            write_excel_result(path, self.listings, self.rows, original_titles, translated_titles)
            messagebox.showinfo("导出完成", f"结果已保存到：\n{path}")
        except Exception as exc:
            messagebox.showerror("导出失败", str(exc))


def main():
    load_blacklist()
    root = tk.Tk()
    try:
        ttk.Style(root).theme_use("vista")
    except tk.TclError:
        pass
    TokenizerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
