#!/usr/bin/env python3
"""独立智能体运行时契约与治理工具（纯标准库，Python >= 3.8）。

把「Skill 知识层」提升为「可独立运行的智能体骨架」：
- 结构化工具结果契约（ToolResult）：来源、时点、期间、单位、执行 ID、明确错误码
- 确定性错误码（ERROR_CODES）：缺值/限流/未授权/歧义/陈旧/参数错误与上游错误互不混淆
- 串行节流与抖动（RateLimiter）：内置东财限流防守，支持 EM_MIN_INTERVAL
- 启动预检（preflight）与清单一致性校验（check_manifest）
- 证据账本与运行卡（RunCard）：Context / Memory / Trace / Output 四件套
- 报告交付前契约校验（validate_report）：必填字段、免责声明、概率和、来源编号、[UNSOURCED]

CLI:
  python3 scripts/agent_runtime.py preflight
  python3 scripts/agent_runtime.py check-manifest
  python3 scripts/agent_runtime.py verify-report --report <report_data.json>
  python3 scripts/agent_runtime.py run-card --goal "..." --out <run_card.md>
"""
import argparse
import datetime
import json
import os
import random
import re
import sys
import time
import uuid

ERROR_CODES = (
    "OK", "NO_DATA", "RATE_LIMITED", "UNAUTHORIZED", "AMBIGUOUS",
    "STALE", "INVALID_ARGUMENT", "UPSTREAM_ERROR", "INTERNAL_ERROR",
)
FATAL_ERROR_CODES = ("UNAUTHORIZED", "AMBIGUOUS", "INVALID_ARGUMENT")
SOURCE_TIERS = ("L1_MCP", "L2_PUBLIC", "L3_TUSHARE", "MANUAL", "UNKNOWN")
REQUIRED_REPORT_FIELDS = (
    "stock_code", "stock_name", "price", "as_of", "phase_label",
    "headline", "action", "confidence", "key_levels", "sources",
)
DISCLAIMER_KEY = "以上内容基于公开数据和量化分析，仅供参考，不构成投资建议"


def skill_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def now_iso():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="seconds")


class ToolResult(object):
    """统一工具结果契约：失败必须带明确 error_code，禁止用空数组冒充无数据。"""

    def __init__(self, ok=True, data=None, source="", retrieved_at="", period="",
                 unit="", error_code="OK", message="", execution_id="", source_tier="UNKNOWN"):
        if error_code not in ERROR_CODES:
            raise ValueError("unknown error_code: %s" % error_code)
        if source_tier not in SOURCE_TIERS:
            raise ValueError("unknown source_tier: %s" % source_tier)
        self.ok = bool(ok) and error_code == "OK"
        self.data = data
        self.source = source
        self.retrieved_at = retrieved_at or now_iso()
        self.period = period
        self.unit = unit
        self.error_code = "OK" if self.ok else error_code
        self.message = message
        self.execution_id = execution_id or ("exec_" + uuid.uuid4().hex[:12])
        self.source_tier = source_tier
        if self.ok and not self.source:
            raise ValueError("successful result requires source")
        if not self.ok and not self.message:
            raise ValueError("failed result requires message")

    @classmethod
    def failure(cls, error_code, message, source="", **kw):
        return cls(ok=False, error_code=error_code, message=message, source=source, **kw)

    def to_dict(self):
        return {
            "ok": self.ok, "data": self.data, "source": self.source,
            "retrieved_at": self.retrieved_at, "period": self.period,
            "unit": self.unit, "error_code": self.error_code,
            "message": self.message, "execution_id": self.execution_id,
            "source_tier": self.source_tier,
        }

    @classmethod
    def from_dict(cls, d):
        if not isinstance(d, dict):
            raise ValueError("ToolResult must be a dict")
        code = d.get("error_code", "OK")
        if code not in ERROR_CODES:
            raise ValueError("unknown error_code: %s" % code)
        return cls(
            ok=d.get("ok", code == "OK"), data=d.get("data"),
            source=d.get("source", ""), retrieved_at=d.get("retrieved_at", ""),
            period=d.get("period", ""), unit=d.get("unit", ""),
            error_code=code, message=d.get("message", ""),
            execution_id=d.get("execution_id", ""),
            source_tier=d.get("source_tier", "UNKNOWN"),
        )


