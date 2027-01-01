/**
 * Live Executor: places real orders via the polymarket-client Python SDK.
 *
 * Uses a subprocess to call Python because the SDK handles the POLY_1271
 * signature type correctly (verified in the attached latency tests).
 */

import { spawn, ChildProcess } from 'child_process';
import * as fs from 'fs';
import * as path from 'path';
import { TradeOpportunity, LiveOrder, Position } from './types';
import { ShockConfig } from './config';

interface OrderRequest {
  id: string;
  tokenId: string;
  side: 'BUY';
  price: string;
  size: string;
  orderType: 'FOK';
}

interface OrderResponse {
  id: string;
  success: boolean;
  orderId?: string;
  status?: string;
  filledShares?: number;
  filledPrice?: number;
  fee?: number;
  error?: string;
  sendMs: number;
  ackMs: number;
}

export class LiveExecutor {
  private pythonProcess: ChildProcess | null = null;
  private pendingRequests = new Map<string, (response: OrderResponse) => void>();
  private positions: Position[] = [];
  private logFile: fs.WriteStream;
  private totalPnl = 0;
  private totalFees = 0;
  private tradesCount = 0;
  private requestId = 0;
  private dailyLoss = 0;
  private hourlyTrades: number[] = [];

  constructor(
    private config: ShockConfig,
    logDir: string
  ) {
    fs.mkdirSync(logDir, { recursive: true });
    this.logFile = fs.createWriteStream(path.join(logDir, 'live_orders.jsonl'), { flags: 'a' });
  }

  async start(): Promise<void> {
    const scriptPath = path.join(__dirname, '../../scripts/shock/order_executor.py');

    this.pythonProcess = spawn('python3', [scriptPath], {
      env: {
        ...process.env,
        PYTHONUNBUFFERED: '1',
      },
      stdio: ['pipe', 'pipe', 'pipe'],
    });

    this.pythonProcess.stdout!.on('data', (data) => {
      const lines = data.toString().split('\n').filter((l: string) => l.trim());
      for (const line of lines) {
        try {
          const response = JSON.parse(line) as OrderResponse;
          const resolver = this.pendingRequests.get(response.id);
          if (resolver) {
            resolver(response);
            this.pendingRequests.delete(response.id);
          }
        } catch (e) {
          console.log('[live] Python stdout:', line);
        }
      }
    });

    this.pythonProcess.stderr!.on('data', (data) => {
      console.error('[live] Python stderr:', data.toString());
    });

    this.pythonProcess.on('exit', (code) => {
      console.log(`[live] Python process exited with code ${code}`);
      this.pythonProcess = null;
    });

    // Wait for ready signal
    await new Promise<void>((resolve) => {
      const timeout = setTimeout(() => resolve(), 5000);
      const checkReady = (data: Buffer) => {
        if (data.toString().includes('READY')) {
          clearTimeout(timeout);
          this.pythonProcess?.stdout?.off('data', checkReady);
          resolve();
        }
      };
      this.pythonProcess?.stdout?.on('data', checkReady);
    });

    console.log('[live] Executor ready');
  }

  stop(): void {
    if (this.pythonProcess) {
      this.pythonProcess.stdin!.write(JSON.stringify({ type: 'shutdown' }) + '\n');
      setTimeout(() => {
        this.pythonProcess?.kill();
        this.pythonProcess = null;
      }, 2000);
    }
    this.logFile.end();
  }

  async execute(opportunity: TradeOpportunity): Promise<LiveOrder | null> {
    if (!this.pythonProcess) {
      console.error('[live] Executor not started');
      return null;
    }

    // Check risk limits
    if (!this.checkRiskLimits()) {
      console.log('[live] Risk limit hit, skipping order');
      return null;
    }

    const reqId = `req_${++this.requestId}`;
    const request: OrderRequest = {
      id: reqId,
      tokenId: opportunity.tokenId,
      side: 'BUY',
      price: opportunity.limitPrice.toFixed(2),
      size: opportunity.shares.toFixed(0),
      orderType: 'FOK',
    };

    const sendMs = Date.now();

    return new Promise((resolve) => {
      const timeout = setTimeout(() => {
        this.pendingRequests.delete(reqId);
        const order: LiveOrder = {
          opportunity,
          orderId: '',
          sendMs,
          ackMs: Date.now(),
          status: 'expired',
          error: 'timeout',
        };
        this.logOrder(order);
        resolve(order);
      }, 10000);

      this.pendingRequests.set(reqId, (response) => {
        clearTimeout(timeout);
        const order = this.processResponse(opportunity, response, sendMs);
        resolve(order);
      });

      this.pythonProcess!.stdin!.write(JSON.stringify(request) + '\n');
    });
  }

