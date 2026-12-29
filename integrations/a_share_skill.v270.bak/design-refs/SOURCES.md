# 设计 Skill 原文与来源说明

本目录保存三套公开设计 skill 的原文副本（2026-12-24 从 GitHub 克隆），作为 `references/report-design.md` 与 `templates/stock-report.html` 的设计依据与溯源资产。**原文未做改动；股票分析专用规范见 `../references/report-design.md`，模板见 `../templates/stock-report.html`。**

| 子目录 | 来源 | Star 快照 | 许可 | 复制内容 | 借鉴重点 |
|---|---|---:|---|---|---|
| `ui-ux-pro-max/` | `nextlevelbuilder/ui-ux-pro-max-skill` | 169,026（2026-12-24） | MIT | `SKILL.md`、`README.zh.md`（官方简体中文）、`LICENSE`、`data/`、`references/`、`scripts/*.py`（不含测试夹具） | 10 优先级规则、192 条推理规则/79 种风格数据、16 语义色 token、可访问性 4.5:1、图表不可只靠颜色、交付前检查清单 |
| `ui-ux-pro-max-google-ai-studio/` | `oronno-sohel-aungkon/ui-ux-pro-max-google-ai-studio` | 2（2026-12-24） | MIT | `SYSTEM_INSTRUCTION.md`、`SYSTEM_INSTRUCTION_COMPACT.md`、`docs/`、`prompts/`、`README.md`、`LICENSE` | 面向 Google AI Studio / Gemini 的 System Instruction、Design System Card、Finance & Crypto 行业矩阵、10-Priority Decision Hierarchy |
| `gemini-frontend-design/` | `google-gemini/demolab` → `skills/gemini-frontend-design` | 8,855（2026-12-24） | Apache-2.0 | `SKILL.md`、`LICENSE` | Google Gemini 团队原作：反「模板味」、首屏按内容类型、≤2 字体 / ≤3 正文字号、禁用装饰徽章与假状态点、动效 140–240ms、桌面 + 390×844 视觉自检 |

## 使用与归功

- 本目录原文保留各自 LICENSE 与版权声明，仅供本地设计参考；直接复用原文时请遵守其许可条款。
- 若要复现 `ui-ux-pro-max` 的设计系统检索（可选，非股票分析模板运行所必需）：

```bash
python3 design-refs/ui-ux-pro-max/scripts/search.py "finance dashboard data-dense" --design-system
```

- 股票分析模板本身**不依赖**上述脚本、不依赖任何第三方包或 CDN，离线可用；融合后的规则已蒸馏进 `references/report-design.md`。
- 三套原文都针对通用网页设计；A 股本地化（涨红跌绿、¥、来源编号、免责声明原文、盘中/收盘口径、算图分离、阶段护栏）以 `references/report-design.md` 与 `SKILL.md` 硬规则为准，与原文冲突时以后者为准。
