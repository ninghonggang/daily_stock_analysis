import type React from 'react';
import type { ReportDetails as ReportDetailsType, RunDiagnosticSummary } from '../../types/analysis';
import { Badge, Card } from '../common';

interface SkillEngineStripProps {
  details?: ReportDetailsType;
  diagnosticSummary?: RunDiagnosticSummary | null;
  stockCode?: string;
}

type ActionProbs = {
  buy?: number;
  hold?: number;
  sell?: number;
  veto?: boolean;
  basis?: string;
};

const pick = (...sources: Array<unknown>) =>
  (camel: string, snake?: string): unknown => {
    for (const src of sources) {
      if (!src || typeof src !== 'object') continue;
      const obj = src as Record<string, unknown>;
      const key = snake || camel;
      if (obj[camel] !== undefined && obj[camel] !== null) return obj[camel];
      if (obj[key] !== undefined && obj[key] !== null) return obj[key];
    }
    return undefined;
  };

/**
 * Visible first-screen entry for the deterministic a-share-stock-analyst engine (v2.8.0).
 * Reads engine metadata from diagnosticSummary or rawResult and shows quantified
 * hold/buy/sell probabilities, factor basis and report links.
 */
export const SkillEngineStrip: React.FC<SkillEngineStripProps> = ({
  details,
  diagnosticSummary,
  stockCode,
}) => {
  const raw = (details?.rawResult && typeof details.rawResult === 'object'
    ? details.rawResult : undefined) as Record<string, unknown> | undefined;
  const get = pick(diagnosticSummary as unknown, raw);

  const engine = String(get('engine') || '');
  const version = String(get('version') || engine.match(/v\d+\.\d+\.\d+/)?.[0] || 'v2.8.0');
  const probsRaw = (get('actionProbs', 'action_probs') || get('probs')) as ActionProbs | undefined;
  const exactCode = String(stockCode || get('stockCode', 'stock_code') || '').match(/\d{6}/)?.[0] || '';
  const htmlUrlRaw = get('htmlUrl', 'html_url');
  const answerUrlRaw = get('answerUrl', 'answer_url');
  const htmlUrl = typeof htmlUrlRaw === 'string' && htmlUrlRaw
    ? htmlUrlRaw : (exactCode ? `/skill-reports/${exactCode}/report.html` : '');
  const answerUrl = typeof answerUrlRaw === 'string' && answerUrlRaw
    ? answerUrlRaw : (exactCode ? `/skill-reports/${exactCode}/answer.md` : '');
  const basis = String(get('conclusionBasis', 'conclusion_basis') || probsRaw?.basis || '');

  const isSkillEngine = engine.includes('a-share-stock-analyst')
    || Boolean(probsRaw && typeof probsRaw === 'object' && 'factors' in probsRaw)
    || Boolean(htmlUrl.includes('/skill-reports/'));
  if (!isSkillEngine) return null;

  const hold = Number(probsRaw?.hold ?? NaN);
  const buy = Number(probsRaw?.buy ?? NaN);
  const sell = Number(probsRaw?.sell ?? NaN);
  const validProbs = [hold, buy, sell].every((v) => Number.isFinite(v))
    && Math.abs(hold + buy + sell - 100) < 0.01;

  return (
    <Card variant="bordered" padding="sm" className="home-panel-card">
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="info" className="shadow-none font-mono">
              确定性引擎 {version}
            </Badge>
            {probsRaw?.veto ? (
              <Badge variant="warning" className="shadow-none">大盘做多否决</Badge>
            ) : null}
          </div>
          <div className="flex flex-wrap items-center gap-3 text-xs">
            {htmlUrl ? (
              <a
                href={htmlUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="text-primary hover:underline font-medium"
              >
                打开五图 HTML 研报 ↗
              </a>
            ) : null}
            {answerUrl ? (
              <a
                href={answerUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="text-primary hover:underline font-medium"
              >
                Markdown 回答 ↗
              </a>
            ) : null}
          </div>
        </div>

        {validProbs ? (
          <>
            <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm font-medium">
              <span>持有 <span className="num font-mono">{hold}%</span></span>
              <span style={{ color: 'var(--home-price-up)' }}>
                买入 <span className="num font-mono">{buy}%</span>
              </span>
              <span style={{ color: 'var(--home-price-down)' }}>
                卖出 <span className="num font-mono">{sell}%</span>
              </span>
              <span className="text-xs text-muted-text">七类因子加权 · 合计 100%</span>
            </div>
            <div className="flex h-2 w-full overflow-hidden rounded-full bg-border/50" aria-label="动作概率分布">
              <div style={{ width: `${hold}%`, background: 'var(--color-primary, #3b82f6)' }} />
              <div style={{ width: `${buy}%`, background: 'var(--home-price-up)' }} />
              <div style={{ width: `${sell}%`, background: 'var(--home-price-down)' }} />
            </div>
          </>
        ) : null}

        {basis ? (
          <p className="text-xs leading-5 text-muted-text">结论依据：{basis}</p>
        ) : null}
      </div>
    </Card>
  );
};