  private processResponse(
    opportunity: TradeOpportunity,
    response: OrderResponse,
    sendMs: number
  ): LiveOrder {
    const order: LiveOrder = {
      opportunity,
      orderId: response.orderId || '',
      sendMs,
      ackMs: response.ackMs,
      status: response.success ? 'filled' : 'rejected',
      fillPrice: response.filledPrice,
      fillShares: response.filledShares,
      fee: response.fee,
      error: response.error,
    };

    this.logOrder(order);

    if (order.status === 'filled' && order.fillShares && order.fillShares > 0) {
      this.addPosition(order);
      this.tradesCount++;
      this.hourlyTrades.push(Date.now());
    }

    return order;
  }

  private logOrder(order: LiveOrder): void {
    const record = {
      type: 'live_order',
      ts: Date.now(),
      slug: order.opportunity.market.slug,
      token: order.opportunity.token,
      status: order.status,
      orderId: order.orderId,
      sendMs: order.sendMs,
      ackMs: order.ackMs,
      latencyMs: order.ackMs - order.sendMs,
      fillShares: order.fillShares,
      fillPrice: order.fillPrice,
      fee: order.fee,
      error: order.error,
      limitPrice: order.opportunity.limitPrice,
      signal: order.opportunity.signal,
    };
    this.logFile.write(JSON.stringify(record) + '\n');

    if (order.status === 'filled') {
      console.log(
        `[live] FILLED: ${order.opportunity.market.slug} ${order.opportunity.token} ` +
        `${order.fillShares} shares @ ${order.fillPrice} ` +
        `(latency: ${order.ackMs - order.sendMs}ms)`
      );
    } else {
      console.log(
        `[live] ${order.status.toUpperCase()}: ${order.opportunity.market.slug} ` +
        `${order.error || ''}`
      );
    }
  }

  private addPosition(order: LiveOrder): void {
    if (!order.fillShares || !order.fillPrice) return;

    this.positions.push({
      market: order.opportunity.market,
      token: order.opportunity.token,
      shares: order.fillShares,
      entryPrice: order.fillPrice,
      entryFee: order.fee || 0,
      entryMs: order.ackMs,
    });

    this.totalFees += order.fee || 0;
  }

  private checkRiskLimits(): boolean {
    // Check daily loss limit
    if (this.dailyLoss >= this.config.maxDailyLossUsd) {
      console.log(`[live] Daily loss limit reached: $${this.dailyLoss}`);
      return false;
    }

    // Check max concurrent positions
    const openPositions = this.positions.filter((p) => !p.resolved).length;
    if (openPositions >= this.config.maxConcurrentPositions) {
      console.log(`[live] Max concurrent positions reached: ${openPositions}`);
      return false;
    }

    // Check hourly rate limit
    const oneHourAgo = Date.now() - 60 * 60 * 1000;
    this.hourlyTrades = this.hourlyTrades.filter((t) => t > oneHourAgo);
    if (this.hourlyTrades.length >= this.config.maxTradesPerHour) {
      console.log(`[live] Hourly trade limit reached: ${this.hourlyTrades.length}`);
      return false;
    }

    return true;
  }

  resolveMarket(slug: string, outcome: 'Up' | 'Down'): void {
    const pos = this.positions.find((p) => p.market.slug === slug && !p.resolved);
    if (!pos) return;

    pos.resolved = true;
    pos.outcome = outcome;

    const settlement = pos.token === outcome ? pos.shares : 0;
    const cost = pos.shares * pos.entryPrice + pos.entryFee;
    pos.pnl = settlement - cost;
    this.totalPnl += pos.pnl;

    if (pos.pnl < 0) {
      this.dailyLoss += Math.abs(pos.pnl);
    }

    const record = {
      type: 'live_settlement',
      ts: Date.now(),
      slug: pos.market.slug,
      token: pos.token,
      outcome,
      shares: pos.shares,
      entryPrice: pos.entryPrice,
      fee: pos.entryFee,
      settlement,
      pnl: pos.pnl,
    };
    this.logFile.write(JSON.stringify(record) + '\n');

    console.log(
      `[live] SETTLE: ${slug} ${pos.token} -> ${outcome} = ` +
      `${pos.token === outcome ? 'WIN' : 'LOSS'} ($${pos.pnl.toFixed(2)})`
    );
  }

  getStats() {
    const resolved = this.positions.filter((p) => p.resolved);
    const wins = resolved.filter((p) => p.token === p.outcome).length;
    return {
      trades: this.tradesCount,
      resolved: resolved.length,
      wins,
      losses: resolved.length - wins,
      pnl: this.totalPnl,
      fees: this.totalFees,
      dailyLoss: this.dailyLoss,
      winRate: resolved.length > 0 ? wins / resolved.length : 0,
    };
  }

  resetDaily(): void {
    this.dailyLoss = 0;
    this.hourlyTrades = [];
  }
}
