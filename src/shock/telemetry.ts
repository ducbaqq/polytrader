/**
 * Telemetry: tracks latency metrics and generates reports.
 */

import * as fs from 'fs';
import * as path from 'path';
import { LatencyMetrics, DailyStats, ShockSignal, TradeOpportunity, PaperFill, LiveOrder } from './types';
import { ShockConfig } from './config';

export class Telemetry {
  private metrics: LatencyMetrics = {
    binanceEventToRecv: [],
    decisionTime: [],
    orderSendTime: [],
    orderAckTime: [],
  };
  private signals: ShockSignal[] = [];
  private opportunities: TradeOpportunity[] = [];
  private fills: (PaperFill | LiveOrder)[] = [];
  private startTime = Date.now();
  private logFile: fs.WriteStream;

  constructor(
    private config: ShockConfig,
    logDir: string
  ) {
    fs.mkdirSync(logDir, { recursive: true });
    this.logFile = fs.createWriteStream(path.join(logDir, 'telemetry.jsonl'), { flags: 'a' });
  }

  recordSignal(signal: ShockSignal, recvMs: number): void {
    this.signals.push(signal);
    this.metrics.binanceEventToRecv.push(recvMs - signal.binanceEventMs);
    this.logFile.write(JSON.stringify({
      type: 'signal',
      ts: Date.now(),
      ...signal,
      binanceLatencyMs: recvMs - signal.binanceEventMs,
    }) + '\n');
  }

  recordOpportunity(opp: TradeOpportunity): void {
    this.opportunities.push(opp);
    this.logFile.write(JSON.stringify({
      type: 'opportunity',
      ts: Date.now(),
      slug: opp.market.slug,
      token: opp.token,
      preShockAsk: opp.preShockAsk,
      spread: opp.spread,
      tauS: opp.tauS,
      limitPrice: opp.limitPrice,
    }) + '\n');
  }

  recordFill(fill: PaperFill | LiveOrder): void {
    this.fills.push(fill);
    if ('fillMs' in fill) {
      this.metrics.decisionTime.push(fill.latencyMs);
    } else {
      this.metrics.orderSendTime.push(fill.ackMs - fill.sendMs);
    }
  }

  percentile(arr: number[], p: number): number {
    if (arr.length === 0) return 0;
    const sorted = [...arr].sort((a, b) => a - b);
    const idx = Math.floor(sorted.length * p);
    return sorted[Math.min(idx, sorted.length - 1)];
  }

  getLatencyStats(): {
    binanceP50: number;
    binanceP90: number;
    binanceP99: number;
    decisionP50: number;
    decisionP90: number;
    orderP50: number;
    orderP90: number;
  } {
    return {
      binanceP50: this.percentile(this.metrics.binanceEventToRecv, 0.5),
      binanceP90: this.percentile(this.metrics.binanceEventToRecv, 0.9),
      binanceP99: this.percentile(this.metrics.binanceEventToRecv, 0.99),
      decisionP50: this.percentile(this.metrics.decisionTime, 0.5),
      decisionP90: this.percentile(this.metrics.decisionTime, 0.9),
      orderP50: this.percentile(this.metrics.orderSendTime, 0.5),
      orderP90: this.percentile(this.metrics.orderSendTime, 0.9),
    };
  }

  getSummary(): {
    uptimeMs: number;
    signals: number;
    opportunities: number;
    fills: number;
    latency: ReturnType<Telemetry['getLatencyStats']>;
  } {
    return {
      uptimeMs: Date.now() - this.startTime,
      signals: this.signals.length,
      opportunities: this.opportunities.length,
      fills: this.fills.length,
      latency: this.getLatencyStats(),
    };
  }

  generateDailyReport(pnl: number, fees: number, wins: number, losses: number): string {
    const summary = this.getSummary();
    const latency = summary.latency;
    const winRate = wins + losses > 0 ? (wins / (wins + losses) * 100).toFixed(1) : '0.0';

    const lines = [
      `📊 Daily Report - ${new Date().toISOString().split('T')[0]}`,
      `Mode: ${this.config.mode}`,
      '',
      '📈 Performance:',
      `  Signals: ${summary.signals}`,
      `  Opportunities: ${summary.opportunities}`,
      `  Trades: ${wins + losses}`,
      `  Wins: ${wins} | Losses: ${losses} (${winRate}%)`,
      `  P&L: $${pnl.toFixed(2)} (fees: $${fees.toFixed(2)})`,
      '',
      '⏱️ Latency (ms):',
      `  Binance event→recv: p50=${latency.binanceP50.toFixed(0)} p90=${latency.binanceP90.toFixed(0)}`,
      `  Decision time: p50=${latency.decisionP50.toFixed(0)} p90=${latency.decisionP90.toFixed(0)}`,
      `  Order RTT: p50=${latency.orderP50.toFixed(0)} p90=${latency.orderP90.toFixed(0)}`,
      '',
      `⏰ Uptime: ${Math.floor(summary.uptimeMs / 3600000)}h ${Math.floor((summary.uptimeMs % 3600000) / 60000)}m`,
    ];

    return lines.join('\n');
  }

  async sendTelegramReport(report: string): Promise<void> {
    const token = process.env.TELEGRAM_BOT_TOKEN;
    const chatId = process.env.TELEGRAM_CHAT_ID;
    if (!token || !chatId) return;

    try {
      const url = `https://api.telegram.org/bot${token}/sendMessage`;
      await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          chat_id: chatId,
          text: report,
          parse_mode: 'Markdown',
        }),
      });
    } catch (e) {
      console.error('[telemetry] Failed to send Telegram report:', e);
    }
  }

  close(): void {
    this.logFile.end();
  }
}
