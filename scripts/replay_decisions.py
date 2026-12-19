"""r12 个股历史回放及 r13 经营韧性复核。计算可比条件，不把作者操作、仓位或后验收益传入估值。"""
import argparse
from math import ceil, isfinite

if __package__:
    from .replay_early_value import read_yaml, ttm
else:
    from replay_early_value import read_yaml, ttm


def period(values):
    return values[0] if len(values) == 1 else ttm(values)


def exit_days(amount, median, participation=.05, volume_fraction=.5):
    """金额和成交额使用同一单位，零成交不视作当天可退出。"""
    if min(amount, median, participation, volume_fraction) <= 0 or max(participation, volume_fraction) > 1:
        raise ValueError("交易量或参与率无效")
    return ceil(amount / (median * participation * volume_fraction))


def account_action(before, after, *, complete, split=1):
    """比较两次完整的同口径数量。权重和账户盈亏不参与。"""
    if not complete or not before or not after or None in [*before, *after]:
        return "待核"
    if split <= 0 or any(q < 0 or not isfinite(q) for q in [*before, *after]):
        raise ValueError("持股数量或拆股比例无效")
    prior, current = sum(before) * split, sum(after)
    if current == prior:
        return "无净变化"
    if current < prior:
        return "净减少"
    return "追加" if prior else "从零增加"


def operating(c, p, q, row, rules):
    m = row["M"]
    k = c["broad_net_cash"] - sum(c["reserves"].values())
    liquid = k - c["timed"]
    regular = c["broad_net_cash"] - c["timed"] - sum(c["reserves"][i] for i in c["regular_reserves"])
    a = row["A"] - c.get("working_release", 0)
    if "warning_at" in c and c["warning_at"] <= q[0]:
        a *= min(1, c["warning_floor"] / period(c["profit"]))
    b = c["renewal_per_year"]
    d = p.get("company_dividend", c.get("company_dividend", c["dividend_hkd"] * q[2] * c["shares"]))
    policy = rules["early_value"]
    target = policy["operating_cash_return_min"]
    ratio = policy["economic_net_cash_ratio_min"]
    minimum = rules["immediate_net_cash_to_market_cap_min"]
    income = rules["ttm_earnings_yield_min"]
    lower = c["financing"] / rules["financing_to_market_cap_review"]
    upper = min(period(c["profit"]) / income, regular / minimum)
    balances = [liquid]
    for n in range(1, policy["stress_years"] + 1):
        last = a * (1 - policy["annual_stress_decline"]) ** n - b
        balances.append(balances[-1] + last - d)
    # 付款表独立起算，L 已扣融资本金。不能把可用于覆盖的资金加回 K。
    if "gross_cash" in p:
        available = p["gross_cash"] - sum(p["reserved"])
        due = sum(p["financing_due"])
        if due <= 0:
            raise ValueError("有到期表时须有正的到期额")
        row.update(cover=available / due, residual=available - due)
    peak = p.get("peak_reserve", 0)
    if min(peak, b, d, c.get("working_release", 0), c["timed"], *c["reserves"].values()) < 0:
        raise ValueError("现金列项不能为负")
    row.update(normal=a-b, K=k, L=liquid, K_M=k/m, instant=regular/m,
               old_min=lower, old_max=upper, min_cash=min(balances),
               R=(a-b)/(m-k) if m > k else None,
               year3=last/d if d else None, payout_gap=d-(a-b),
               loss_budget=a-b-target*(m-k),
               max_price=min(k/ratio, k+(a-b)/target)/(c["shares"]*q[2]))
    if peak:
        row.update(peak_K_M=(k-peak)/m, peak_L=liquid-peak,
                   peak_R=(a-b)/(m-k+peak) if m > k-peak else None)
    if "parent_cash" in p:
        row.update(parent_residual=p["parent_cash"]-d, project=sum(p["project_pressure"]),
                   capex_allowed=row["normal"]+c["ttm_capex"]-target*(m-k))
    # 只筛数值条件。归属、留存用途、分红例外、分位和组合风险在报告中另判。
    safe = liquid > 0 and row.get("residual", liquid) > 0
    checks = {"偿付": safe, "盈利": min(c["profit"][:2]) > 0,
              "现金比例": k/m >= ratio, "资产专项": m > k,
              "经营回报": row["loss_budget"] >= 0, "压力": last > 0 and min(balances) > 0}
    row["regular_numeric"] = safe and m <= upper
    row["blockers"] = [key for key, ok in checks.items() if not ok]