class RateLimiter(object):
    """串行节流 + 随机抖动，避免东财 class 出口 IP 速率限制。"""

    def __init__(self, min_interval=None, jitter=(0.1, 0.5), sleep_fn=None):
        if min_interval is None:
            min_interval = float(os.environ.get("EM_MIN_INTERVAL", "1.0"))
        self.min_interval = max(0.0, float(min_interval))
        self.jitter = jitter
        self._sleep = sleep_fn or time.sleep
        self._last = 0.0
        self.calls = 0

    def wait(self):
        if self._last:
            delay = self.min_interval + random.uniform(self.jitter[0], self.jitter[1])
            elapsed = time.monotonic() - self._last
            if elapsed < delay:
                self._sleep(delay - elapsed)
        self._last = time.monotonic()
        self.calls += 1
        return self._last


def read_frontmatter(path):
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 4)
    if end < 0:
        return {}
    fm = {}
    for line in text[4:end].splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip()
    return fm


def preflight(root=None):
    """启动预检：环境、必需文件、frontmatter 规范、权限声明一致性。"""
    root = root or skill_root()
    checks = []

    def add(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    py = sys.version_info
    add("python>=3.8", (py[0], py[1]) >= (3, 8), "%d.%d.%d" % (py[0], py[1], py[2]))

    required = [
        "SKILL.md", "README.md", "STRUCTURE.md",
        "agent/AGENT.md", "agent/agent-manifest.json", "agent/config.example.json",
        "scripts/fetch_data.py", "scripts/pipeline.py", "scripts/render_report.py",
        "scripts/charts.py", "scripts/answer_lint.py", "scripts/market_score.py",
        "scripts/level_calc.py", "scripts/fund_flow.py", "scripts/screen_score.py",
        "scripts/selftest.py", "scripts/agent_runtime.py",
        "templates/stock-report.html", "examples/sample_report_data.json",
        "evals/golden-set.jsonl", "evals/rubric.md", "evals/score.py",
        "references/agent-governance.md", "references/data-sourcing.md",
    ]
    missing = [p for p in required if not os.path.isfile(os.path.join(root, p))]
    add("required-files", not missing, "missing=%s" % ",".join(missing) if missing else "%d files" % len(required))

    fm = read_frontmatter(os.path.join(root, "SKILL.md"))
    manifest_path = os.path.join(root, "agent", "agent-manifest.json")
    man = json.load(open(manifest_path, "r", encoding="utf-8")) if os.path.isfile(manifest_path) else {}
    # Embedded hosts may rename the directory (e.g. integrations/a_share_skill);
    # validate frontmatter.name against the manifest identity instead of the folder name.
    expected_name = man.get("name") or os.path.basename(root)
    name_ok = fm.get("name") == expected_name and len(fm.get("name", "")) <= 64
    desc_ok = 0 < len(fm.get("description", "")) <= 1024
    add("frontmatter.name", name_ok, fm.get("name", ""))
    add("frontmatter.description", desc_ok, "%d chars" % len(fm.get("description", "")))
    allowed = fm.get("allowed-tools", "")
    add("frontmatter.allowed-tools", bool(allowed), allowed)

    if os.path.isfile(manifest_path):
        skill_head = open(os.path.join(root, "SKILL.md"), "r", encoding="utf-8").read()[:600]
        add("manifest.version", bool(man.get("version")) and man["version"] in skill_head,
            man.get("version", ""))
        add("manifest.tools", isinstance(man.get("allowed_tools"), list) and len(man["allowed_tools"]) > 0,
            "%d tools" % len(man.get("allowed_tools", [])))
        add("manifest.readonly", man.get("boundary", {}).get("readonly") is True, "")
        codes = set(man.get("error_codes", []))
        add("manifest.error-codes", codes == set(ERROR_CODES), "%d codes" % len(codes))
    else:
        add("manifest.error-codes", False, "agent-manifest.json missing")

    return {"ok": all(c["ok"] for c in checks), "checks": checks,
            "root": root, "checked_at": now_iso()}


def check_manifest(root=None):
    """检查 agent-manifest.json 与 SKILL.md、脚本、错误码集合的一致性。"""
    root = root or skill_root()
    errors = []
    manifest_path = os.path.join(root, "agent", "agent-manifest.json")
    if not os.path.isfile(manifest_path):
        return {"ok": False, "errors": ["agent/agent-manifest.json missing"]}
    man = json.load(open(manifest_path, "r", encoding="utf-8"))
    fm = read_frontmatter(os.path.join(root, "SKILL.md"))
    skill_body = open(os.path.join(root, "SKILL.md"), "r", encoding="utf-8").read()
    version = man.get("version", "")
    skill_head = skill_body[:600]
    if version and version not in skill_head:
        errors.append("version mismatch: manifest=%s not found in SKILL.md header" % version)
    if fm.get("name") != man.get("name"):
        errors.append("name mismatch: frontmatter=%s manifest=%s" % (fm.get("name"), man.get("name")))
    for rel in man.get("required_files", []):
        if not os.path.isfile(os.path.join(root, rel)):
            errors.append("missing declared file: %s" % rel)
    if set(man.get("error_codes", [])) != set(ERROR_CODES):
        errors.append("error_codes mismatch")
    allowed = set(fm.get("allowed-tools", "").split())
    declared = set(man.get("allowed_tools", []))
    if allowed != declared:
        errors.append("allowed-tools mismatch: frontmatter-only=%s manifest-only=%s" %
                      (sorted(allowed - declared), sorted(declared - allowed)))
    tiers = [t.get("tier") for t in man.get("data_sources", [])]
    if tiers != ["L1", "L2", "L3"]:
        errors.append("data_sources must be ordered L1,L2,L3 (no skipping)")
    if man.get("boundary", {}).get("readonly") is not True:
        errors.append("boundary.readonly must be true")
    return {"ok": not errors, "errors": errors, "version": version}


def validate_report(report_data, html_text=None):
    """交付前报告契约校验：字段、来源、免责、概率和、未溯源标记。

    免责声明由 render_report.py 强制注入 HTML；若提供 html_text 则校验 HTML 中的固定文案；
    若 report_data 自带 disclaimer 字段，同样校验其完整性。
    """
    errors, warnings = [], []
    if not isinstance(report_data, dict):
        return {"ok": False, "errors": ["report_data must be an object"], "warnings": []}
    for k in REQUIRED_REPORT_FIELDS:
        if k not in report_data or report_data[k] in (None, "", [], {}):
            errors.append("missing required field: %s" % k)
    if "disclaimer" in report_data and DISCLAIMER_KEY not in str(report_data["disclaimer"]):
        errors.append("disclaimer must include fixed template")
    if html_text is not None and DISCLAIMER_KEY not in str(html_text):
        errors.append("rendered html must include fixed disclaimer")
    sources = report_data.get("sources", [])
    if isinstance(sources, list) and not sources:
        errors.append("sources empty")
    blob = json.dumps(report_data, ensure_ascii=False)
    if "[UNSOURCED]" in blob:
        errors.append("[UNSOURCED] marker present: resolve before delivery")
    scenarios = report_data.get("scenarios") or []
    if isinstance(scenarios, list) and scenarios:
        probs = []
        for s in scenarios:
            p = s.get("probability") if isinstance(s, dict) else None
            if isinstance(p, (int, float)):
                probs.append(p)
        if len(probs) == len(scenarios) and abs(sum(probs) - 100.0) > 0.01:
            errors.append("scenario probabilities must sum to 100")
    if "未收盘" in str(report_data.get("phase_label", "")) and "盘中" not in str(report_data.get("data_limits", "")):
        warnings.append("intraday report should state data_limits")
    return {"ok": not errors, "errors": errors, "warnings": warnings}


class RunCard(object):
    """运行卡 + 证据账本：记录目标、来源、证据、决策与自检结果。"""

    def __init__(self, goal, as_of="", phase="", run_id=None):
        if not goal or not str(goal).strip():
            raise ValueError("Research Goal must precede any tool call")
        self.run_id = run_id or ("run_" + datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6])
        self.goal = str(goal).strip()
        self.as_of = as_of or now_iso()
        self.phase = phase or "未标注"
        self.created_at = now_iso()
        self.evidence = []
        self.decisions = []
        self.self_check = []
        self.data_limits = []
        self._sources = set()

    def add_evidence(self, result, note=""):
        if not isinstance(result, ToolResult):
            raise TypeError("add_evidence expects ToolResult")
        entry = result.to_dict()
        entry["note"] = note
        self.evidence.append(entry)
        if result.ok and result.source:
            self._sources.add(result.source)
        elif result.error_code in ("RATE_LIMITED", "NO_DATA", "STALE", "UPSTREAM_ERROR"):
            self.data_limits.append("%s: %s" % (result.error_code, result.message))
        return entry

    def add_decision(self, text, basis=""):
        self.decisions.append({"at": now_iso(), "text": str(text), "basis": str(basis)})

    def add_check(self, name, ok, detail=""):
        self.self_check.append({"name": name, "ok": bool(ok), "detail": detail})

    def to_dict(self):
        return {
            "run_id": self.run_id, "goal": self.goal, "as_of": self.as_of,
            "phase": self.phase, "created_at": self.created_at,
            "sources": sorted(self._sources), "evidence": self.evidence,
            "decisions": self.decisions, "self_check": self.self_check,
            "data_limits": self.data_limits,
            "readonly_boundary": True,
            "disclaimer": "仅供研究与学习，不构成投资建议；不介入交易指令。",
        }

    def to_markdown(self):
        d = self.to_dict()
        lines = [
            "# Run Card · %s" % self.run_id, "",
            "- 研究目标：%s" % self.goal,
            "- 时间口径：%s（%s）" % (self.as_of, self.phase),
            "- 创建时间：%s" % self.created_at,
            "- 边界：只读研究，不构成投资建议，不介入交易指令", "",
            "## 证据账本", "",
            "| # | 来源 | 时点 | 期间 | 单位 |  tiers | 状态 | 执行 ID |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for i, e in enumerate(d["evidence"], 1):
            lines.append("| %d | %s | %s | %s | %s | %s | %s | %s |" % (
                i, e["source"] or "-", e["retrieved_at"], e["period"] or "-",
                e["unit"] or "-", e["source_tier"], e["error_code"], e["execution_id"]))
        lines += ["", "## 决策记录", ""]
        for x in d["decisions"]:
            lines.append("- %s：%s（依据：%s）" % (x["at"], x["text"], x["basis"] or "-"))
        lines += ["", "## 自检与数据限制", ""]
        for c in d["self_check"]:
            lines.append("- [%s] %s %s" % ("OK" if c["ok"] else "FAIL", c["name"], c["detail"]))
        for lim in d["data_limits"]:
            lines.append("- 数据限制：%s" % lim)
        return "\n".join(lines) + "\n"

    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.to_markdown())
        return path


def main():
    ap = argparse.ArgumentParser(description="独立智能体运行时契约与治理工具")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("preflight", help="启动预检")
    sub.add_parser("check-manifest", help="校验智能体清单一致性")
    p = sub.add_parser("verify-report", help="校验报告契约")
    p.add_argument("--report", required=True)
    p.add_argument("--out", help="可选：输出校验 JSON")
    p = sub.add_parser("run-card", help="生成运行卡模板")
    p.add_argument("--goal", required=True)
    p.add_argument("--as-of", default="")
    p.add_argument("--phase", default="")
    p.add_argument("--out", required=True)
    args = ap.parse_args()

    if args.cmd == "preflight":
        out = preflight()
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out["ok"] else 1
    if args.cmd == "check-manifest":
        out = check_manifest()
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out["ok"] else 1
    if args.cmd == "verify-report":
        data = json.load(open(args.report, "r", encoding="utf-8"))
        out = validate_report(data)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, indent=2)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out["ok"] else 1
    if args.cmd == "run-card":
        card = RunCard(args.goal, args.as_of, args.phase)
        card.save(args.out)
        print(args.out)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
