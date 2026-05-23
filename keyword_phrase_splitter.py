from __future__ import annotations

import argparse
import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Tuple


TOKEN_RE = re.compile(r"[A-Za-z0-9]+|[\u4e00-\u9fff]+")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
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

LEADING_DESCRIPTORS = {
    "big",
    "large",
    "small",
    "mini",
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
    "new",
    "hot",
}

COMMON_2_TOKEN_STARTS = {
    ("stainless", "steel"),
    ("carbon", "fiber"),
    ("faux", "leather"),
    ("silicone", "case"),
    ("phone", "case"),
    ("storage", "bag"),
    ("travel", "bag"),
}


@dataclass(frozen=True)
class ProtectedPhrase:
    tokens: tuple[str, ...]
    display: str


def tokenize_title(title: str, use_jieba: bool = False) -> List[str]:
    """Tokenize English/number titles and optionally split Chinese chunks with jieba."""
    raw_tokens = remove_quantity_tokens(TOKEN_RE.findall(str(title or "")))
    if not use_jieba:
        return raw_tokens

    try:
        import jieba  # type: ignore
    except Exception:
        return raw_tokens

    tokens: List[str] = []
    for token in raw_tokens:
        if re.fullmatch(r"[\u4e00-\u9fff]+", token):
            tokens.extend(part for part in jieba.cut(token) if part.strip())
        else:
            tokens.append(token)
    return tokens


def is_quantity_unit(token: str) -> bool:
    return str(token or "").casefold() in QUANTITY_UNITS


def is_quantity_token(token: str) -> bool:
    value = str(token or "").casefold()
    return bool(re.fullmatch(r"\d+(?:\.\d+)?(?:pc|pcs|piece|pieces|pack|packs|set|sets|item|items|unit|units|pair|pairs|ct|count|qty)", value))


def remove_quantity_tokens(tokens: Sequence[str]) -> List[str]:
    cleaned: List[str] = []
    index = 0
    while index < len(tokens):
        token = str(tokens[index])
        value = token.casefold()
        next_value = str(tokens[index + 1]).casefold() if index + 1 < len(tokens) else ""
        if re.fullmatch(r"[a-z0-9]+", value):
            if is_quantity_token(value) or is_quantity_unit(value):
                index += 1
                continue
            if re.fullmatch(r"\d+(?:\.\d+)?", value) and is_quantity_unit(next_value):
                index += 2
                continue
        cleaned.append(token)
        index += 1
    return cleaned


def normalize_token(token: str) -> str:
    return token.casefold()


def normalize_class_token(token: str) -> str:
    value = str(token or "").casefold()
    if value in NON_SINGULAR_WORDS:
        return value
    if value.endswith("ies") and len(value) > 4:
        return value[:-3] + "y"
    if re.search(r"(ches|shes|xes|zes|ses)$", value) and len(value) > 5:
        return value[:-2]
    if value.endswith("s") and not re.search(r"(ss|us|is|mas)$", value):
        return value[:-1]
    return value


def classify_keyword(keyword: str) -> str:
    value = " ".join(normalize_class_token(token) for token in tokenize_title(keyword))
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


def keyword_types_for_export(keywords: Sequence[str]) -> List[dict]:
    return [{"keyword": keyword, "type": classify_keyword(keyword)} for keyword in keywords]


def normalize_tokens(tokens: Sequence[str]) -> tuple[str, ...]:
    return tuple(normalize_token(token) for token in tokens)


def has_cjk(text: str) -> bool:
    return bool(CJK_RE.search(str(text or "")))


def translate_text_to_english(text: str, translator: str = "deep-translator") -> str:
    value = str(text or "").strip()
    if not value or not has_cjk(value) or translator == "none":
        return value

    if translator != "deep-translator":
        raise ValueError(f"Unsupported translator backend: {translator}")

    try:
        from deep_translator import GoogleTranslator  # type: ignore
    except Exception as exc:
        raise RuntimeError(
            "Chinese titles need translation before keyword splitting. Install the translator backend first:\n"
            "python -m pip install deep-translator"
        ) from exc

    translated = GoogleTranslator(source="auto", target="en").translate(value)
    return str(translated or value).strip()


