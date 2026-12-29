# -*- coding: utf-8 -*-
"""a-share-stock-analyst deterministic engine endpoints and HTML report hosting."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from src.services.ashare_skill_engine import SKILL, REPORTS, SkillEngineError, analyze_stock

router = APIRouter()


class SkillReportRequest(BaseModel):
    stock_code: str = Field(..., description="6 位 A 股代码")
    force_refresh: bool = Field(False, description="忽略缓存重新计算")
    phase: Optional[str] = Field(None, description="盘中/盘后，留空自动根据快照时间推断")


@router.post(
    "/analysis/skill-report",
    summary="确定性研报（a-share-stock-analyst v2.7.0）",
    description="返回三态动作概率、结论依据、大盘闸门、关键价位、资金分档、估值财报、三情景、真实质疑与来源时点。",
)
def skill_report(payload: SkillReportRequest) -> Dict[str, Any]:
    try:
        return analyze_stock(payload.stock_code, force_refresh=payload.force_refresh, phase=payload.phase)
    except SkillEngineError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail="确定性分析引擎失败: %s" % exc)


@router.get("/skill-report/engine", summary="确定性引擎状态")
def engine_status() -> Dict[str, Any]:
    return {
        "engine": "a-share-stock-analyst",
        "version": "v2.8.0",
        "bundled": (SKILL / "SKILL.md").exists(),
        "reports_dir": str(REPORTS),
        "disclaimer_fixed": True,
    }


html_router = APIRouter()


@html_router.get("/skill-reports/{code}/report.html", include_in_schema=False)
def serve_skill_html(code: str) -> HTMLResponse:
    return _serve_skill_file(code, "report.html", "text/html; charset=utf-8")


@html_router.get("/skill-reports/{code}/answer.md", include_in_schema=False)
def serve_skill_answer(code: str) -> HTMLResponse:
    return _serve_skill_file(code, "answer.md", "text/markdown; charset=utf-8")


def _serve_skill_file(code: str, name: str, media_type: str) -> HTMLResponse:
    if not re.fullmatch(r"\d{6}", code):
        raise HTTPException(status_code=400, detail="非法股票代码")
    path = (REPORTS / code / name).resolve()
    if not path.is_file() or REPORTS.resolve() not in path.parents:
        raise HTTPException(status_code=404, detail="研报尚未生成")
    return HTMLResponse(path.read_text(encoding="utf-8"), media_type=media_type)
