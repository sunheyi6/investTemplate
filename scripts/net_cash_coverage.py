#!/usr/bin/env python3
"""V5.5.24-r10 净现金压力测试。所有输入金额同币种、同单位。"""

import argparse
from decimal import Decimal
from pathlib import Path

import yaml


def project(market, cash, before_payout, payout, decline, years=5, decline_years=None):
    """从第一年起下行。返回每年的净现金（含期初）及窗口内首次覆盖年。"""
    market, cash, before_payout, payout, decline = (
        Decimal(str(x)) for x in (market, cash, before_payout, payout, decline)
    )
    if not all(x.is_finite() for x in (market, cash, before_payout, payout, decline)):
        raise ValueError("参数必须是有限数值")
    if market <= 0 or before_payout < 0 or payout < 0 or not 0 <= decline <= 1:
        raise ValueError("市值须为正，分配前现金流及支出须非负，降幅须在 0 和 1 之间")
    if years < 1 or (decline_years is not None and decline_years < 1):
        raise ValueError("测算期及下行期须为正整数")
    balances = [cash]
    for year in range(1, years + 1):
        if decline_years is None or year <= decline_years:
            before_payout *= 1 - decline
        balances.append(balances[-1] + before_payout - payout)
    first = next((i for i, value in enumerate(balances) if value >= market), None)
    return balances, first


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="从财务核查 YAML 读取 net_cash_coverage")
    parser.add_argument("--market", type=Decimal, help="固定市值")
    parser.add_argument("--cash", type=Decimal, nargs="+", help="各口径起始净现金")
    parser.add_argument("--before-payout", type=Decimal, help="基期年度分配前现金流")
    parser.add_argument("--payout", type=Decimal, help="每年固定税前分配及其他净支出")
    parser.add_argument("--years", type=int, default=15, help="观察期，默认十五年")
    parser.add_argument("--decline-years", type=int, help="下降若干年后持平，默认逐年下降")
    args = parser.parse_args()
    amounts = (args.market, args.cash, args.before_payout, args.payout)
    if args.report:
        if any(value is not None for value in amounts):
            parser.error("选择报告后不可混入手填金额")
        try:
            data = yaml.safe_load(args.report.read_text(encoding="utf-8"))["net_cash_coverage"]
            args.market = Decimal(str(data["market"]))
            args.before_payout = data["before_payout"]
            args.payout = data["payout"]
            starting = {name: Decimal(str(value)) for name, value in data["cash"].items()}
            print(f'{args.report.name}，{data["unit"]}，期初 {data["balance_as_of"]}，市值日 {data["market_as_of"]}')
        except (OSError, KeyError, TypeError, AttributeError, ArithmeticError, yaml.YAMLError) as exc:
            parser.error(f"无法读取报告情景 {exc}")
    elif any(value is None for value in amounts):
        parser.error("请提供 --report 或同时提供 --market --cash --before-payout --payout")
    else:
        starting = {str(i): value for i, value in enumerate(args.cash, 1)}
    policy = Path(__file__).resolve().parents[1] / "config" / "template-version.yaml"
    rules = yaml.safe_load(policy.read_text(encoding="utf-8"))["rules"]["net_cash_coverage"]
    checkpoints = rules["checkpoints_years"]
    if args.years < max(checkpoints):
        parser.error(f"观察期至少 {max(checkpoints)} 年")
    for name, initial in starting.items():
        for rate in rules["annual_earnings_declines"]:
            try:
                series, first = project(args.market, initial, args.before_payout, args.payout,
                                        rate, args.years, args.decline_years)
            except (ValueError, ArithmeticError) as exc:
                parser.error(str(exc))
            need = max(args.market - initial, 0) / 5
            result = (f"首次覆盖 {first} 年" if first is not None
                      else f"{args.years} 年未覆盖，缺口 {args.market - series[-1]:.2f}")
            values = "，".join(f"第{i}年 {series[i]:.2f}" for i in checkpoints)
            warning = "，存在资金缺口，须重估派息" if min(series) < 0 else ""
            print(f"{name} 起点 {initial}，五年所需年净留存 {need:.2f}，降幅 {rate:.0%}，{values}，{result}{warning}")


if __name__ == "__main__":
    main()
