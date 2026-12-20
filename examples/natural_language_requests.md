# Example Natural Language Requests

Each row shows how a request maps to a calculation. Rates in `inputs` are
decimals unless `rate_unit` is `"percent"`. Values are illustrative.

## Time value of money

| Natural language request | Calculation | Inputs |
|---|---|---|
| "What is the present value of $1,000 received in 5 years at 8% annually?" | `pv` | `{"future_value": 1000, "rate": 0.08, "years": 5}` |
| "If I invest $1,000 at 12% compounded monthly for 5 years, what will I have?" | `fv` | `{"present_value": 1000, "rate": 0.12, "years": 5, "compounding_frequency": 12}` |
| "What is the NPV of cash flows -100, 60, 60 discounted at 10%?" | `npv` | `{"cash_flows": [-100, 60, 60], "rate": 0.10}` |
| "Monthly cash flows of -1000 then 300 for four months; annual discount rate 12%." | `npv` | `{"cash_flows": [-1000, 300, 300, 300, 300], "rate": 0.12, "periods_per_year": 12}` |
| "What is the IRR of cash flows -100, 230, -132?" | `irr` | `{"cash_flows": [-100, 230, -132]}` -> raises `ambiguous_solution` with roots 10% and 20%; do not report a single IRR |
| "List every IRR for cash flows -1, 3, -2." | `irr_candidates` | `{"cash_flows": [-1, 3, -2]}` |
| "Cash flows are -100, 230, -132: IRR is ambiguous, what is the MIRR if outflows are financed at 10% and inflows reinvested at 12%?" | `mirr` | `{"cash_flows": [-100, 230, -132], "finance_rate": 0.10, "reinvestment_rate": 0.12}` |
| "Present value of $100 per year for 5 years at 8%, payments at year end?" | `annuity_pv` | `{"payment": 100, "rate": 0.08, "years": 5, "timing": "end"}` |
| "What is the monthly payment on a $100,000 30-year mortgage at 6%?" | `annuity_payment` | `{"rate": 0.06, "years": 30, "compounding_frequency": 12, "present_value": 100000}` |
| "How much must I deposit each year at 6% to accumulate $100,000 in 10 years?" | `annuity_payment` | `{"rate": 0.06, "years": 10, "future_value": 100000}` |
| "Value a perpetuity paying $100 per year at an 8% discount rate." | `perpetuity_pv` | `{"payment": 100, "rate": 0.08}` |
| "What is the present value of a perpetuity growing 4% from a next payment of $2, discounted at 10%?" | `growing_perpetuity_pv` | `{"payment": 2, "rate": 0.10, "growth_rate": 0.04}` |
| "What is the effective annual rate for a 12% nominal rate compounded monthly?" | `ear` | `{"nominal_rate": 0.12, "compounding_frequency": 12}` |

## Corporate finance

| Natural language request | Calculation | Inputs |
|---|---|---|
| "Risk-free rate 4%, beta 1.2, market risk premium 6%: what is the cost of equity?" | `capm` | `{"risk_free_rate": 0.04, "beta": 1.2, "market_risk_premium": 0.06}` |
| "Cost of equity from next dividend $2, price $40, growth 5%." | `cost_of_equity` | `{"method": "dividend_growth", "dividend_per_share": 2, "price": 40, "growth_rate": 0.05}` |
| "Pre-tax cost of debt 8%, tax rate 30%: after-tax cost of debt?" | `after_tax_cost_of_debt` | `{"cost_of_debt": 0.08, "tax_rate": 0.30}` |
| "Equity value 600, debt value 400, cost of equity 12%, pre-tax cost of debt 8%, tax 30%: WACC?" | `wacc` | `{"equity_value": 600, "debt_value": 400, "cost_of_equity": 0.12, "cost_of_debt": 0.08, "tax_rate": 0.30}` |
| "Same WACC, but all rates are percentages: 12, 8 and 30." | `wacc` | `{"equity_value": 600, "debt_value": 400, "cost_of_equity": 12, "cost_of_debt": 8, "tax_rate": 0.30}`, `rate_unit: "percent"` (tax_rate is a fraction and is not converted) |