def translate_titles_to_english(
    title_list: Sequence[str],
    translator: str = "deep-translator",
) -> List[str]:
    cache = {}
    translated_titles: List[str] = []
    for title in title_list:
        value = str(title or "").strip()
        if value not in cache:
            cache[value] = translate_text_to_english(value, translator=translator)
        translated_titles.append(cache[value])
    return translated_titles


def build_protected_phrases(protected_phrases: Sequence[str]) -> List[ProtectedPhrase]:
    phrases: List[ProtectedPhrase] = []
    seen = set()
    for phrase in protected_phrases or []:
        tokens = tokenize_title(phrase)
        normalized = normalize_tokens(tokens)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        phrases.append(ProtectedPhrase(tokens=normalized, display=" ".join(tokens)))
    return sorted(phrases, key=lambda item: len(item.tokens), reverse=True)


def build_gensim_models(
    tokenized_titles: Sequence[Sequence[str]],
    min_count: int = 2,
    threshold: float = 8.0,
):
    """Build optional bigram/trigram models. Returns None when gensim is unavailable."""
    sentences = [
        [normalize_token(token) for token in tokens]
        for tokens in tokenized_titles
        if len(tokens) >= 2
    ]
    if len(sentences) < 2:
        return None

    try:
        from gensim.models.phrases import Phrases, Phraser  # type: ignore
    except Exception:
        return None

    try:
        bigram = Phrases(
            sentences,
            min_count=max(1, int(min_count)),
            threshold=float(threshold),
            delimiter="_",
        )
        bigram_model = Phraser(bigram)
        bigrammed = [bigram_model[sentence] for sentence in sentences]

        trigram = Phrases(
            bigrammed,
            min_count=max(1, int(min_count)),
            threshold=float(threshold),
            delimiter="_",
        )
        trigram_model = Phraser(trigram)
    except Exception:
        return None

    return bigram_model, trigram_model


def apply_gensim_models(tokens: Sequence[str], models) -> List[List[str]]:
    if not models or len(tokens) < 2:
        return [[token] for token in tokens]

    bigram_model, trigram_model = models
    lowered = [normalize_token(token) for token in tokens]
    phrased = list(trigram_model[bigram_model[lowered]])

    groups: List[List[str]] = []
    index = 0
    for value in phrased:
        width = str(value).count("_") + 1
        if width <= 0 or index + width > len(tokens):
            width = 1
        groups.append(list(tokens[index : index + width]))
        index += width

    while index < len(tokens):
        groups.append([tokens[index]])
        index += 1
    return groups


def is_brand_like(token: str) -> bool:
    if re.search(r"[a-z][A-Z]", token):
        return True
    if re.search(r"[A-Za-z]\d|\d[A-Za-z]", token):
        return True
    return False


def apply_lightweight_compound_rules(groups: Sequence[Sequence[str]]) -> List[List[str]]:
    """Small fallback for common product compounds when corpus frequency is too low."""
    flat = [token for group in groups for token in group]
    output: List[List[str]] = []
    index = 0
    while index < len(flat):
        token = flat[index]
        lowered = normalize_token(token)

        if is_brand_like(token) and index + 1 < len(flat):
            width = 2
            if index + 2 < len(flat) and flat[index + 1].isdigit():
                width = 3
            output.append(flat[index : index + width])
            index += width
            continue

        if index + 2 < len(flat):
            pair = (lowered, normalize_token(flat[index + 1]))
            if pair in COMMON_2_TOKEN_STARTS:
                output.append(flat[index : index + 3])
                index += 3
                continue

        if (
            lowered in LEADING_DESCRIPTORS
            and index + 3 < len(flat)
            and all(len(flat[index + offset]) > 1 for offset in (1, 2, 3))
        ):
            output.append([token])
            output.append(flat[index + 1 : index + 4])
            index += 4
            continue

        output.append([token])
        index += 1
    return output


