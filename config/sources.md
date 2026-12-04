# 英文文章來源清單

這份清單記錄適合做 i+1 閱讀的英文文章來源，以及每個來源在這套 pipeline 裡**實際能不能自動抓**。

- **狀態欄**是 2026-12-04 用 `PolyglotReaderBot/1.0` 這個 User-Agent 實測的結果，每個來源抽樣最新一篇。網站隨時可能改版，抓不到時請重新驗證（方法見文末）。
- **RSS 字數**指 RSS 裡附的內文字數。字數很少代表只有摘要，要設 `full_text_in_rss: false` 讓程式去抓整頁。
- **整頁字數**是用 trafilatura 抓整頁正文的結果。抽樣的那篇如果低於 `min_word_count: 350`，會被當成短文跳過，但不代表整個來源都是短文。

## 1. 已在 `feeds.yaml` 啟用

| 來源 | 類型 | RSS | 狀態 | 備註 |
| --- | --- | --- | --- | --- |
| The Conversation – Global | 學者寫的時事分析 | `https://theconversation.com/global/articles.atom` | ✅ RSS 有全文 | 學術但平易，搭配詞與篇章轉折語很多，首選 |
| The Verge | 科技 | `https://www.theverge.com/rss/index.xml` | ✅ 抓整頁（約 800 字） | RSS 只剩約 110 字摘要，已改 `full_text_in_rss: false` |
| MIT Technology Review | 科技、AI | `https://www.technologyreview.com/feed/` | ✅ 抓整頁 | 部分文章有付費牆 |
| Hacker News（150 分以上） | 工程、雜項 | `https://hnrss.org/frontpage?points=150` | ✅ 抓整頁 | 連到各種網站，品質不一，常有 GitHub、PDF 或短文被跳過 |
| Quanta Magazine | 數學、物理、生物科普 | `https://api.quantamagazine.org/feed/` | ✅ 抓整頁（約 2000 字） | 長篇敘事，用字精準 |
| Aeon | 哲學、思想長文 | `https://aeon.co/feed.rss` | ✅ 抓整頁 | 長文品質極高，但會混到影片頁（字數不足會自動跳過） |

## 2. 已驗證可抓、還沒加進 `feeds.yaml`

| 來源 | 類型 | RSS | RSS 字數 → 整頁字數 | 適合度 |
| --- | --- | --- | --- | --- |
| Psyche（Aeon 姊妹站） | 心理、人生指南 | `https://psyche.co/feed` | 24 → 1788 | ⭐⭐⭐ 口語化的長篇散文，片語動詞多 |
| Smithsonian Magazine | 歷史、文化、科學 | `https://www.smithsonianmag.com/rss/latest_articles/` | 42 → 950 | ⭐⭐⭐ |
| BBC News | 國際新聞 | `https://feeds.bbci.co.uk/news/rss.xml` | 22 → 686 | ⭐⭐ 新聞體，句子短 |
| Wired | 科技、文化 | `https://www.wired.com/feed/rss` | 17 → 660 | ⭐⭐ 部分文章有付費牆 |
| Nautilus | 科學隨筆 | `https://nautil.us/feed/` | 22 → 490 | ⭐⭐ |
| Ars Technica | 科技 | `https://feeds.arstechnica.com/arstechnica/index` | 258 → 352 | ⭐⭐ RSS 只有前段，要抓整頁 |
| Vox | 時事解說 | `https://www.vox.com/rss/index.xml` | 475 → 472 | ⭐⭐ RSS 有全文 |
| The Guardian – Science | 科學新聞 | `https://www.theguardian.com/science/rss` | 78 → 331 | ⭐⭐ 抽樣那篇偏短；Guardian 另有官方 Open Platform API |

想加入的話，把下面這段貼到 `config/feeds.yaml` 的 `feeds:` 底下，再依上表調整：

```yaml
  - name: "Psyche"
    url: "https://psyche.co/feed"
    category: "essay"
    full_text_in_rss: false

  - name: "Smithsonian Magazine"
    url: "https://www.smithsonianmag.com/rss/latest_articles/"
    category: "culture"
    full_text_in_rss: false
```

## 3. 不能自動抓，請用 `--clipboard`

這些網站會擋自動抓取。pipeline **不會**偽裝成瀏覽器去繞過封鎖。請在瀏覽器打開文章，複製全文後執行 `uv run polyglot --clipboard`。

| 來源 | 類型 | 狀況 |
| --- | --- | --- |
| The Atlantic | 長篇評論、散文 | ❌ 文章頁回 403。RSS 標題仍可當閱讀清單（已在 `feeds.yaml` 停用） |
| NPR | 新聞 | ❌ 防火牆擋含「Bot」的 User-Agent（已在 `feeds.yaml` 停用） |
| The New Yorker、The Economist、NYT、FT | 長篇、評論 | 未實測。有付費牆，訂閱後用 `--clipboard` 最穩 |

## 4. 挑文章的小原則

- **評論、分析、散文 > 快訊。** 片語動詞、搭配詞和篇章轉折語（*by and large*、*at odds with*）多半出現在論述型文章，短新聞句型單調。
- **600–2000 字最剛好。** 太短挑不滿 5 個表達，太長逐一標記會很累。
- **主題熟悉、用字陌生。** 讀自己懂的領域，注意力才能放在「怎麼說」而不是「在說什麼」。
- **同一來源連讀幾篇。** 同一位作者或主題的慣用說法會重複出現，`LEARNING` 的加權正好派上用場。

## 重新驗證某個來源

不想動到正式資料的話，可以把輸出寫到暫存資料夾：

```bash
# 已在 feeds.yaml 的來源：用名稱
uv run polyglot --rss "The Verge" --limit 1 --non-interactive \
  --data-dir /tmp/polyglot-check --output-dir /tmp/polyglot-check/out

# 還沒加入的來源：直接給 RSS 網址（自動判斷 RSS 是否有全文）
uv run polyglot --rss https://api.quantamagazine.org/feed/ --limit 1 --non-interactive \
  --data-dir /tmp/polyglot-check --output-dir /tmp/polyglot-check/out
```

能產出 `review_prompt.md` 就代表可以抓。出現 `403`、`timed out`，或每篇都被判定 `too short`，就照第 3 節改用 `--clipboard`，或調整 `full_text_in_rss`。
