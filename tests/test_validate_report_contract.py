import tempfile
import unittest
from pathlib import Path

from scripts.validate_report_contract import audit_report


class ReportContractTests(unittest.TestCase):
    def write_report(self, text: str) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "示例_00000_投资分析报告.md"
        path.write_text(text, encoding="utf-8")
        return path

    def index_example(self) -> str:
        template = Path(__file__).resolve().parents[1] / "template" / "14-指数投资与组合配置.md"
        return template.read_text(encoding="utf-8").split("```markdown\n")[-1].split("```")[0]

    def test_current_index_strategies_use_product_and_portfolio_checks(self):
        example = self.index_example()
        for strategy in ("长期复利型指数", "逆向价值型指数"):
            with self.subTest(strategy=strategy):
                report = example.replace("长期复利型指数", strategy)
                self.assertEqual([], audit_report(self.write_report(report), "V5.5.24").errors)
                missing = report.replace("产品折溢价", "产品").replace("组合风险预算", "仓位")
                errors = audit_report(self.write_report(missing), "V5.5.24").errors
                self.assertIn("缺少产品折溢价", errors)
                self.assertIn("缺少组合风险预算", errors)

    def test_index_rows_since_r9(self):
        report = self.index_example()
        for label in ("持仓穿透", "现金分配", "追加依据"):
            with self.subTest(label=label):
                blank = "\n".join(
                    f"| {label} |  |" if line.startswith(f"| {label} |") else line
                    for line in report.splitlines()
                )
                self.assertEqual([f"缺少{label}"], audit_report(self.write_report(blank), "V5.5.24").errors)
                old = blank.replace("2026-12-19-r13", "2026-12-13-r8")
                self.assertEqual([], audit_report(self.write_report(old), "V5.5.24").errors)

    def test_revision_in_review_note_does_not_change_declared_contract(self):
        old = self.index_example().replace("2026-12-19-r13", "2026-12-13-r8")
        report = old.replace("现金分配", "现金") + "\n下次按 V5.5.24-r9 复核。\n"
        self.assertEqual([], audit_report(self.write_report(report), "V5.5.24").errors)
        missing = report.replace("产品折溢价", "产品")
        self.assertEqual(["缺少产品折溢价"], audit_report(self.write_report(missing), "V5.5.24").errors)

    def stock_example(self) -> str:
        template = Path(__file__).resolve().parents[1] / "template" / "00-报告输出契约.md"
        header = template.read_text(encoding="utf-8").split("```markdown\n", 1)[1].split("```")[0]
        return header + """
历史价格分位、估值分位、低位偏好、企业所有者判断、证伪条件
盈利收益率、审慎净现金/市值、融资性现金义务/市值、负债分类
FCF/市值、市值/FCF、三年平均FCF、即时净现金/市值、广义净现金、审慎即时净现金、现金可动用性
"""

    def test_r13_checks_moat_and_position_scope_only_on_new_stocks(self):
        for label in ("护城河与股东受益", "仓位口径"):
            for revision in ("V5.5.24-r13", "2026-12-19-r13", "2026-12-19-r12"):
                with self.subTest(label=label, revision=revision):
                    text = self.stock_example().replace("2026-12-19-r13", revision)
                    audit = audit_report(self.write_report(text.replace(label, "旧字段")), "V5.5.24")
                    self.assertEqual(revision.endswith("r13"), "缺少" + label in audit.errors)

    def test_decision_rows_only_required_for_r12_stocks(self):
        for label in ("价格与偿债", "资金来源与替代", "股东可得现金",
                      "观察仓与证伪", "分位与绝对价值", "账户与样本验证"):
            with self.subTest(label=label):
                missing = self.stock_example().replace(label, "旧字段")
                for marker in ("2026-12-19-r12", "V5.5.24-r12", "2026-12-19-r11"):
                    report = missing.replace("2026-12-19-r13", marker)
                    errors = audit_report(self.write_report(report), "V5.5.24").errors
                    self.assertEqual(marker.endswith("r12"), "缺少" + label in errors)

    def test_r10_stock_rows_only_apply_to_new_company_reports(self):
        for label in ("关联方资源供给", "净现金覆盖年限", "关联方净影响", "价值发现判断"):
            with self.subTest(label=label):
                blank = "\n".join(
                    f"| {label} |  |" if line.startswith(f"| {label} |") else line
                    for line in self.stock_example().splitlines()
                )
                for marker in ("2026-12-19-r10", "V5.5.24-r10", "2026-12-19-r11", "V5.5.24-r11"):
                    report = blank.replace("2026-12-19-r13", marker)
                    self.assertEqual([f"缺少{label}"], audit_report(self.write_report(report), "V5.5.24").errors)
                old = blank.replace("2026-12-19-r13", "2026-12-19-r9") + "\n复核参考 V5.5.24-r10"
                self.assertEqual([], audit_report(self.write_report(old), "V5.5.24").errors)

    def test_early_entry_rows_are_specific_to_r11_stocks(self):
        for label in ("左侧买入判断", "等待的代价"):
            with self.subTest(label=label):
                report = self.stock_example().replace(f"| {label} |", "| 其他 |")
                for marker in ("V5.5.24-r11", "2026-12-19-r11", "2026-12-19-r10"):
                    case = report.replace("2026-12-19-r13", marker)
                    expected = [] if marker.endswith("r10") else [f"缺少{label}"]
                    self.assertEqual(expected, audit_report(self.write_report(case), "V5.5.24").errors)

    def test_stock_rows_and_prior_checks_are_cumulative(self):
        report = self.stock_example()
        self.assertEqual([], audit_report(self.write_report(report), "V5.5.24").errors)
        for marker in ("2026-12-19-r9", "V5.5.24-r9", "2026-12-19-r10", "V5.5.24-r10", "2026-12-19-r11", "V5.5.24-r11"):
            with self.subTest(marker=marker):
                missing = report.replace("2026-12-19-r13", marker).replace("分配可持续性", "分配")
                missing = missing.replace("退出能力", "流动性").replace("负债分类", "负债")
                errors = audit_report(self.write_report(missing), "V5.5.24").errors
                self.assertCountEqual(["缺少分配可持续性", "缺少退出能力", "缺少负债现金分类"], errors)

    def test_r8_ambiguous_strategy_cannot_bypass_stock_checks(self):
        report = "# 示例\n**一句话结论**：观察\nV5.5.24-r8\n| 投资策略 | 防御价值型个股 |\n"
        for extra in ("", "| 投资策略 | 长期复利型指数 |"):
            errors = audit_report(self.write_report(report + extra), "V5.5.24").errors
            self.assertIn("缺少低位偏好", errors)
            self.assertIn("缺少普通股息", errors)
            self.assertIn("缺少融资义务/市值", errors)
            self.assertEqual(bool(extra), "投资策略缺失、重复或无效" in errors)

    def test_legacy_report_is_classified_without_current_contract_errors(self):
        path = self.write_report("# 示例\n\n模板版本：V5.5.23\n")
        audit = audit_report(path, "V5.5.24")
        self.assertFalse(audit.current)
        self.assertEqual([], audit.errors)

    def test_current_report_missing_fields_fails(self):
        path = self.write_report("# 示例\n\n**一句话结论**：测试\n\n模板版本：V5.5.24\n")
        audit = audit_report(path, "V5.5.24")
        self.assertTrue(audit.current)
        self.assertIn("缺少主框架", audit.errors)

    def test_current_report_minimum_contract_passes(self):
        path = self.write_report(
            """# 示例

**一句话结论**：状态、估值、操作

模板版本：V5.5.24

| 项目 | 内容 |
|---|---|
| 主框架 | 价值回归 |
| 上市板块 | 港股主板 |
| 流程状态 | 标准分析 |
| 股东关系 | 公司养股东 |
| 数据截止日 | 2026-06-30 |
| 股价基准日 | 2026-08-20 |
| 建议仓位上限 | 5% |
| 下次复核日 | 2026-09-30 |

## 证伪条件

| 指标 | 数值 |
|---|---:|
| 税前股息率 | 5% |
| FCF/市值 | 12% |
| 市值/FCF | 8.3倍 |
| 两年平均FCF | 10亿元 |
| 即时净现金/市值 | 50% |
| 广义净现金 | 12亿元 |
| 审慎即时净现金 | 8亿元 |

现金可立即动用，但不等于可自由分红。
"""
        )
        audit = audit_report(path, "V5.5.24")
        self.assertEqual([], audit.errors)

    def test_r5_report_is_not_subject_to_r6_fields(self):
        path = self.write_report(
            """# 示例

**一句话结论**：状态、估值、操作

模板版本：V5.5.24-r5

| 项目 | 内容 |
|---|---|
| 主框架 | 价值回归 |
| 上市板块 | 港股主板 |
| 流程状态 | 标准分析 |
| 股东关系 | 公司养股东 |
| 数据截止日 | 2026-06-30 |
| 股价基准日 | 2026-08-20 |
| 建议仓位上限 | 5% |
| 下次复核日 | 2026-09-30 |

证伪条件、税前股息率、FCF/市值、市值/FCF、两年平均FCF、即时净现金/市值、广义净现金、审慎即时净现金、现金可立即动用。
"""
        )
        audit = audit_report(path, "V5.5.24")
        self.assertEqual([], audit.errors)

    def test_r6_report_missing_each_new_field_fails(self):
        full_text = """# 示例

**一句话结论**：状态、估值、操作

模板版本：V5.5.24-r6

| 项目 | 内容 |
|---|---|
| 主框架 | 价值回归 |
| 上市板块 | 港股主板 |
| 流程状态 | 标准分析 |
| 股东关系 | 公司养股东 |
| 数据截止日 | 2026-06-30 |
| 股价基准日 | 2026-08-20 |
| 建议仓位上限 | 5% |
| 下次复核日 | 2026-09-30 |

证伪条件、税前股息率、FCF/市值、市值/FCF、两年平均FCF、即时净现金/市值、广义净现金、审慎即时净现金、现金可立即动用。

税后股息率：4%
普通股息：0.19港元
特别股息：无
分红覆盖：经营现金流覆盖
两年不涨：持有两年不涨情景
分红准入：通过
"""
        fields = ("税后股息率", "普通股息", "特别股息", "分红覆盖", "两年不涨", "分红准入")
        for field in fields:
            with self.subTest(field=field):
                text = "\n".join(line for line in full_text.splitlines() if field not in line)
                audit = audit_report(self.write_report(text), "V5.5.24")
                self.assertIn(f"缺少{field}", audit.errors)

    def test_r6_report_with_new_fields_passes(self):
        path = self.write_report(
            """# 示例

**一句话结论**：状态、估值、操作

模板版本：V5.5.24-r6，revision 2026-09-06-r6

| 项目 | 内容 |
|---|---|
| 主框架 | 价值回归 |
| 上市板块 | 港股主板 |
| 流程状态 | 标准分析 |
| 股东关系 | 公司养股东 |
| 数据截止日 | 2026-06-30 |
| 股价基准日 | 2026-08-20 |
| 建议仓位上限 | 5% |
| 下次复核日 | 2026-09-30 |

证伪条件、税前股息率、FCF/市值、市值/FCF、两年平均FCF、即时净现金/市值、广义净现金、审慎即时净现金、现金可立即动用。

税后股息率：4%
普通股息：0.19港元
特别股息：无
分红覆盖：经营现金流覆盖
两年不涨：持有两年不涨情景
分红准入：通过
"""
        )
        audit = audit_report(path, "V5.5.24")
        self.assertEqual([], audit.errors)


if __name__ == "__main__":
    unittest.main()