def assess(c, p, q, rules):
    at, price, fx, vhsi = q
    if c["latest_input"] > at or p["asof"] > at.date() or c.get("report_date", at.date()) > at.date():
        raise ValueError("资料晚于复核时点")
    if p["symbol"] != c["symbol"] or not all(isfinite(x) and x > 0 for x in (price, fx, vhsi, c["shares"])):
        raise ValueError("样本或报价无效")
    m = price * fx * c["shares"]
    fcf = period(c["operating"]) - c["ttm_capex"]
    profit = period(c["profit"])
    rule = rules["decision_review"]
    mode = p["mode"]
    row = dict(M=m, static=m/c["profit"][0] if c["profit"][0] > 0 else None,
               PE=m/profit if profit > 0 else None,
               net=.8*c.get("connect_dividend_cny", c["dividend_hkd"]*fx)/(price*fx),
               FCF=fcf, A=fcf-sum(c["other_cash_costs"]), debt=c["financing"]/m,
               new_pause=vhsi >= rule["new_position_pause_vhsi"], VHSI=vhsi)
    if mode == "operating":
        if profit <= 0:
            raise ValueError("亏损转专项")
        operating(c, p, q, row, rules)
    elif mode in ("holding", "liquidation"):
        if mode == "holding":
            base, asset = -p["parent_debt"], p["equity"]
            ok = p["upstream_verified"]
        else:
            base = p["deposits"] + .8*p["receivables"] - sum(p["deductions"])
            asset = p["inventory"]
            ok = p["release_confirmed"]
        # 两档均为敏感性测试，不能用某档恰好过线来认定清算底价。
        row.update(low=base+.5*asset, high=base+.6*asset, break_even=(m-base)/asset,
                   blockers=[] if ok else ["上划或兑现依据不足"])
    elif mode == "expansion":
        exp = rule["expansion"]
        due = sum(p["borrow_lease"]) + sum(p["due"])
        funding = p["free_cash"] - due
        low = p["lower_ocf"] - p["deposit_outflow"] - sum(p["borrow_lease"])
        row.update(PS=m/c["revenue"], residual=funding, lower_after_due=low-sum(p["due"]),
                   lower_after_proxy=low-sum(p["maintenance_proxy"]), add_freeze=p["negative_years"] > 0)
        checks = {"PS": row["PS"] < exp["first_ps_below"],
                  "门店": p["store_margin"] > exp["store_margin_above"],
                  "回收": p["payback_months"] < exp["payback_months_below"],
                  "同店": p["negative_years"] < exp["negative_years_exclude"],
                  "特许": p["stores"] >= p["store_min"], "资金": funding > 0}
        row["blockers"] = [key for key, ok in checks.items() if not ok]
        row["pending"] = "停扩张维持支出、未披露承诺和退出通道"
    else:
        raise ValueError("未定义专项")
    return row


def replay():
    cfg = read_yaml("../archive/templates/V5.5.24-r12-policy-snapshot/config/template-version.yaml")
    if cfg["template"]["revision"] != "2026-12-19-r12":
        raise ValueError("请用 r12 复核")
    inputs = read_yaml("holdings-replay-2026.yaml")
    cases = inputs["special"] + inputs["cases"] + read_yaml("early-value-cases.yaml")["cases"]
    for p in read_yaml("decision-replay-r12.yaml")["profiles"]:
        c, = [case for case in cases if case["symbol"] == p["symbol"]
              and case["latest_input"].date() == p["asof"]]
        for q in c["quotes"]:
            yield c, p, q, assess(c, p, q, cfg["rules"])


