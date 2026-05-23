import csv
import io
import json
import math
import os
import re
import tkinter as tk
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
    if len(value) <= 3:
        return value
    if value.endswith("ies") and len(value) > 4:
        return value[:-3] + "y"
    if re.search(r"(ches|shes|xes|zes|ses)$", value) and len(value) > 5:
        return value[:-2]
    if value.endswith("s") and not re.search(r"(ss|us|is)$", value):
        return value[:-1]
    return value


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
        parts = re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]+", normalized)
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
        terms = extract_keywords(title)
        listing = {
            "title": title,
            "soldText": sold_text,
            "sold": sold,
            "weight": weight,
            "terms": terms,
        }
        listings.append(listing)

        for term in terms:
            row = stats.setdefault(
                term,
                {
                    "keyword": term,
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
    writer.writerow(["keyword", "count", "lnSalesSum", "score"])
    for row in rows:
        writer.writerow(
            [
                row["keyword"],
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
            text="粘贴标题，每行一个；支持中文/英文；销量可放在行尾，例如：标题 | 28K+sold",
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        title.grid(row=0, column=0, sticky="w")

        actions = ttk.Frame(header)
        actions.grid(row=0, column=1, sticky="e")
        ttk.Button(actions, text="分词", command=self.run_analysis).grid(row=0, column=0, padx=4)
        ttk.Button(actions, text="复制CSV", command=self.copy_csv).grid(row=0, column=1, padx=4)
        ttk.Button(actions, text="清空", command=self.clear_all).grid(row=0, column=2, padx=4)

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

        columns = ("keyword", "count", "score", "sold")
        self.tree = ttk.Treeview(
            self.stats_frame,
            columns=columns,
            show="headings",
            height=18,
        )
        self.tree.heading("keyword", text="keyword")
        self.tree.heading("count", text="count")
        self.tree.heading("score", text="ln销量")
        self.tree.heading("sold", text="权重")
        self.tree.column("keyword", width=260, anchor="w")
        self.tree.column("count", width=70, anchor="e")
        self.tree.column("score", width=90, anchor="e")
        self.tree.column("sold", width=90, anchor="e")

        tree_scroll = ttk.Scrollbar(self.stats_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.grid(row=1, column=0, sticky="nsew")
        tree_scroll.grid(row=1, column=1, sticky="ns")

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

    def run_analysis(self):
        text = self.input_text.get("1.0", "end")
        listings, rows = analyze_text(text)
        self.rows = rows

        for item in self.tree.get_children():
            self.tree.delete(item)

        for row in rows:
            self.tree.insert(
                "",
                "end",
                values=(
                    row["keyword"],
                    row["count"],
                    f'{row["weightedScore"]:.2f}',
                    f"{keyword_score(row):.2f}",
                ),
            )

        sold_count = sum(1 for item in listings if item["sold"] > 0)
        self.summary_label.configure(
            text=f"Listing: {len(listings)}    有销量: {sold_count}    关键词: {len(rows)}"
        )

        detail_lines = []
        for index, item in enumerate(listings, start=1):
            detail_lines.append(f"[{index}] sold={item['sold']} weight={item['weight']:.4f}")
            detail_lines.append(item["title"])
            detail_lines.append(", ".join(item["terms"]) or "(no terms)")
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
        self.run_analysis()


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