## Investment valuation

| Natural language request | Calculation | Inputs |
|---|---|---|
| "Next dividend $3, required return 10%, perpetual growth 5%: what is the share worth?" | `gordon_growth` | `{"dividend_next_period": 3, "required_return": 0.10, "growth_rate": 0.05}` |
| "Terminal value of year-5 free cash flow of 100 growing 3% forever, discounted at 10%." | `terminal_value` | `{"last_cash_flow": 100, "discount_rate": 0.10, "method": "gordon", "growth_rate": 0.03}` |
| "Terminal value using 8x year-5 EBITDA of 200." | `terminal_value` | `{"last_cash_flow": 200, "discount_rate": 0.10, "method": "exit_multiple", "exit_multiple": 8, "metric": 200}` |
| "DCF with free cash flows 100, 110, 121, WACC 10%, terminal growth 3%." | `dcf` | `{"free_cash_flows": [100, 110, 121], "discount_rate": 0.10, "terminal_growth_rate": 0.03}` |
| "Same DCF with exit multiple 8x on year-3 metric 200, net debt 200, 100 shares." | `dcf` | `{"free_cash_flows": [100, 110, 121], "discount_rate": 0.10, "exit_multiple": 8, "terminal_metric": 200, "net_debt": 200, "shares_outstanding": 100}` |
| "Same DCF assuming cash flows arrive mid-year instead of year-end." | `dcf` | `{"free_cash_flows": [100, 110, 121], "discount_rate": 0.10, "terminal_growth_rate": 0.03, "mid_year_convention": true}` |
| "Dividends per share 1.00 next year and 1.10 the year after, required return 10%, growth 4% thereafter." | `ddm` | `{"dividends": [1.0, 1.1], "required_return": 0.10, "terminal_growth_rate": 0.04}` |

## Bond valuation

| Natural language request | Calculation | Inputs |
|---|---|---|
| "Price a 5-year bond, face 1000, 8% annual coupon, yield 6%." | `bond_price` | `{"face_value": 1000, "coupon_rate": 0.08, "ytm": 0.06, "years_to_maturity": 5}` |
| "Price a 10-year 8% semiannual coupon bond at a 6% yield." | `bond_price` | `{"face_value": 1000, "coupon_rate": 0.08, "ytm": 0.06, "years_to_maturity": 10, "coupons_per_year": 2}` |
| "A bond pays 8% annually, matures in 5 years, trades at 900: what is its YTM?" | `bond_ytm` | `{"price": 900, "face_value": 1000, "coupon_rate": 0.08, "years_to_maturity": 5}` |
| "Current yield of an 8% coupon bond priced at 900?" | `current_yield` | `{"face_value": 1000, "coupon_rate": 0.08, "price": 900}` |
| "Macaulay and modified duration of a 5-year 8% bond yielding 8%." | `macaulay_duration`, `modified_duration` | `{"face_value": 1000, "coupon_rate": 0.08, "ytm": 0.08, "years_to_maturity": 5}` |
| "Convexity of the same bond." | `convexity` | `{"face_value": 1000, "coupon_rate": 0.08, "ytm": 0.08, "years_to_maturity": 5}` |
| "Price a bond with 2.25 years left and semiannual coupons." | `bond_price` | Rejected: fractional coupon periods are not supported by the coupon-date model; use the settlement-date functions instead |
| "Price a 6% semiannual bond, face 1000, settled 2026-07-01, maturing 2028-10-01, at a 5% yield; give clean price and accrued interest." | `bond_price_on_date` | `{"face_value": 1000, "coupon_rate": 0.06, "settlement_date": "2026-07-01", "maturity_date": "2028-10-01", "ytm": 0.05, "coupons_per_year": 2}` |
| "How much accrued interest has built up on an 8% semiannual bond settled 2026-07-01 and maturing 2026-10-01 under 30/360?" | `accrued_interest` | `{"face_value": 1000, "coupon_rate": 0.08, "settlement_date": "2026-07-01", "maturity_date": "2026-10-01", "coupons_per_year": 2, "day_count": "30/360"}` |
| "A 6% semiannual bond maturing 2030-10-01 is quoted at a clean price of 1000 on settlement 2026-07-01: what is its YTM?" | `bond_ytm_on_date` | `{"clean_price": 1000, "face_value": 1000, "coupon_rate": 0.06, "settlement_date": "2026-07-01", "maturity_date": "2030-10-01", "coupons_per_year": 2}` |
| "Modified duration and convexity of that bond at a 5% yield, settled 2026-07-01." | `modified_duration_on_date`, `convexity_on_date` | `{"face_value": 1000, "coupon_rate": 0.06, "ytm": 0.05, "settlement_date": "2026-07-01", "maturity_date": "2030-10-01", "coupons_per_year": 2}` |

