import type React from 'react';
import type { ReportDetails as ReportDetailsType } from '../../types/analysis';
import { Badge, Card } from '../common';

interface SkillEngineStripProps {
  details?: ReportDetailsType;
}

type ActionProbs = {
  buy?: number;
  hold?: number;
  sell?: number;
  veto?: boolean;
  basis?: string;
};

const pick = (raw: Record<string, unknown>, camel: string, snake: string): unknown =>
  raw[camel] !== undefined ? raw[camel] : raw[snake];

/**
 * Visible entry for the deterministic a-share-stock-analyst engine (v2.8.0).
 * Shows quantified hold/buy/sell probabilities, factor basis and report links.
 */
export const SkillEngineStrip: React.FC<SkillEngineStripProps> = ({ details }) => {
  const raw = details?.rawResult;
  if (!raw || typeof raw !== 'object') return null;

  const engine = String(pick(raw, 'engine', 'engine') || '');
  if (!engine.includes('a-share-stock-analyst')) return null;

  const version = engine.match(/v\d+\.\d+\.\d+/)?.[0] || '';
  const probsRaw = pick(raw, 'actionProbs', 'action_probs') as ActionProbs | undefined;
  const htmlUrl = pick(raw, 'htmlUrl', 'html_url');
  const answerUrl = pick(raw, 'answerUrl', 'answer_url');
  const basis = String(pick(raw, 'conclusionBasis', 'conclusion_basis') || probsRaw?.basis || '');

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
            {typeof htmlUrl === 'string' && htmlUrl ? (
              <a
                href={htmlUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="text-primary hover:underline font-medium"
              >
                打开五图 HTML 研报 ↗
              </a>
            ) : null}
            {typeof answerUrl === 'string' && answerUrl ? (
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