def normalized_tokens_from_title(title: str, use_jieba: bool = False) -> List[str]:
    tokens: List[str] = []
    for token in tokenize_title(title, use_jieba=use_jieba):
        if not re.fullmatch(r"[A-Za-z0-9]+", token):
            continue
        value = normalize_class_token(token)
        if value and not is_bad_keyword_token(value) and not is_quantity_unit(value) and not is_quantity_token(value):
            tokens.append(value)
    return tokens


def is_bad_keyword_token(token: str) -> bool:
    value = str(token or "").casefold().strip()
    if not value:
        return True
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        return True
    if re.fullmatch(r"\d+(?:\.\d+)?[a-z]+", value) and not re.fullmatch(r"\d+(?:\.\d+)?d", value):
        return True
    return False


def phrase_tokens_from_text(phrase: str, use_jieba: bool = False) -> tuple[str, ...]:
    return tuple(normalized_tokens_from_title(phrase, use_jieba=use_jieba))


def phrase_text(tokens: Sequence[str]) -> str:
    return " ".join(tokens).strip()


def phrase_list_from_texts(phrases: Sequence[str], use_jieba: bool = False) -> List[tuple[str, ...]]:
    seen = set()
    result: List[tuple[str, ...]] = []
    for phrase in phrases:
        tokens = phrase_tokens_from_text(str(phrase or ""), use_jieba=use_jieba)
        if not tokens or tokens in seen:
            continue
        seen.add(tokens)
        result.append(tokens)
    return sorted(result, key=lambda item: (-len(item), item))


def is_modifier_token(token: str) -> bool:
    return normalize_class_token(token) in ATTRIBUTE_WORDS


def candidate_keywords_for_title(title: str, use_jieba: bool = False) -> List[str]:
    tokens = normalized_tokens_from_title(title, use_jieba=use_jieba)
    terms = []
    seen = set()
    for size in range(1, 4):
        for index in range(0, len(tokens) - size + 1):
            phrase = phrase_text(tokens[index : index + size])
            if not phrase or phrase in seen:
                continue
            seen.add(phrase)
            terms.append(phrase)
    return terms


def match_phrase_at(
    tokens: Sequence[str],
    phrase: Sequence[str],
    start: int,
    locked: Sequence[bool],
    *,
    allow_modifier_gaps: bool = True,
    max_gap_modifiers: int = 2,
) -> Optional[List[int]]:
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


def add_unique_keyword(output: List[dict], keyword: str, used_indices: Sequence[int]) -> None:
    if not keyword:
        return
    if any(item["keyword"] == keyword for item in output):
        return
    output.append({"keyword": keyword, "indices": tuple(used_indices)})


def apply_phrase_matches(
    tokens: Sequence[str],
    phrase_list: Sequence[Sequence[str]],
    locked: List[bool],
    output: List[dict],
    *,
    allow_modifier_gaps: bool,
) -> None:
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


def apply_fallback_product_matches(tokens: Sequence[str], locked: List[bool], output: List[dict]) -> None:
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


def add_single_modifiers(tokens: Sequence[str], locked: List[bool], output: List[dict]) -> None:
    for index, token in enumerate(tokens):
        if locked[index] or not is_modifier_token(token):
            continue
        locked[index] = True
        add_unique_keyword(output, token, [index])


def add_review_fallback_terms(tokens: Sequence[str], locked: List[bool], output: List[dict]) -> None:
    return


