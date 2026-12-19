"""复算 2026 年跨公司案例。默认只用当时数据。--outcomes 才读事后行情。"""
import argparse
import csv

if __package__:
    from .replay_early_value import CONFIG, evaluate, read_yaml, ttm
else:
    from replay_early_value import CONFIG, evaluate, read_yaml, ttm


def rolling(values):
    return values[0] if len(values) == 1 else ttm(values)


def metrics(case, quote, rules, *, special=False):
    at, price, fx, vhsi = quote
    if at < case["latest_input"]:
        raise ValueError("资料晚于复核时点")
    market = case["shares"] * price * fx
    profit = rolling(case["profit"])
    fcf = rolling(case["operating"]) - case["ttm_capex"]
    cash = fcf - sum(case["other_cash_costs"])
    ordinary = case.get("connect_dividend_cny", case["dividend_hkd"] * fx)
    result = dict(M=market, static=market / case["profit"][0], PE=market / profit,
                  net_yield=0.8 * ordinary / (price * fx), debt=case["financing"] / market,
                  FCF=fcf, A=cash, VHSI=vhsi)
    if special:
        # 负现金、控股平台和扩张期门店不以递减模型或单一 PE 作结论。
        result.update(immediate=(case["broad_net_cash"] - case["timed"]) / market)
        if "revenue" in case:
            result.update(PS=market / case["revenue"],
                          finance_to_profit=case["finance_expense"] / profit)
        return result
    data = dict(case, dividend_hkd=ordinary / fx)
    base = evaluate(data, quote, rules)
    result.update(immediate=base["regular_cash_ratio"], K=base["capital"],
                  L=base["liquid"], R=base["cash_return"],
                  year3=base["stress_cash"] / base["dividend"],
                  conventional=base["regular_blockers"], early=base["blockers"])
    if "working_release" in case:
        costs = case["other_cash_costs"] + [case["working_release"]]
        stress = evaluate(dict(data, other_cash_costs=costs), quote, rules)
        result.update(ex_wc=stress["cash_return"],
                      ex_wc_year3=stress["stress_cash"] / stress["dividend"])
    return result


def decisions():
    cfg = read_yaml("../archive/templates/V5.5.24-r11-policy-snapshot/config/template-version.yaml")
    if cfg["template"]["revision"] != "2026-12-19-r11":
        raise ValueError("当前模板已改变。请使用 r11 快照复核原结论。")
    cases = read_yaml("holdings-replay-2026.yaml")
    for group in ("special", "cases"):
        for case in cases[group]:
            for quote in case["quotes"]:
                result = metrics(case, quote, cfg["rules"], special=group == "special")
                fields = [f"{k}={v:.5f}" if isinstance(v, float) else f"{k}={v}"
                          for k, v in result.items()]
                print(case["symbol"], quote[0], quote[1], *fields)


# 下表只用于后验。港币每股含特别分红，除净日起计入现金权益。
DIVIDENDS = {
    "03813": {"2026-05-29": .004, "2026-09-14": .032},
    "03320": {"2026-06-17": .139, "2026-09-10": .1006},
    "00506": {"2026-06-15": .177},
    "01405": {}, "00168": {}, "00696": {},
}
END = "2026-12-18"


# 交易日后的首个开盘。日期与信号日分开，禁止用收盘价替代开盘价。
OPEN = {
    ("03813", "2026-01-07"): .480, ("03320", "2026-01-14"): 4.62,
    ("00506", "2026-03-10"): 4.00, ("01405", "2026-05-15"): 41.50,
    ("00168", "2026-10-27"): 39.38, ("00696", "2026-10-27"): 9.13,
    ("00506", "2026-11-02"): 3.81,
}


def after(rows, symbol, signal, tax=0.20):
    """首笔按下一交易日开盘执行，随后每日按收盘权益计回撤。"""
    days = [row["date"] for row in rows]
    if days != sorted(set(days)) or not days or days[-1] != END:
        raise ValueError("后验行情须按日期升序且覆盖期末")
    path = [row for row in rows if row["date"] > signal]
    entry = path[0]["date"]
    cost = OPEN[symbol, entry]
    equity = peak = cost
    cash = drawdown = 0.0
    for row in path:
        day = row["date"]
        # 买入日若恰为除净日，开盘买入没有该笔权益。
        if day > entry:
            cash += DIVIDENDS[symbol].get(day, 0) * (1 - tax)
        equity = float(row[symbol]) + cash
        peak = max(peak, equity)
        drawdown = min(drawdown, equity / peak - 1)
    return entry, cost, equity / cost - 1, drawdown


def outcomes():
    cases = read_yaml("holdings-replay-2026.yaml")
    with (CONFIG / "holdings-outcomes-2026.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for case in cases["special"] + cases["cases"]:
        symbol = case["symbol"]
        # 航信只回放 10/26 公开再平衡，不假定 9 月周报交易日期。
        day = case["quotes"][-1][0].date().isoformat()
        for tax in (0, 0.20):
            entry, cost, gain, dd = after(rows, symbol, day, tax)
            print(symbol, day, entry, cost, f"代扣 {tax:.0%} 含息 {gain:.2%} 最大回撤 {dd:.2%}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outcomes", action="store_true", help="使用本地未复权收盘价，复算次日执行结果")
    if parser.parse_args().outcomes:
        outcomes()
    else:
        decisions()
