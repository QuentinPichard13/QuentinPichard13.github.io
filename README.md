# Model portfolio site

Source of <https://quentinpichard13.github.io>: a model equity portfolio run by Quentin Pichard to practise the job of a fund manager. It starts on 14 September 2026 with a notional CHF 100,000 and is measured daily against the MSCI World. Trades up to 15 December 2026 were entered on 22 December 2026, at the closing prices of their dates. Model portfolio, not investment advice.

## Add a trade
1. Open `register/trade_register.xlsx`, add a row to the Trades sheet (yellow cells only) and save.
2. Upload the file to `register/` on GitHub under the same name.
3. The trade appears after the next daily run. To see it sooner, run the workflow by hand from the Actions tab. If the price cell is empty, the closing price of the day is used.

A buy is paid by selling the MSCI World ETF. Only the stocks bought on the start date are paid from the starting cash, and the ETF takes the rest, minus CHF 100 kept for fees and rounding.

## Add an investment case
1. Click the file of the company below. It opens in GitHub's editor.
2. Replace its content with the text, about 500 to 600 words, then click **Commit changes**. The site is updated within a few minutes.

| Company | File |
|---|---|
| Raiffeisen Bank International | [RBI.md](https://github.com/QuentinPichard13/QuentinPichard13.github.io/edit/main/site/content/cases/RBI.md) |
| Nasdaq, Inc. | [NDAQ.md](https://github.com/QuentinPichard13/QuentinPichard13.github.io/edit/main/site/content/cases/NDAQ.md) |
| Nexans | [NEX.md](https://github.com/QuentinPichard13/QuentinPichard13.github.io/edit/main/site/content/cases/NEX.md) |
| FinecoBank | [FBK.md](https://github.com/QuentinPichard13/QuentinPichard13.github.io/edit/main/site/content/cases/FBK.md) |
| VusionGroup | [VU.md](https://github.com/QuentinPichard13/QuentinPichard13.github.io/edit/main/site/content/cases/VU.md) |
| AST SpaceMobile | [ASTS.md](https://github.com/QuentinPichard13/QuentinPichard13.github.io/edit/main/site/content/cases/ASTS.md) |
| DEUTZ AG | [DEZ.md](https://github.com/QuentinPichard13/QuentinPichard13.github.io/edit/main/site/content/cases/DEZ.md) |
| Belimo | [BEAN.md](https://github.com/QuentinPichard13/QuentinPichard13.github.io/edit/main/site/content/cases/BEAN.md) |

For a new stock, create a file named after its ticker in the same folder. Until the file has a text, the site shows "Write-up in preparation".

The text is simple Markdown:
```
## Investment case
A paragraph. Leave a blank line between paragraphs.

## Key risks
- **Demand:** a point in a list
- Another point, with a [source](https://example.com)
```
Tables and images are not supported.

### Thesis tracker
Add this at the end of a case, with two or three lines. It is shown on the card, under the summary. Each line starts with `On track:` or `To watch:`.
```
## Thesis tracker
- On track: sales growth above 20% in 2026
- To watch: debt below three times EBITDA

Reviewed on 23 December 2026.
```

## Process, monthly memo, stocks followed but not bought
Each has one file in `site/content/`. As long as a file has no text, its page or section stays out of the menu and of the site.

| Part | File | Format |
|---|---|---|
| Process page | [process.md](https://github.com/QuentinPichard13/QuentinPichard13.github.io/edit/main/site/content/process.md) | Text with `##` headings |
| Portfolio memo page | [memos.md](https://github.com/QuentinPichard13/QuentinPichard13.github.io/edit/main/site/content/memos.md) | One memo per month, the latest at the top. Each starts with `# December 2026`, then `##` headings. The returns of the month are added automatically |
| Followed, not bought | [followed.md](https://github.com/QuentinPichard13/QuentinPichard13.github.io/edit/main/site/content/followed.md) | Each company starts with `# Company name`, then the text |

## Risk figures
Volatility, worst fall and beta are calculated in the page from the daily values. The contribution of each line comes from the daily run, in `contribution` of `site/data/portfolio.json`, since the start and by month.

## Daily update
`.github/workflows/site.yml` runs in the night, Tuesday to Saturday from 00:17 UTC. GitHub can start a run hours late or drop it, so there are three attempts; the later ones do nothing if the close is already there. It fetches the previous closes, recalculates the portfolio, saves the result in `site/data/` and publishes the site. If a price or a rate is missing, it stops and the last valid data stays online. A past value that changes is recorded in `site/data/revisions.csv`.

Yahoo sometimes leaves the latest closes out of its history for a few days. They are remembered in `site/data/kept_closes.json` until the history has them.

## Price source
All market data goes through `pipeline/market.py`. Prices come from Yahoo Finance, which is unofficial access and may be blocked. Exchange rates come from the European Central Bank.

To use another provider, such as EODHD, replace `fetch_prices(symbol, start, end)` in that file. It must return the same `Series` object: closes, lows, highs, dividends and splits by date, unadjusted. `yahoo_symbol` gives the ticker format and may need changing too. Keep any API key in the repository secrets.

## Run it locally
```
pip install -r pipeline/requirements.txt pytest
python -m pytest pipeline/tests && node --test site-tests/*.test.mjs
python -m http.server -d site
```
The site is then at <http://localhost:8000>.