def split_keyword_layers(
    title: str,
    protected_phrases: Sequence[str],
    *,
    modifier_phrases: Optional[Sequence[str]] = None,
    use_jieba: bool = False,
) -> dict:
    candidate_keywords = candidate_keywords_for_title(title, use_jieba=use_jieba)
    tokens = normalized_tokens_from_title(title, use_jieba=use_jieba)
    locked = [False] * len(tokens)

    protected_texts = set(PROTECTED_CATEGORY_PHRASES)
    protected_texts.update(str(phrase) for phrase in protected_phrases or [])
    modifier_texts = set(MODIFIER_PHRASES)
    if modifier_phrases:
        modifier_texts.update(str(phrase) for phrase in modifier_phrases)

    product_output: List[dict] = []
    modifier_output: List[dict] = []
    other_output: List[dict] = []

    apply_phrase_matches(
        tokens,
        phrase_list_from_texts(protected_texts, use_jieba=use_jieba),
        locked,
        product_output,
        allow_modifier_gaps=True,
    )
    apply_phrase_matches(
        tokens,
        phrase_list_from_texts(modifier_texts, use_jieba=use_jieba),
        locked,
        modifier_output,
        allow_modifier_gaps=False,
    )
    apply_fallback_product_matches(tokens, locked, product_output)
    add_single_modifiers(tokens, locked, modifier_output)

    has_product = bool(product_output)
    if not has_product:
        add_review_fallback_terms(tokens, locked, other_output)

    def sort_key(item: dict) -> int:
        indices = item.get("indices") or ()
        return int(indices[0]) if indices else 999999

    modifier_output.sort(key=sort_key)
    product_output.sort(key=sort_key)
    other_output.sort(key=sort_key)

    final_keywords: List[str] = []
    for item in modifier_output + product_output + other_output:
        keyword = item["keyword"]
        if keyword and keyword not in final_keywords:
            final_keywords.append(keyword)

    return {
        "final_keywords": final_keywords,
        "candidate_keywords": candidate_keywords,
        "method": "protected_modifier_product_v2",
        "review_needed": (not has_product or not final_keywords),
    }


def split_one_title(
    title: str,
    protected: Sequence[ProtectedPhrase],
    models=None,
    use_jieba: bool = False,
) -> List[str]:
    tokens = tokenize_title(title, use_jieba=use_jieba)
    normalized = [normalize_token(token) for token in tokens]
    output_groups: List[List[str]] = []
    pending_segment: List[str] = []
    index = 0

    def flush_pending() -> None:
        if not pending_segment:
            return
        phrased = apply_gensim_models(pending_segment, models)
        phrased = apply_lightweight_compound_rules(phrased)
        output_groups.extend(phrased)
        pending_segment.clear()

    while index < len(tokens):
        matched: Optional[ProtectedPhrase] = None
        for phrase in protected:
            width = len(phrase.tokens)
            if width and tuple(normalized[index : index + width]) == phrase.tokens:
                matched = phrase
                break

        if matched:
            flush_pending()
            output_groups.append([matched.display])
            index += len(matched.tokens)
            continue

        pending_segment.append(tokens[index])
        index += 1

    flush_pending()
    return [" ".join(group) for group in output_groups if " ".join(group).strip()]


def split_keywords(
    title_list: List[str],
    protected_phrases: List[str],
    *,
    use_gensim: bool = True,
    min_count: int = 2,
    threshold: float = 8.0,
    use_jieba: bool = False,
) -> List[List[str]]:
    return [
        split_keyword_layers(title, protected_phrases, use_jieba=use_jieba)["final_keywords"]
        for title in title_list
    ]


def split_keyword_records(
    title_list: List[str],
    protected_phrases: List[str],
    *,
    use_gensim: bool = True,
    min_count: int = 2,
    threshold: float = 8.0,
    use_jieba: bool = False,
) -> List[dict]:
    return [
        split_keyword_layers(title, protected_phrases, use_jieba=use_jieba)
        for title in title_list
    ]


def translate_and_split_keywords(
    title_list: List[str],
    protected_phrases: List[str],
    *,
    translator: str = "deep-translator",
    use_gensim: bool = True,
    min_count: int = 2,
    threshold: float = 8.0,
    use_jieba: bool = False,
) -> Tuple[List[str], List[List[str]]]:
    english_titles = translate_titles_to_english(title_list, translator=translator)
    keywords = split_keywords(
        english_titles,
        protected_phrases,
        use_gensim=use_gensim,
        min_count=min_count,
        threshold=threshold,
        use_jieba=use_jieba,
    )
    return english_titles, keywords


def translate_and_split_keyword_records(
    title_list: List[str],
    protected_phrases: List[str],
    *,
    translator: str = "deep-translator",
    use_gensim: bool = True,
    min_count: int = 2,
    threshold: float = 8.0,
    use_jieba: bool = False,
) -> Tuple[List[str], List[dict]]:
    english_titles = translate_titles_to_english(title_list, translator=translator)
    records = split_keyword_records(
        english_titles,
        protected_phrases,
        use_gensim=use_gensim,
        min_count=min_count,
        threshold=threshold,
        use_jieba=use_jieba,
    )
    return english_titles, records


