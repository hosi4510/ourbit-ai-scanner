# Research Source Register

This is a curated starting register, not a claim that the scanner has read or learned every listed book. Links were checked during the foundation work; verify current exchange rules again before using them in calculations.

## A. Academic research and statistical foundations

| Source | Why it matters | How OURBIT should use it | Evidence |
|---|---|---|---|
| Andrew W. Lo, Harry Mamaysky & Jiang Wang, “Foundations of Technical Analysis: Computational Algorithms, Statistical Inference, and Empirical Implementation,” Journal of Finance 55(4), 2000. [NBER working paper](https://www.nber.org/papers/w7613) | Formalizes technical pattern recognition and tests whether chart patterns contain incremental information. It also highlights subjectivity in visual chart reading. | Treat chart patterns as algorithmic, reproducible hypotheses. Define swing/pattern rules exactly and test conditional return distributions, not visual impressions. | Tier A |
| David H. Bailey, Jonathan Borwein, Marcos López de Prado & Qiji Jim Zhu, “The Probability of Backtest Overfitting,” Journal of Computational Finance, 2015/2017. [SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2326253) · [University repository](https://scholarworks.wmich.edu/math_pubs/42/) | Explains why repeated strategy selection on the same historical data can produce misleading results; proposes CSCV/PBO methods. | Track every parameter/variant tried; keep untouched test data; consider PBO/CSCV when enough independent trials/data exist. | Tier A |
| David H. Bailey et al., “Pseudo-Mathematics and Financial Charlatanism: The Effects of Backtest Overfitting on Out-of-Sample Performance,” Notices of the AMS, 2014. [SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstractid=2308659) | Explains how searching many configurations can manufacture impressive in-sample performance. | Do not tune thresholds against the same sample used to report performance. | Tier A |
| Marcos López de Prado, *Advances in Financial Machine Learning*, Wiley, 2018. [Wiley](https://www.wiley.com/en-us/shop/general-finance-investments/advances-in-financial-machine-learning-p-9781119482086) | Advanced reference for financial ML, labeling, purged validation, sample weights and backtest design. | Later-stage reference only. Do not add ML complexity before reliable labels, clean data and a defensible baseline exist. | Tier B (book) |

## B. Core textbooks and practitioner references

| Source | Main curriculum contribution | How OURBIT should use it | Evidence |
|---|---|---|---|
| John J. Murphy, *Technical Analysis of the Financial Markets*. [Penguin Random House](https://www.penguinrandomhouse.com/books/350647/technical-analysis-of-the-financial-markets-by-john-j-murphy/) | Trend, chart construction, support/resistance, volume, indicators and intermarket context. | Build a shared vocabulary and generate testable definitions. Textbook conventions are not assumed profitable. | Tier B |
| Al Brooks, *Trading Price Action Trends*. | Candle-by-candle price action, trends, ranges, breakouts and pullbacks. | Convert only clearly definable concepts into rules; avoid subjective discretionary descriptions. | Tier B |
| Mark Douglas, *Trading in the Zone*. | Probabilistic thinking, discipline and uncertainty. | Use as process/behavioral guidance, not a signal-generation source. | Tier B |
| Van K. Tharp, *Trade Your Way to Financial Freedom*. | Position sizing, risk units, expectancy and system design. | Review position sizing and risk-of-ruin assumptions; adapt formulas to USDT-M contract mechanics. | Tier B |
| David Aronson, *Evidence-Based Technical Analysis*. | Statistical testing and skepticism toward data-mined indicators. | Use as a bridge between technical-analysis hypotheses and statistical validation. | Tier B |
| Larry Harris, *Trading and Exchanges: Market Microstructure for Practitioners*. [Oxford Academic](https://academic.oup.com/book/52292) | Liquidity, order books, spreads, trading costs and market structure. | Guide later microstructure research; OHLCV proxies must not be described as actual order-flow evidence. | Tier B |
| Ernest P. Chan, *Quantitative Trading: How to Build Your Own Algorithmic Trading Business*, 2nd ed. (2021). [Wiley](https://www.wiley.com/en-us/shop/general-finance-investments/quantitative-trading-how-to-build-your-own-algorithmic-trading-business-2nd-edition-p-9781119800064) | Strategy research, backtesting, costs, selection bias, drawdowns and robustness. | Use to design the first reproducible historical validation harness and strategy comparison process. | Tier B |
| Ernest P. Chan, *Quantitative Trading: How to Build Your Own Algorithmic Trading Business*, revised 2nd ed. (2026). [Wiley](https://www.wiley.com/en-us/shop/general-finance-investments/quantitative-trading-how-to-build-your-own-algorithmic-trading-business-revised-edition-2nd-edition-p-9781394378043) | Updated material on backtests, code examples and changing market regimes. | Use as a current practitioner reference; verify each proposed technique independently on OURBIT data. | Tier B |
| CME Group, “Proper Position Size.” [CME education](https://www.cmegroup.com/education/courses/trade-and-risk-management/proper-position-size) | Connects position size to account risk budget and a logically placed stop. | Independently recompute quantity and expected loss from stop distance and contract value; adapt to OURBIT contract rules. | Tier B (institutional education) |

## C. Official OURBIT mechanics — highest priority for exchange-specific rules

| Official source | Facts to verify/use | Link |
|---|---|---|
| OURBIT Common Q&As | Perpetual futures, fair/mark price, fee examples, PnL and liquidation definitions. Fee values can change; never hard-code from an old article without current confirmation. | https://www.ourbit.com/support/articles/360044646991 |
| OURBIT Futures Trading Tutorial (App) | USDT-M scope, isolated/cross margin and order mechanics. | https://www.ourbit.com/support/articles/17827791511238 |
| OURBIT Funding Rate Mechanism | Funding direction, calculation and settlement timing. The page notes that the schedule can change in extreme conditions. | https://www.ourbit.com/support/articles/17827791509721 |
| OURBIT Liquidation and Risk Limit | Fair-price liquidation trigger, maintenance margin and tiered risk limits. | https://www.ourbit.com/support/articles/17827791509718 |
| OURBIT Fair Price | Fair-price/mark-price methodology and its role in unrealized PnL and liquidation. | https://www.ourbit.com/support/articles/360044199872 |

**Important exchange-specific caution:** Ourbit's public help pages and contract pages can differ by product, region, account tier or later rule changes. For each symbol, prefer current contract metadata/risk-limit/fee data from the exchange over generic textbook assumptions. Record the retrieval timestamp and source URL alongside any cached parameter.

## D. Source use rules

- Academic evidence is context-dependent. Lo, Mamaysky and Wang studied historical US equities, not OURBIT altcoin perpetuals; their results do not establish an edge in crypto futures.
- A textbook is a source of concepts, not a guarantee of predictive value.
- Official exchange documentation governs contract mechanics, not whether a strategy makes money.
- Practitioner concepts such as order blocks, fair value gaps, liquidity sweeps and Wyckoff labels must be operationally defined and tested. An OHLCV proxy is not evidence of institutional intent.
- If a link becomes unavailable, replace it only with an equivalent primary or reputable source and record the substitution.