## Financial ratios

| Natural language request | Calculation | Inputs |
|---|---|---|
| "Revenue 1000, COGS 600: gross margin?" | `gross_margin` | `{"revenue": 1000, "cost_of_goods_sold": 600}` |
| "Net income 120 on equity 800: ROE?" | `roe` | `{"net_income": 120, "shareholders_equity": 800}` |
| "Price 50, EPS 4: P/E?" | `pe_ratio` | `{"price_per_share": 50, "earnings_per_share": 4}` |
| "Here is my income statement and balance sheet data: compute all ratios you can." | `financial_ratios` | `{"inputs": {"revenue": 1000, "cost_of_goods_sold": 600, "net_income": 120, "total_assets": 2000, "current_assets": 500, "current_liabilities": 250}}` -> ratios with missing inputs are listed under `skipped` |
| "P/E 20 with 10% earnings growth: PEG?" | `peg_ratio` | `{"pe_ratio": 20, "earnings_growth_rate": 0.10}` |
| "Here are the statements in percent terms: revenue 1000, COGS 600, price 50, EPS 4, earnings growth 10%." | `financial_ratios` | `{"inputs": {"revenue": 1000, "cost_of_goods_sold": 600, "price_per_share": 50, "earnings_per_share": 4, "earnings_growth_rate": 10}}`, `rate_unit: "percent"` (only `earnings_growth_rate` is converted to 0.10; amounts and P/E multiple are untouched) |

## Portfolio and risk

| Natural language request | Calculation | Inputs |
|---|---|---|
| "60% in an asset expected to return 10%, 40% in one expected to return 15%: expected return?" | `portfolio_return` | `{"weights": [0.6, 0.4], "expected_returns": [0.10, 0.15]}` |
| "Portfolio volatility with weights 60/40 and covariance matrix [[0.04, 0.006], [0.006, 0.09]]?" | `portfolio_volatility` | `{"weights": [0.6, 0.4], "covariance_matrix": [[0.04, 0.006], [0.006, 0.09]]}` |
| "Two perfectly correlated assets (covariance [[0.04, 0.06], [0.06, 0.09]]), weights 60/40: portfolio variance?" | `portfolio_variance` | `{"weights": [0.6, 0.4], "covariance_matrix": [[0.04, 0.06], [0.06, 0.09]]}` (singular PSD matrix is accepted) |
| "Beta from asset returns 10%, 5%, -2%, 8% and market returns 8%, 4%, -1%, 6%." | `beta` | `{"asset_returns": [0.10, 0.05, -0.02, 0.08], "market_returns": [0.08, 0.04, -0.01, 0.06]}` |
| "Sharpe ratio for a 12% expected return, 3% risk-free rate and 18% volatility." | `sharpe_ratio` | `{"expected_return": 0.12, "risk_free_rate": 0.03, "volatility": 0.18}` |
| "Same Sharpe ratio, inputs given in percent: 12, 3, 18." | `sharpe_ratio` | `{"expected_return": 12, "risk_free_rate": 3, "volatility": 18}`, `rate_unit: "percent"` |
