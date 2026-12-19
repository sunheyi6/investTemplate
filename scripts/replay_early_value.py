"""V5.5.24-r11 左侧买入复核。只核算价格与现金条件，不生成交易指令。"""

from pathlib import Path
from math import isfinite

import yaml


CONFIG = Path(__file__).resolve().parents[1] / "config"


def read_yaml(name):
    return yaml.safe_load((CONFIG / name).read_text(encoding="utf-8"))


def ttm(periods):
    annual, interim, prior_interim = periods
    return annual + interim - prior_interim


def evaluate(case, quote, rules, tax=0.20):
    at, price, fx, vhsi = quote
    if case["latest_input"] > at or case["report_date"] > case["latest_input"].date():
        raise ValueError("资料晚于复核时点")
    policy = rules["early_value"]
    target = policy["operating_cash_return_min"]
    shares = case["shares"]
    if not all(isfinite(v) and v > 0 for v in (price, fx, shares, target, vhsi)) or not 0 <= tax <= 1:
        raise ValueError("价格、汇率、股数、目标回报、波幅或税率无效")
    market = price * fx * shares
    profit = ttm(case["profit"])
    if profit <= 0 or min(case["profit"][:2]) <= 0:
        raise ValueError("盈利条件不适用，转专项核查")
    fcf = ttm(case["operating"]) - case["ttm_capex"]
    cash = fcf - sum(case["other_cash_costs"])
    if "warning_floor" in case and case["warning_at"] <= at:
        if not isfinite(case["warning_floor"]) or case["warning_floor"] <= 0:
            raise ValueError("预告低端非正或无效，转专项核查")
        cash *= min(1, case["warning_floor"] / profit)
    capital = case["broad_net_cash"] - sum(case["reserves"].values())
    liquid = capital - case["timed"]
    renewal = case["renewal_per_year"]
    dividend = case.get("company_dividend", case["dividend_hkd"] * shares * fx)
    personal = case["dividend_hkd"] * (1 - tax) / price
    if not all(isfinite(v) and v >= 0 for v in [*case["reserves"].values(),
            *case["other_cash_costs"], case["timed"], case["financing"],
            case["ttm_capex"], renewal, dividend, personal]):
        raise ValueError("现金储备、支出和分配必须为非负有限值")
    # 历史期后已知付款只在起始余额中扣一次。压力测试从评估时点向后推。
    path = [liquid]
    for year in range(1, policy["stress_years"] + 1):
        last = cash * (1 - policy["annual_stress_decline"]) ** year - renewal
        path.append(path[-1] + last - dividend)
    cost = market - capital
    surplus = cash - renewal - target * cost
    limit = min(capital + (cash - renewal) / target,
                capital / policy["economic_net_cash_ratio_min"]) / (shares * fx)
    checks = {
        "资产专项": cost > 0,
        "经济现金": capital / market >= policy["economic_net_cash_ratio_min"],
        "融资": case["financing"] / market <= rules["financing_cash_obligations_to_market_cap_max_for_entry"],
        "经营现金回报": surplus >= 0,
        "三年压力": last > 0 and min(path) > 0,
        "波幅复核": vhsi < 27,
    }
    # 旧版只看报表时点的即时口径。股息书面例外、历史位置及组合风控须另作判断。
    regular_cash = (case["broad_net_cash"] - case["timed"]
                    - sum(case["reserves"][k] for k in case["regular_reserves"]))
    regular = {
        "TTM盈利收益率": profit / market >= rules["ttm_earnings_yield_min"],
        "审慎即时现金压力": regular_cash / market >= rules["immediate_net_cash_to_market_cap_min"],
        "融资": checks["融资"],
    }
    return dict(regular_blockers=[key for key, ok in regular.items() if not ok],
                regular_cash_ratio=regular_cash / market,
                market=market, pe=market / profit, static_pe=market / case["annual_profit"],
                earnings_yield=profit / market, yield_net=personal, fcf=fcf,
                capital=capital, liquid=liquid, cash=cash, dividend=dividend,
                retention=cash - renewal - dividend, surplus=surplus,
                cash_return=(cash - renewal) / cost if cost > 0 else None,
                price_limit=limit, stress_cash=last, balances=path,
                income_gap=max(policy["ordinary_yield_preference"] - personal, 0) * market,
                blockers=[key for key, ok in checks.items() if not ok])


def main():
    rules = read_yaml("../archive/templates/V5.5.24-r11-policy-snapshot/config/template-version.yaml")["rules"]
    for case in read_yaml("early-value-cases.yaml")["cases"]:
        for quote in case["quotes"]:
            row = evaluate(case, quote, rules)
            status = "、".join(row["blockers"]) or "数值通过，另核分配、治理与组合"
            rate = row["cash_return"]
            print(case["symbol"], quote[0], quote[1], status,
                  "扣现经营回报", f"{rate:.2%}" if rate is not None else "不适用")
            print("常规财务阻碍", "、".join(row["regular_blockers"]) or "未命中，另查分红和分位")
            print(" ".join(f"{k}={v:.5f}" for k, v in row.items() if isinstance(v, float)))
            print("即时资金及未来三年余额", [round(v, 5) for v in row["balances"]])


if __name__ == "__main__":
    main()
