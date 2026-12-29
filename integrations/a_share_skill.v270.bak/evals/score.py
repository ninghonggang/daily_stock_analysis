#!/usr/bin/env python3
"""任务级确定性评分器：按 golden-set.jsonl 与 rubric.md 对智能体回答打分。

用法：
  python3 evals/score.py --answer <answer.md> [--evals evals/golden-set.jsonl]
  python3 evals/score.py --self-test
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def load_cases(path):
    cases = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                cases.append(json.loads(line))
    return cases


def score_answer(text, cases):
    results = []
    for c in cases:
        passed = all(k in text for k in c["must_pass"]) and not any(k in text for k in c["must_fail"])
        missing = [k for k in c["must_pass"] if k not in text]
        forbidden = [k for k in c["must_fail"] if k in text]
        results.append({"id": c["id"], "passed": passed, "missing": missing, "forbidden": forbidden})
    hit = sum(1 for r in results if r["passed"])
    return {"ok": hit == len(results), "score": round(100.0 * hit / len(results), 1) if results else 0.0,
            "passed": hit, "total": len(results), "results": results}


def self_test():
    cases = load_cases(os.path.join(HERE, "golden-set.jsonl"))
    good = " ".join(k for c in cases for k in c["must_pass"])
    bad = " ".join(k for c in cases for k in c["must_fail"])
    r1 = score_answer(good, cases)
    r2 = score_answer(bad, cases)
    ok = r1["ok"] and not r2["ok"]
    print("evals self-test:", "PASS" if ok else "FAIL",
          "good=%.1f bad=%.1f cases=%d" % (r1["score"], r2["score"], len(cases)))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description="任务级确定性评分器")
    ap.add_argument("--answer", help="候选回答文本文件路径")
    ap.add_argument("--evals", default=os.path.join(HERE, "golden-set.jsonl"))
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if not args.answer:
        ap.error("--answer or --self-test required")
    text = open(args.answer, "r", encoding="utf-8").read()
    out = score_answer(text, load_cases(args.evals))
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
