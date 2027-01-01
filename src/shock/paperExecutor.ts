/**
 * Paper Executor: simulates order fills against the live book.
 *
 * For each signal, walks the book at signal time + estimated latency
 * and logs the fill it would have gotten.
 */

import * as fs from 'fs';
import * as path from 'path';
import { TradeOpportunity, PaperFill, Position, MarketInfo } from './types';
import { BookManager } from './bookManager';
import { ShockConfig } from './config';

export class PaperExecutor {
  private positions: Position[] = [];
  private logFile: fs.WriteStream;
  private tradesLogFile: fs.WriteStream;
  private totalPnl = 0;
  private totalFees = 0;
  private tradesCount = 0;

  constructor(
    private config: ShockConfig,
    private bookManager: BookManager,
    logDir: string
  ) {
    fs.mkdirSync(logDir, { recursive: true });
    this.logFile = fs.createWriteStream(path.join(logDir, 'paper_signals.jsonl'), { flags: 'a' });
    this.tradesLogFile = fs.createWriteStream(path.join(logDir, 'paper_trades.jsonl'), { flags: 'a' });
  }

  execute(opportunity: TradeOpportunity): PaperFill | null {
    const now = Date.now();
    const side = opportunity.token === 'Up' ? 'up' : 'down';

    const { shares, avgPrice } = this.bookManager.walkBook(
      opportunity.market.slug,
      side,
      opportunity.limitPrice
    );

    if (shares < 5) {
      this.logFile.write(JSON.stringify({
        type: 'signal_no_fill',
        ts: now,
        slug: opportunity.market.slug,
        token: opportunity.token,
        reason: 'insufficient_liquidity',
        availableShares: shares,
        limitPrice: opportunity.limitPrice,
        signal: opportunity.signal,
      }) + '\n');
      return null;
    }

    const fillShares = Math.min(shares, opportunity.shares);
    const fillPrice = avgPrice;
    const fee = this.calculateFee(fillShares, fillPrice, opportunity.market.feeRate);

    const fill: PaperFill = {
      opportunity,
      fillPrice,
      fillShares,
      fillMs: now,
      latencyMs: now - opportunity.signal.triggerMs,
      fee,
    };

    this.logFill(fill);
    this.addPosition(fill);
    this.tradesCount++;

    return fill;
  }

  private calculateFee(shares: number, price: number, rate: number): number {
    // fee = shares * rate * p * (1 - p), rounded to 5 decimals
    return Math.round(shares * rate * price * (1 - price) * 100000) / 100000;
  }

  private logFill(fill: PaperFill): void {
    const record = {
      type: 'paper_fill',
      ts: fill.fillMs,
      slug: fill.opportunity.market.slug,
      token: fill.opportunity.token,
      shares: fill.fillShares,
      price: fill.fillPrice,
      fee: fill.fee,
      cost: fill.fillShares * fill.fillPrice + fill.fee,
      limitPrice: fill.opportunity.limitPrice,
      preShockAsk: fill.opportunity.preShockAsk,
      tauS: fill.opportunity.tauS,
      latencyMs: fill.latencyMs,
      signal: {
        triggerMs: fill.opportunity.signal.triggerMs,
        direction: fill.opportunity.signal.direction,
        priceMove: fill.opportunity.signal.priceMove,
        binanceEventMs: fill.opportunity.signal.binanceEventMs,
      },
    };
    this.tradesLogFile.write(JSON.stringify(record) + '\n');
    console.log(
      `[paper] FILL: ${fill.opportunity.market.slug} ${fill.opportunity.token} ` +
      `${fill.fillShares.toFixed(2)} shares @ ${fill.fillPrice.toFixed(4)} ` +
      `(fee: $${fill.fee.toFixed(4)}, latency: ${fill.latencyMs}ms)`
    );
  }

  private addPosition(fill: PaperFill): void {
    this.positions.push({
      market: fill.opportunity.market,
      token: fill.opportunity.token,
      shares: fill.fillShares,
      entryPrice: fill.fillPrice,
      entryFee: fill.fee,
      entryMs: fill.fillMs,
    });
    this.totalFees += fill.fee;
  }

  resolveMarket(slug: string, outcome: 'Up' | 'Down'): void {
    const pos = this.positions.find((p) => p.market.slug === slug && !p.resolved);
    if (!pos) return;

    pos.resolved = true;
    pos.outcome = outcome;

    // Settlement: if token matches outcome, receive $1 per share; else $0
    const settlement = pos.token === outcome ? pos.shares : 0;
    const cost = pos.shares * pos.entryPrice + pos.entryFee;
    pos.pnl = settlement - cost;
    this.totalPnl += pos.pnl;

    const record = {
      type: 'paper_settlement',
      ts: Date.now(),
      slug: pos.market.slug,
      token: pos.token,
      outcome,
      shares: pos.shares,
      entryPrice: pos.entryPrice,
      entryFee: pos.entryFee,
      settlement,
      pnl: pos.pnl,
    };
    this.tradesLogFile.write(JSON.stringify(record) + '\n');

    const result = pos.token === outcome ? 'WIN' : 'LOSS';
    console.log(
      `[paper] SETTLE: ${slug} ${pos.token} -> ${outcome} = ${result} ` +
      `($${pos.pnl.toFixed(2)}, total: $${this.totalPnl.toFixed(2)})`
    );
  }

  getOpenPositions(): Position[] {
    return this.positions.filter((p) => !p.resolved);
  }

  getTotalPnl(): number {
    return this.totalPnl;
  }

  getTotalFees(): number {
    return this.totalFees;
  }

  getTradesCount(): number {
    return this.tradesCount;
  }

  getWinRate(): number {
    const resolved = this.positions.filter((p) => p.resolved);
    if (resolved.length === 0) return 0;
    const wins = resolved.filter((p) => p.token === p.outcome).length;
    return wins / resolved.length;
  }

  getStats(): {
    trades: number;
    resolved: number;
    wins: number;
    losses: number;
    pnl: number;
    fees: number;
    winRate: number;
  } {
    const resolved = this.positions.filter((p) => p.resolved);
    const wins = resolved.filter((p) => p.token === p.outcome).length;
    return {
      trades: this.tradesCount,
      resolved: resolved.length,
      wins,
      losses: resolved.length - wins,
      pnl: this.totalPnl,
      fees: this.totalFees,
      winRate: resolved.length > 0 ? wins / resolved.length : 0,
    };
  }

  close(): void {
    this.logFile.end();
    this.tradesLogFile.end();
  }
}
