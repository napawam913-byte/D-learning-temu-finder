# Temu Finder

Temu Finder is a local keyword analysis tool for Temu search result pages. It has two parts:

- `chrome-extension-source/`: a Chrome extension that analyzes listings already loaded in the current Temu page.
- `tokenizer/`: a desktop tokenizer tester for pasted listing titles.

## What It Does

The Chrome extension injects a floating panel on `https://www.temu.com/*` pages. It reads product cards already present in the browser DOM, extracts listing title, product id, URL, sold text, price, and rank, then calculates keyword statistics.

It does not automatically crawl pages, call Temu APIs, bypass anti-bot checks, or upload data to a server. It is best described as a local page analysis extension.

## Keyword Score

The extension score is:

```text
listing revenue score = ln(sold * price + 1)
keyword score = sum(listing revenue score) / keyword count
```

The tokenizer tester uses the same score when a price is present in the pasted line. If no price is present, it falls back to:

```text
listing score = ln(sold + 1)
```

This fallback keeps old title-only samples useful while making price-aware samples match the extension.

## Input Examples For Tokenizer

```text
Mechanical fidget spinner with strange face robot gyro toy | $3.99 | 28K+sold
Astronaut Statue Desktop Decoration | $8.49 | 1.3K+sold
1pc Wooden Boomerang Flying Disc Outdoor Toy | 299sold
```

## Chrome Extension Development

1. Open Chrome extensions: `chrome://extensions`.
2. Turn on Developer mode.
3. Click Load unpacked.
4. Select `chrome-extension-source/`.
5. Open a Temu search page and wait for listings to load.

## Repository Layout

```text
chrome-extension-source/
  manifest.json
  content.js
  panel.css
  blacklist.json
  icons/
tokenizer/
  temu_tokenizer_tester.py
  Temu分词器测试_最新版.exe
docs/
  V0.2_PLAN.md
```
