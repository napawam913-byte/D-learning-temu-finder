(function () {
  "use strict";

  if (window.__temuKeywordCounterLoaded) {
    return;
  }
  window.__temuKeywordCounterLoaded = true;

  var CARD_SELECTOR = 'div[role="group"][aria-label]';
  var TOP_LIMIT = 50;
  var MAX_LISTINGS = 100;
  var SCAN_DEBOUNCE_MS = 300;
  var MIN_KEYWORD_COUNT = 2;

  var stopwords = new Set([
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
    "促销"
  ]);

  var weakProductWords = new Set([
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
    "款"
  ]);

  var blacklistTerms = new Set([
    "suitable",
    "perfect",
    "ideal",
    "suitable perfect"
  ]);

  var englishBoundaryWords = new Set([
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
    "without"
  ]);

  var seenGoodsIds = new Set();
  var listings = [];
  var keywordStats = new Map();
  var scanTimer = 0;
  var panel = null;
  var tableBody = null;
  var listingTableBody = null;
  var statusEl = null;
  var statListingsEl = null;
  var statSoldEl = null;
  var statKeywordsEl = null;
  var activeView = "keywords";
  var keywordSortMode = "count";

  function normalizeBlacklistTerm(term) {
    return String(term || "")
      .toLowerCase()
      .replace(/&amp;/g, " and ")
      .replace(/['’]/g, "")
      .replace(/[^a-z0-9\u4e00-\u9fff\s]/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function addBlacklistTerms(values) {
    if (!Array.isArray(values)) {
      return;
    }
    values.forEach(function (value) {
      var normalized = normalizeBlacklistTerm(value);
      if (normalized) {
        blacklistTerms.add(normalized);
      }
    });
  }

  function loadBlacklist() {
    if (typeof chrome === "undefined" || !chrome.runtime || !chrome.runtime.getURL) {
      return Promise.resolve();
    }

    return fetch(chrome.runtime.getURL("blacklist.json"))
      .then(function (response) {
        if (!response.ok) {
          throw new Error("Blacklist not found");
        }
        return response.json();
      })
      .then(function (data) {
        if (Array.isArray(data)) {
          addBlacklistTerms(data);
          return;
        }
        addBlacklistTerms(data.terms);
        addBlacklistTerms(data.phrases);
      })
      .catch(function () {
        // Keep the built-in blacklist if the optional JSON cannot be loaded.
      });
  }

  function parseSold(text) {
    if (!text) {
      return 0;
    }

    var normalized = String(text).replace(/,/g, "");
    var match = normalized.match(/(\d+(?:\.\d+)?)\s*([kKmM])?\+?\s*sold/i);
    if (!match) {
      return 0;
    }

    var value = Number(match[1]);
    var unit = match[2] ? match[2].toUpperCase() : "";
    if (!Number.isFinite(value)) {
      return 0;
    }
    if (unit === "K") {
      return Math.round(value * 1000);
    }
    if (unit === "M") {
      return Math.round(value * 1000000);
    }
    return Math.round(value);
  }

  function parsePrice(text) {
    if (!text) {
      return {
        text: "",
        value: 0
      };
    }
    var normalized = String(text).replace(/\s+/g, "");
    var match = normalized.match(/([$€£¥])(\d+(?:[.,]\d+)?)/);
    var currency = "";
    var numericText = "";
    if (match) {
      currency = match[1];
      numericText = match[2];
    } else {
      match = normalized.match(/(\d+(?:[.,]\d+)?)([$€£¥])/);
      numericText = match ? match[1] : "";
      currency = match ? match[2] : "";
    }

    var parts = numericText.split(/[.,]/);
    var normalizedNumber = parts[0] || "";
    if (parts.length > 1) {
      normalizedNumber += "." + parts[1].slice(0, 2);
    }
    var priceText = normalizedNumber ? currency + normalizedNumber : "";
    var value = normalizedNumber ? Number(normalizedNumber) : 0;
    return {
      text: priceText,
      value: Number.isFinite(value) ? value : 0
    };
  }

  function normalizeTitle(title) {
    return String(title || "")
      .toLowerCase()
      .replace(/&amp;/g, " and ")
      .replace(/['’]/g, "")
      .replace(/[^a-z0-9\u4e00-\u9fff\s]/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function normalizeEnglishWord(word) {
    var value = String(word || "").toLowerCase();
    if (value.length <= 3) {
      return value;
    }
    if (/ies$/.test(value) && value.length > 4) {
      return value.slice(0, -3) + "y";
    }
    if (/(ches|shes|xes|zes|ses)$/.test(value) && value.length > 5) {
      return value.slice(0, -2);
    }
    if (/s$/.test(value) && !/(ss|us|is)$/.test(value)) {
      return value.slice(0, -1);
    }
    return value;
  }

  function splitTitleSegments(title) {
    return String(title || "")
      .toLowerCase()
      .replace(/&amp;/g, " and ")
      .replace(/['’]/g, "")
      .split(/[\n\r,;:()[\]{}|/]+|\s+[-–—]+\s+/)
      .map(function (segment) {
        return segment.trim();
      })
      .filter(Boolean);
  }

  function isBadPhrase(words) {
    if (!words.length) {
      return true;
    }
    if (blacklistTerms.has(words.join(" "))) {
      return true;
    }
    if (words.some(function (word) {
      return blacklistTerms.has(word);
    })) {
      return true;
    }
    if (stopwords.has(words[0]) || stopwords.has(words[words.length - 1])) {
      return true;
    }
    if (weakProductWords.has(words[0]) || weakProductWords.has(words[words.length - 1])) {
      return true;
    }
    if (words.every(function (word) {
      return stopwords.has(word) || weakProductWords.has(word);
    })) {
      return true;
    }
    return false;
  }

  function extractKeywords(title) {
    var terms = new Set();
    splitTitleSegments(title).forEach(function (segment) {
      var parts = normalizeTitle(segment).match(/[a-z0-9]+|[\u4e00-\u9fff]+/g) || [];
      var englishWords = [];

      parts.forEach(function (part) {
        if (/^[a-z0-9]+$/.test(part)) {
          var normalizedWord = normalizeEnglishWord(part);
          if (englishBoundaryWords.has(normalizedWord)) {
            extractEnglishNgrams(englishWords).forEach(function (term) {
              terms.add(term);
            });
            englishWords = [];
            return;
          }
          if (normalizedWord && !stopwords.has(normalizedWord) && !blacklistTerms.has(normalizedWord)) {
            englishWords.push(normalizedWord);
          }
          return;
        }

        extractEnglishNgrams(englishWords).forEach(function (term) {
          terms.add(term);
        });
        englishWords = [];

        if (/^[\u4e00-\u9fff]+$/.test(part)) {
          extractChineseNgrams(part).forEach(function (term) {
            terms.add(term);
          });
        }
      });

      extractEnglishNgrams(englishWords).forEach(function (term) {
        terms.add(term);
      });
    });

    return Array.from(terms);
  }

  function extractEnglishNgrams(words) {
    var terms = new Set();
    for (var n = 1; n <= 3; n += 1) {
      for (var i = 0; i <= words.length - n; i += 1) {
        var phraseWords = words.slice(i, i + n);
        if (isBadPhrase(phraseWords)) {
          continue;
        }

        var phrase = phraseWords.join(" ");
        if (phrase.length < 3 || /^\d+$/.test(phrase) || blacklistTerms.has(phrase)) {
          continue;
        }
        terms.add(phrase);
      }
    }
    return Array.from(terms);
  }

  function pruneRedundantTerms(terms) {
    var values = Array.from(terms);
    var multiWordTerms = values.filter(function (term) {
      return term.indexOf(" ") !== -1;
    });
    var pruned = new Set(values);

    values.forEach(function (term) {
      if (term.indexOf(" ") !== -1) {
        return;
      }
      var isCovered = multiWordTerms.some(function (phrase) {
        return phrase.split(" ").indexOf(term) !== -1;
      });
      if (isCovered) {
        pruned.delete(term);
      }
    });

    return pruned;
  }

  function extractChineseNgrams(text) {
    var clean = String(text || "").replace(/[^\u4e00-\u9fff]/g, "");
    var terms = new Set();
    if (clean.length < 2) {
      return [];
    }

    if (clean.length <= 8 && !stopwords.has(clean) && !weakProductWords.has(clean)) {
      terms.add(clean);
    }

    var maxSize = Math.min(5, clean.length);
    for (var size = 2; size <= maxSize; size += 1) {
      for (var index = 0; index <= clean.length - size; index += 1) {
        var phrase = clean.slice(index, index + size);
        if (stopwords.has(phrase) || weakProductWords.has(phrase)) {
          continue;
        }
        if (stopwords.has(phrase[0]) || stopwords.has(phrase[phrase.length - 1])) {
          continue;
        }
        terms.add(phrase);
      }
    }

    return Array.from(terms);
  }

  function extractIdFromUrl(url) {
    var match = String(url || "").match(/-g-(\d+)\.html/i);
    return match ? match[1] : "";
  }

  function textFrom(el) {
    return el ? (el.innerText || el.textContent || "").trim() : "";
  }

  function extractSalesText(card) {
    var saleTipNodes = Array.from(card.querySelectorAll('[data-type="saleTips"]'));
    for (var i = 0; i < saleTipNodes.length; i += 1) {
      var text = textFrom(saleTipNodes[i]).replace(/\s+/g, " ");
      var match = text.match(/\d+(?:\.\d+)?\s*[kKmM]?\+?\s*sold/i);
      if (match) {
        return match[0];
      }
    }
    return "";
  }

  function parseCard(card, fallbackRank) {
    var link = card.querySelector('a[href*="-g-"]');
    var url = link ? link.href : "";
    var id = extractIdFromUrl(url);
    if (!id) {
      var tooltipNode = card.querySelector('[data-tooltip*="goodContainer-"], [data-tooltip*="goodsImage-"], [data-tooltip*="goodName-"]');
      var tooltip = tooltipNode ? tooltipNode.getAttribute("data-tooltip") : "";
      var match = String(tooltip || "").match(/-(\d+)$/);
      id = match ? match[1] : "";
    }

    var title = card.getAttribute("aria-label") || textFrom(link ? link.querySelector("h2") : null);
    if (!id || !title) {
      return null;
    }

    var salesText = extractSalesText(card);

    var price = parsePrice(textFrom(card.querySelector('[data-type="price"]')));
    return {
      id: id,
      title: title.replace(/\s+/g, " ").trim(),
      url: url,
      sold: parseSold(salesText),
      salesText: salesText.replace(/\s+/g, " ").trim(),
      price: price.value,
      priceText: price.text,
      rank: fallbackRank,
      capturedAt: Date.now()
    };
  }

  function scoreForSold(sold) {
    return Math.log((Number(sold) || 0) + 1);
  }

  function salesAmountForListing(listing) {
    return (Number(listing.sold) || 0) * (Number(listing.price) || 0);
  }

  function revenueForListing(listing) {
    return Math.log(salesAmountForListing(listing) + 1);
  }

  function addListing(listing) {
    listings.push(listing);
    if (listings.length > MAX_LISTINGS) {
      listings = listings.slice(-MAX_LISTINGS);
      rebuildKeywordStats();
      return;
    }
    addListingToStats(listing);
  }

  function rebuildKeywordStats() {
    keywordStats = new Map();
    listings.forEach(addListingToStats);
  }

  function addListingToStats(listing) {
    var revenue = revenueForListing(listing);
    var terms = extractKeywords(listing.title);

    terms.forEach(function (term) {
      var row = keywordStats.get(term);
      if (!row) {
        row = {
          keyword: term,
          count: 0,
          revenue: 0,
          listingIds: new Set(),
          sources: []
        };
      }
      row.count += 1;
      row.revenue += revenue;
      row.listingIds.add(listing.id);
      if (row.sources.length < 8) {
        row.sources.push({
          id: listing.id,
          title: listing.title,
          sold: listing.sold,
          salesText: listing.salesText,
          price: listing.price,
          revenue: revenue
        });
      }
      keywordStats.set(term, row);
    });
  }

  function sortedKeywords(options) {
    var minCount = options && typeof options.minCount === "number" ? options.minCount : 1;
    var sortBy = options && options.sortBy ? options.sortBy : keywordSortMode;
    var hideCoveredSingles = !options || options.hideCoveredSingles !== false;
    var rows = Array.from(keywordStats.values());
    if (hideCoveredSingles) {
      rows = hideCorpusCoveredSingleWords(rows);
    }
    return rows
      .filter(function (row) {
        return row.count >= minCount;
      })
      .sort(function (a, b) {
        if (sortBy === "count") {
          if (b.count !== a.count) {
            return b.count - a.count;
          }
          if (b.revenue !== a.revenue) {
            return b.revenue - a.revenue;
          }
          return a.keyword.localeCompare(b.keyword);
        }

        if (sortBy === "revenue") {
          if (b.revenue !== a.revenue) {
            return b.revenue - a.revenue;
          }
          if (b.count !== a.count) {
            return b.count - a.count;
          }
          return a.keyword.localeCompare(b.keyword);
        }

        var scoreA = keywordScore(a);
        var scoreB = keywordScore(b);
        if (scoreB !== scoreA) {
          return scoreB - scoreA;
        }
        if (b.count !== a.count) {
          return b.count - a.count;
        }
        return a.keyword.localeCompare(b.keyword);
      });
  }

  function hideCorpusCoveredSingleWords(rows) {
    return rows.filter(function (row) {
      return !isCorpusCoveredSingleWord(row, rows);
    });
  }

  function isCorpusCoveredSingleWord(row, rows) {
    var keyword = row.keyword;
    if (!/^[a-z0-9]+$/.test(keyword)) {
      return false;
    }
    if (!row.listingIds || row.listingIds.size < 2) {
      return false;
    }

    return rows.some(function (candidate) {
      if (candidate === row || candidate.keyword.indexOf(" ") === -1) {
        return false;
      }
      if (candidate.count < row.count || !candidate.listingIds) {
        return false;
      }
      if (candidate.keyword.split(" ").indexOf(keyword) === -1) {
        return false;
      }
      return isSuperset(candidate.listingIds, row.listingIds);
    });
  }

  function isSuperset(maybeSuperset, subset) {
    var ok = true;
    subset.forEach(function (value) {
      if (!maybeSuperset.has(value)) {
        ok = false;
      }
    });
    return ok;
  }

  function formatScore(value) {
    return (Number(value) || 0).toFixed(2);
  }

  function keywordScore(row) {
    return row && row.count ? row.revenue / row.count : 0;
  }

  function keywordRate(row) {
    return row && listings.length ? (row.count / listings.length) * 100 : 0;
  }

  function formatInt(value) {
    return String(Math.round(Number(value) || 0)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  }

  function escapeHtml(value) {
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function csvEscape(value) {
    var text = String(value == null ? "" : value);
    if (/[",\r\n]/.test(text)) {
      return '"' + text.replace(/"/g, '""') + '"';
    }
    return text;
  }

  function buildCsv() {
    var rows = [["keyword", "count", "countRate", "lnRevenue", "score"]];
    sortedKeywords({ minCount: 1, sortBy: keywordSortMode }).forEach(function (row) {
      rows.push([
        row.keyword,
        row.count,
        formatScore(keywordRate(row)) + "%",
        formatScore(row.revenue),
        formatScore(keywordScore(row))
      ]);
    });
    return rows.map(function (row) {
      return row.map(csvEscape).join(",");
    }).join("\n");
  }

  function buildListingCsv() {
    var rows = [["rank", "id", "sold", "salesText", "price", "priceText", "salesAmount", "lnRevenue", "title", "url", "capturedAt"]];
    listings.slice().sort(function (a, b) {
      return a.rank - b.rank;
    }).forEach(function (listing) {
      var salesAmount = salesAmountForListing(listing);
      var revenue = revenueForListing(listing);
      rows.push([
        listing.rank,
        listing.id,
        listing.sold,
        listing.salesText || "",
        formatScore(listing.price),
        listing.priceText || "",
        formatScore(salesAmount),
        formatScore(revenue),
        listing.title,
        listing.url,
        new Date(listing.capturedAt).toISOString()
      ]);
    });
    return rows.map(function (row) {
      return row.map(csvEscape).join(",");
    }).join("\n");
  }

  function timestampForFile() {
    return new Date().toISOString().replace(/[:.]/g, "-");
  }

  function downloadCsv(filename, csvText) {
    var blob = new Blob(["\ufeff" + csvText], {
      type: "text/csv;charset=utf-8"
    });
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.style.display = "none";
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(function () {
      URL.revokeObjectURL(url);
    }, 1000);
  }

  function ensurePanel() {
    if (panel) {
      return;
    }

    panel = document.createElement("div");
    panel.id = "temu-keyword-counter-panel";
    panel.innerHTML = [
      '<div class="temu-kc-header">',
      '  <div class="temu-kc-title">Temu Keyword Counter</div>',
      '  <div class="temu-kc-actions">',
      '    <button class="temu-kc-icon-btn" type="button" data-action="minimize" title="最小化">-</button>',
      '    <button class="temu-kc-btn" type="button" data-action="copy-keywords">关键词CSV</button>',
      '    <button class="temu-kc-btn" type="button" data-action="copy-listings">ListingCSV</button>',
      '    <button class="temu-kc-btn" type="button" data-action="reset">清除</button>',
      "  </div>",
      "</div>",
      '<div class="temu-kc-body">',
      '  <div class="temu-kc-stats">',
      '    <div class="temu-kc-stat"><div class="temu-kc-stat-label">Listing</div><div class="temu-kc-stat-value" data-stat="listings">0</div></div>',
      '    <div class="temu-kc-stat"><div class="temu-kc-stat-label">有销量</div><div class="temu-kc-stat-value" data-stat="sold">0</div></div>',
      '    <div class="temu-kc-stat"><div class="temu-kc-stat-label">关键词</div><div class="temu-kc-stat-value" data-stat="keywords">0</div></div>',
      "  </div>",
      '  <div class="temu-kc-status" data-role="status">Waiting for listings...</div>',
      '  <div class="temu-kc-tabs">',
      '    <button class="temu-kc-tab temu-kc-tab-active" type="button" data-action="view" data-view="keywords">关键词</button>',
      '    <button class="temu-kc-tab" type="button" data-action="view" data-view="listings">Listing</button>',
      "  </div>",
      '  <div class="temu-kc-sortbar">',
      '    <span class="temu-kc-sort-label">排序</span>',
      '    <button class="temu-kc-sort temu-kc-sort-active" type="button" data-action="sort" data-sort="count">Count</button>',
      '    <button class="temu-kc-sort" type="button" data-action="sort" data-sort="score">权重</button>',
      '    <button class="temu-kc-sort" type="button" data-action="sort" data-sort="revenue">ln销售额</button>',
      "  </div>",
      '  <div class="temu-kc-table-wrap" data-view-panel="keywords">',
      '    <table class="temu-kc-table">',
      "      <thead><tr>",
      '        <th class="temu-kc-col-keyword">Keyword</th>',
      '        <th class="temu-kc-col-count">Count</th>',
      '        <th class="temu-kc-col-revenue">ln销售额</th>',
      '        <th class="temu-kc-col-weight">权重</th>',
      "      </tr></thead>",
      "      <tbody></tbody>",
      "    </table>",
      "  </div>",
      '  <div class="temu-kc-table-wrap temu-kc-hidden" data-view-panel="listings">',
      '    <table class="temu-kc-table temu-kc-listing-table">',
      "      <thead><tr>",
      '        <th class="temu-kc-col-rank">#</th>',
      '        <th class="temu-kc-col-listing-sold">Sold</th>',
      '        <th class="temu-kc-col-sales-text">Text</th>',
      '        <th class="temu-kc-col-title">Title</th>',
      "      </tr></thead>",
      "      <tbody></tbody>",
      "    </table>",
      "  </div>",
      "</div>"
    ].join("");

    document.documentElement.appendChild(panel);
    tableBody = panel.querySelector('[data-view-panel="keywords"] tbody');
    listingTableBody = panel.querySelector('[data-view-panel="listings"] tbody');
    statusEl = panel.querySelector('[data-role="status"]');
    statListingsEl = panel.querySelector('[data-stat="listings"]');
    statSoldEl = panel.querySelector('[data-stat="sold"]');
    statKeywordsEl = panel.querySelector('[data-stat="keywords"]');

    panel.addEventListener("click", function (event) {
      var button = event.target.closest("button[data-action]");
      if (!button) {
        return;
      }

      var action = button.getAttribute("data-action");
      if (action === "reset") {
        resetState();
        scanListings();
        renderPanel();
      } else if (action === "copy-keywords") {
        downloadCsv("temu-keywords-" + timestampForFile() + ".csv", buildCsv());
        setStatus("关键词 CSV 已下载。");
      } else if (action === "copy-listings") {
        downloadCsv("temu-listings-" + timestampForFile() + ".csv", buildListingCsv());
        setStatus("Listing CSV 已下载。");
      } else if (action === "view") {
        activeView = button.getAttribute("data-view") || "keywords";
        renderPanel();
      } else if (action === "sort") {
        keywordSortMode = button.getAttribute("data-sort") || "count";
        renderPanel();
      } else if (action === "minimize") {
        panel.classList.toggle("temu-kc-minimized");
        button.textContent = panel.classList.contains("temu-kc-minimized") ? "+" : "-";
        button.title = panel.classList.contains("temu-kc-minimized") ? "展开" : "最小化";
      }
    });
  }

  function setStatus(text) {
    if (statusEl) {
      statusEl.textContent = text;
    }
  }

  function renderPanel() {
    ensurePanel();

    var allRows = sortedKeywords({ minCount: 1, sortBy: keywordSortMode });
    var rows = sortedKeywords({ minCount: MIN_KEYWORD_COUNT, sortBy: keywordSortMode });
    var topRows = rows.slice(0, TOP_LIMIT);
    var soldListings = listings.filter(function (listing) {
      return listing.sold > 0;
    }).length;

    statListingsEl.textContent = formatInt(listings.length);
    statSoldEl.textContent = formatInt(soldListings);
    statKeywordsEl.textContent = formatInt(allRows.length);
    updateActiveView();
    if (activeView === "listings") {
      setStatus("Listing debug: retaining latest " + MAX_LISTINGS + " rows.");
    } else {
      setStatus("Latest " + MAX_LISTINGS + " listings. ln销售额=ln(sold*price+1); 权重=ln销售额/count.");
    }

    if (!topRows.length) {
      tableBody.innerHTML = '<tr><td colspan="4"><div class="temu-kc-empty">No keywords yet.</div></td></tr>';
    } else {
      tableBody.innerHTML = topRows.map(function (row) {
        return [
          "<tr>",
          '  <td class="temu-kc-keyword">' + escapeHtml(row.keyword) + "</td>",
          '  <td class="temu-kc-num">' + formatInt(row.count) + "</td>",
          '  <td class="temu-kc-num">' + formatScore(row.revenue) + "</td>",
          '  <td class="temu-kc-num">' + formatScore(keywordScore(row)) + "</td>",
          "</tr>"
        ].join("");
      }).join("");
    }

    renderListingDebug();
  }

  function updateActiveView() {
    panel.querySelectorAll("[data-view-panel]").forEach(function (node) {
      node.classList.toggle("temu-kc-hidden", node.getAttribute("data-view-panel") !== activeView);
    });
    panel.querySelectorAll(".temu-kc-tab").forEach(function (button) {
      button.classList.toggle("temu-kc-tab-active", button.getAttribute("data-view") === activeView);
    });
    panel.querySelectorAll(".temu-kc-sort").forEach(function (button) {
      button.classList.toggle("temu-kc-sort-active", button.getAttribute("data-sort") === keywordSortMode);
    });
  }

  function renderListingDebug() {
    if (!listingTableBody) {
      return;
    }
    if (!listings.length) {
      listingTableBody.innerHTML = '<tr><td colspan="4"><div class="temu-kc-empty">No listings yet.</div></td></tr>';
      return;
    }

    listingTableBody.innerHTML = listings.slice().sort(function (a, b) {
      return a.rank - b.rank;
    }).map(function (listing) {
      var soldClass = listing.sold > 0 ? "temu-kc-num" : "temu-kc-num temu-kc-missing";
      return [
        "<tr>",
        '  <td class="temu-kc-num">' + formatInt(listing.rank) + "</td>",
        '  <td class="' + soldClass + '">' + formatInt(listing.sold) + "</td>",
        '  <td class="temu-kc-sales-text">' + escapeHtml(listing.salesText || "-") + "</td>",
        '  <td class="temu-kc-listing-title" title="' + escapeHtml(listing.id) + '">' + escapeHtml(listing.title) + "</td>",
        "</tr>"
      ].join("");
    }).join("");
  }

  function scanListings() {
    ensurePanel();

    var cards = Array.from(document.querySelectorAll(CARD_SELECTOR));
    var added = 0;
    cards.forEach(function (card, index) {
      var item = parseCard(card, index + 1);
      if (!item || seenGoodsIds.has(item.id)) {
        return;
      }
      seenGoodsIds.add(item.id);
      addListing(item);
      added += 1;
    });

    if (added > 0 || !listings.length) {
      renderPanel();
    }
    if (added > 0) {
      setStatus("Added " + added + " listings. Retained " + listings.length + "/" + MAX_LISTINGS + ".");
    }
  }

  function scheduleScan() {
    window.clearTimeout(scanTimer);
    scanTimer = window.setTimeout(scanListings, SCAN_DEBOUNCE_MS);
  }

  function resetState() {
    seenGoodsIds = new Set();
    listings = [];
    keywordStats = new Map();
  }

  function startObserver() {
    var observer = new MutationObserver(scheduleScan);
    observer.observe(document.documentElement, {
      childList: true,
      subtree: true
    });
  }

  ensurePanel();
  loadBlacklist().then(function () {
    scanListings();
    startObserver();
  });

  window.__temuKeywordCounterDebug = {
    parseSold: parseSold,
    extractKeywords: extractKeywords,
    scanListings: scanListings,
    getListings: function () {
      return listings.slice();
    },
    getKeywords: function () {
      return sortedKeywords({ minCount: 1 });
    },
    getKeywordSources: function (keyword) {
      var row = keywordStats.get(keyword);
      return row ? row.sources.slice() : [];
    }
  };
})();