def excel_column_to_number(column: str) -> int:
    value = str(column or "A").strip().upper()
    if not re.fullmatch(r"[A-Z]+", value):
        raise ValueError(f"Invalid Excel column: {column}")
    number = 0
    for char in value:
        number = number * 26 + (ord(char) - ord("A") + 1)
    return number


def looks_like_header(text: str) -> bool:
    normalized = str(text or "").strip().casefold()
    return any(word in normalized for word in ("title", "标题", "商品标题", "product"))


def read_excel_titles(
    path: str,
    *,
    sheet: Optional[str] = None,
    column: str = "A",
    header: str = "auto",
) -> List[str]:
    try:
        from openpyxl import load_workbook  # type: ignore
    except Exception as exc:
        raise RuntimeError("Excel input requires openpyxl: python -m pip install openpyxl") from exc

    workbook = load_workbook(path, read_only=True, data_only=True)
    worksheet = workbook[sheet] if sheet else workbook.worksheets[0]
    column_index = excel_column_to_number(column)
    titles: List[str] = []
    first_non_empty_seen = False

    for row in range(1, worksheet.max_row + 1):
        raw_value = worksheet.cell(row=row, column=column_index).value
        text = str(raw_value or "").strip()
        if not text:
            continue

        if not first_non_empty_seen:
            first_non_empty_seen = True
            if header == "yes" or (header == "auto" and looks_like_header(text)):
                continue

        titles.append(text)

    workbook.close()
    return titles


def read_titles(path: Optional[str], titles_json: Optional[str]) -> List[str]:
    if titles_json:
        value = json.loads(titles_json)
        if not isinstance(value, list):
            raise ValueError("--titles-json must be a JSON list")
        return [str(item) for item in value]

    if path:
        text = Path(path).read_text(encoding="utf-8-sig")
        stripped = text.strip()
        if stripped.startswith("["):
            value = json.loads(stripped)
            if not isinstance(value, list):
                raise ValueError("titles file JSON must be a list")
            return [str(item) for item in value]
        return [line.strip() for line in text.splitlines() if line.strip()]

    return ["large HelloKitty ball", "red stainless steel cup"]


def read_protected(path: Optional[str], protected_json: Optional[str]) -> List[str]:
    if protected_json:
        value = json.loads(protected_json)
        if not isinstance(value, list):
            raise ValueError("--protected-json must be a JSON list")
        return [str(item) for item in value]

    if path:
        text = Path(path).read_text(encoding="utf-8-sig")
        stripped = text.strip()
        if stripped.startswith("["):
            value = json.loads(stripped)
            if not isinstance(value, list):
                raise ValueError("protected file JSON must be a list")
            return [str(item) for item in value]
        return [line.strip() for line in text.splitlines() if line.strip()]

    return ["HelloKitty ball"]


def result_final_keywords(item) -> List[str]:
    if isinstance(item, dict):
        return list(item.get("final_keywords", []))
    return list(item)


def result_candidate_keywords(item) -> List[str]:
    if isinstance(item, dict):
        return list(item.get("candidate_keywords", []))
    return []


def result_method(item) -> str:
    return str(item.get("method", "")) if isinstance(item, dict) else ""


def result_review_needed(item) -> bool:
    return bool(item.get("review_needed", False)) if isinstance(item, dict) else False