def compare(group):
    """每百元历史普通息及同一时刻估值，均不代表未来可得分红。"""
    for row in group["rows"]:
        if row["latest"] >= group["at"].date():
            raise ValueError("横截面只接受前一日或更早的公开数据")
        m = row["price"] * row["shares"] * group["fx"]
        yield (row["symbol"], m / row["profit"][0], m / ttm(row["profit"]),
               80 * row["dividend"] / row["price"])


def durability(case, profile, row, rules):
    """r13，沿用历史现金流，测算普通分配的临界降幅，不给品牌打分。"""
    if profile["mode"] != "operating" or "company_dividend" not in case:
        raise ValueError("需要正常经营现金和公司口径分配")
    d = profile.get("company_dividend", case["company_dividend"])
    b = case["renewal_per_year"]
    a = row["normal"] + b
    if d <= 0 or a <= 0 or row["M"] <= row["K"]:
        raise ValueError("不能由零分配、负经营现金或负扣现价格推断韧性")
    policy = rules["early_value"]
    n = policy["stress_years"]
    factor = (1 - policy["annual_stress_decline"]) ** n
    peak_cost = row["M"] - row["K"] + profile.get("peak_reserve", 0)
    return dict(before_capex=a+case["ttm_capex"], after_capex=a,
                flat_cover=(a-b)/d, annual_decline=1-((d+b)/a)**(1/n),
                stress_cover=(a*factor-b)/d,
                required_for_return=max(0, peak_cost*policy["operating_cash_return_min"]+b-a),
                required_for_dividend=max(0, (d+b)/factor-a))


def rotation_outcomes(tax=.20):
    """只用于事后比较。不同口径分别展示，绝不拼成组合回报。"""
    outcomes = read_yaml("rotation-outcomes-2026.yaml")
    for pair in outcomes["pairs"]:
        def total(row):
            _, start, end, dividend = row
            return (end + dividend * (1-tax)) / start - 1
        keep, switch = total(pair["keep"]), total(pair["switch"])
        print(*pair["dates"], pair["keep"][0], "→", pair["switch"][0],
              f"原持={keep:.2%} 换入={switch:.2%} 差额={100*(switch-keep):+.2f}个百分点")
    for group in outcomes["prices"]:
        for symbol, start, end in group["rows"]:
            print(*group["dates"], symbol, f"纯价格变化={end/start-1:.2%}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--outcomes", action="store_true", help="单独读取事后换仓对照")
    mode.add_argument("--durability", metavar="SYMBOL", help="按代码复算经营与分配压力，例如 00506")
    args = parser.parse_args()
    if args.durability:
        current = read_yaml("template-version.yaml")["rules"]
        found = False
        for case, profile, quote, result in replay():
            if case["symbol"] != args.durability or quote[0].hour != 9:
                continue
            found = True
            facts = durability(case, profile, result, current)
            print(case["symbol"], quote[0], *(f"{k}={v:.6f}" for k, v in facts.items()))
        if not found:
            parser.error("没有对应的开盘样本")
        raise SystemExit(0)
    if args.outcomes:
        rotation_outcomes()
        raise SystemExit(0)
    for case, profile, quote, result in replay():
        fields = [f"{k}={v:.5f}" if isinstance(v, float) else f"{k}={v}" for k, v in result.items()]
        print(case["symbol"], quote[0].isoformat(), quote[1], *fields)
    group = read_yaml("decision-replay-r12.yaml")["comparison"]
    for code, static, pe, net in compare(group):
        print(group["at"], code, f"静态PE={static:.2f} TTM_PE={pe:.2f} 每百元税后普通息={net:.2f}")