def write_csv(
    path: str,
    titles: Sequence[str],
    result: Sequence,
    translated_titles: Optional[Sequence[str]] = None,
) -> None:
    with Path(path).open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow([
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
        for index, (title, item) in enumerate(zip(titles, result)):
            english_title = translated_titles[index] if translated_titles else title
            keywords = result_final_keywords(item)
            candidate_keywords = result_candidate_keywords(item)
            writer.writerow([
                title,
                english_title,
                json.dumps(list(keywords), ensure_ascii=False),
                "; ".join(keywords),
                json.dumps(list(keywords), ensure_ascii=False),
                "; ".join(keywords),
                json.dumps(candidate_keywords, ensure_ascii=False),
                json.dumps(keyword_types_for_export(keywords), ensure_ascii=False),
                result_method(item),
                result_review_needed(item),
            ])


def write_excel(
    path: str,
    titles: Sequence[str],
    translated_titles: Sequence[str],
    result: Sequence,
) -> None:
    try:
        from openpyxl import Workbook  # type: ignore
    except Exception as exc:
        raise RuntimeError("Excel output requires openpyxl: python -m pip install openpyxl") from exc

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "keywords"
    worksheet.append([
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
    for title, english_title, item in zip(titles, translated_titles, result):
        keywords = result_final_keywords(item)
        candidate_keywords = result_candidate_keywords(item)
        worksheet.append([
            title,
            english_title,
            json.dumps(list(keywords), ensure_ascii=False),
            "; ".join(keywords),
            json.dumps(list(keywords), ensure_ascii=False),
            "; ".join(keywords),
            json.dumps(candidate_keywords, ensure_ascii=False),
            json.dumps(keyword_types_for_export(keywords), ensure_ascii=False),
            result_method(item),
            result_review_needed(item),
        ])
    workbook.save(path)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Split Temu product titles into protected keyword phrases.")
    parser.add_argument("--excel", help="Excel file with product titles in one column.")
    parser.add_argument("--sheet", help="Excel sheet name. Default: first sheet.")
    parser.add_argument("--column", default="A", help="Excel title column. Default: A.")
    parser.add_argument("--header", choices=["auto", "yes", "no"], default="auto", help="Excel header handling. Default: auto.")
    parser.add_argument("--output-excel", help="Optional Excel output path with original, translated title, and keywords.")
    parser.add_argument("--titles-json", help='JSON list, for example: ["large HelloKitty ball"]')
    parser.add_argument("--titles-file", help="UTF-8 text file. Supports JSON list or one title per line.")
    parser.add_argument("--protected-json", help='JSON list, for example: ["HelloKitty ball"]')
    parser.add_argument("--protected-file", help="UTF-8 text file. Supports JSON list or one phrase per line.")
    parser.add_argument("--csv", help="Optional CSV output path.")
    parser.add_argument("--translate", action="store_true", help="Translate CJK titles to English before splitting. Enabled automatically for --excel.")
    parser.add_argument("--translator", choices=["deep-translator", "none"], default="deep-translator", help="Translation backend. Default: deep-translator.")
    parser.add_argument("--no-gensim", action="store_true", help="Disable gensim Phrases auto-detection.")
    parser.add_argument("--min-count", type=int, default=2, help="Gensim Phrases min_count. Default: 2.")
    parser.add_argument("--threshold", type=float, default=8.0, help="Gensim Phrases threshold. Default: 8.0.")
    parser.add_argument("--jieba", action="store_true", help="Use jieba for simple Chinese tokenization when installed.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> List[dict]:
    args = parse_args(argv)
    if args.excel:
        titles = read_excel_titles(
            args.excel,
            sheet=args.sheet,
            column=args.column,
            header=args.header,
        )
    else:
        titles = read_titles(args.titles_file, args.titles_json)

    protected = read_protected(args.protected_file, args.protected_json)
    should_translate = args.translate or bool(args.excel)
    translated_titles = titles
    if should_translate:
        translated_titles, result = translate_and_split_keyword_records(
            titles,
            protected,
            translator=args.translator,
            use_gensim=not args.no_gensim,
            min_count=args.min_count,
            threshold=args.threshold,
            use_jieba=args.jieba,
        )
    else:
        result = split_keyword_records(
            titles,
            protected,
            use_gensim=not args.no_gensim,
            min_count=args.min_count,
            threshold=args.threshold,
            use_jieba=args.jieba,
        )

    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.csv:
        write_csv(args.csv, titles, result, translated_titles=translated_titles)
    if args.output_excel:
        write_excel(args.output_excel, titles, translated_titles, result)
    return result


if __name__ == "__main__":
    main()
