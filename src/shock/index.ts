/**
 * BTC Shock Trader: low-latency trading on Polymarket crypto Up/Down markets.
 *
 * Strategy: BTC Shock Lead-Lag (backtest report section 4, Strategy A)
 * - Subscribe to Binance BTCUSDT futures trades
 * - Trigger on |price(t)/price(t-500ms) - 1| >= 0.0008 (8bps)
 * - Buy shock-direction token in btc-updown-5m markets
 * - Hold to settlement
 */

import 'dotenv/config';
import * as fs from 'fs';
import * as path from 'path';
import WebSocket from 'ws';
import { loadConfig, ShockConfig, BINANCE_FUT_WS, GAMMA_URL } from './config';
import { ShockDetector } from './shockDetector';
import { MarketDiscovery } from './marketDiscovery';
import { BookManager } from './bookManager';
import { PaperExecutor } from './paperExecutor';
import { LiveExecutor } from './liveExecutor';
import { Telemetry } from './telemetry';
import { ShockSignal, TradeOpportunity, MarketInfo } from './types';

class ShockTrader {
  private config: ShockConfig;
  private detector: ShockDetector;
  private discovery: MarketDiscovery;
  private books: BookManager;
  private paperExecutor: PaperExecutor | null = null;
  private liveExecutor: LiveExecutor | null = null;
  private telemetry: Telemetry;

  private binanceWs: WebSocket | null = null;
  private reconnectTimer: NodeJS.Timeout | null = null;
  private lastBinanceMsg = 0;
  private stopped = false;
  private haltFile: string;
  private logDir: string;

  constructor() {
    this.config = loadConfig();
    this.logDir = process.env.LOG_DIR || './data/shock';
    this.haltFile = path.join(this.logDir, 'HALT');

    this.detector = new ShockDetector(this.config);
    this.discovery = new MarketDiscovery(this.config);
    this.books = new BookManager();
    this.telemetry = new Telemetry(this.config, this.logDir);

    if (this.config.mode === 'PAPER') {
      this.paperExecutor = new PaperExecutor(this.config, this.books, this.logDir);
    } else {
      this.liveExecutor = new LiveExecutor(this.config, this.logDir);
    }
  }

  async start(): Promise<void> {
    console.log(`[trader] Starting in ${this.config.mode} mode`);
    console.log(`[trader] Coins: ${this.config.coins.join(', ')}`);
    console.log(`[trader] Stake: $${this.config.stakeUsd} per trade`);
    console.log(`[trader] Log dir: ${this.logDir}`);

    fs.mkdirSync(this.logDir, { recursive: true });

    // Remove any existing halt file on fresh start
    if (fs.existsSync(this.haltFile)) {
      console.log('[trader] Removing existing HALT file');
      fs.unlinkSync(this.haltFile);
    }

    // Start components
    await this.books.start();
    await this.discovery.start((market) => this.onMarketDiscovered(market));

    if (this.liveExecutor) {
      await this.liveExecutor.start();
    }

    this.connectBinance();

    // Status line every 60s
    setInterval(() => this.printStatus(), 60_000);

    // Daily report at configured hour
    this.scheduleDailyReport();

    // Check for halt file
    setInterval(() => this.checkHalt(), 5_000);

    // Resolution polling
    setInterval(() => this.checkResolutions(), 30_000);

    console.log('[trader] Started successfully');
  }

  private connectBinance(): void {
    if (this.stopped) return;

    console.log('[binance] Connecting to', BINANCE_FUT_WS);
    this.binanceWs = new WebSocket(BINANCE_FUT_WS, { perMessageDeflate: false });

    this.binanceWs.on('open', () => {
      console.log('[binance] Connected');
      this.lastBinanceMsg = Date.now();
    });

    this.binanceWs.on('message', (data) => {
      const recvMs = Date.now();
      this.lastBinanceMsg = recvMs;
      this.onBinanceTrade(data.toString(), recvMs);
    });

    this.binanceWs.on('close', () => {
      console.log('[binance] Disconnected');
      if (!this.stopped) {
        this.reconnectTimer = setTimeout(() => this.connectBinance(), 1000);
      }
    });

    this.binanceWs.on('error', (e) => {
      console.error('[binance] Error:', e.message);
    });

    // Stale detection
    setInterval(() => {
      if (Date.now() - this.lastBinanceMsg > 30_000) {
        console.log('[binance] Stale connection, reconnecting');
        this.binanceWs?.terminate();
      }
    }, 5_000);
  }

  private onBinanceTrade(raw: string, recvMs: number): void {
    try {
      const d = JSON.parse(raw);
      if (d.e !== 'trade') return;

      const eventMs = d.E;
      const price = parseFloat(d.p);

      const signal = this.detector.onTrade(eventMs, price, recvMs);
      if (signal) {
        this.onShockSignal(signal, recvMs);
      }
    } catch (e) {
      // Ignore parse errors
    }
  }

  private onShockSignal(signal: ShockSignal, recvMs: number): void {
    this.telemetry.recordSignal(signal, recvMs);

    const direction = signal.direction > 0 ? 'UP' : 'DOWN';
    const bps = Math.abs(signal.priceMove * 10000).toFixed(1);
    console.log(
      `[signal] SHOCK ${direction} ${bps}bps | ` +
      `BTC ${signal.priceThen.toFixed(0)} → ${signal.priceNow.toFixed(0)} | ` +
      `latency ${recvMs - signal.binanceEventMs}ms`
    );

    // Check for halt
    if (fs.existsSync(this.haltFile)) {
      console.log('[trader] HALTED - skipping signal');
      return;
    }

    // Find trading opportunities
    const opportunities = this.findOpportunities(signal);

    for (const opp of opportunities) {
      this.telemetry.recordOpportunity(opp);
      this.executeOpportunity(opp);
    }
  }

  private findOpportunities(signal: ShockSignal): TradeOpportunity[] {
    const now = Date.now();
    const opportunities: TradeOpportunity[] = [];

    for (const coin of this.config.coins) {
      const slug = this.discovery.getCurrentMarketSlug(coin, now);
      const market = this.discovery.getMarket(slug);

      if (!market) {
        console.log(`[trader] Market not found: ${slug}`);
        continue;
      }

      // Check time to resolution
      const tauMs = market.windowEndMs - now;
      const tauS = tauMs / 1000;

      if (tauS < this.config.minTauS || tauS > this.config.maxTauS) {
        console.log(`[trader] ${slug}: tau ${tauS.toFixed(0)}s out of range [${this.config.minTauS}, ${this.config.maxTauS}]`);
        continue;
      }

      // Determine token to buy
      const token = signal.direction > 0 ? 'Up' : 'Down';
      const tokenSide = token === 'Up' ? 'up' : 'down';
      const tokenId = token === 'Up' ? market.upToken : market.downToken;

      // Get book state
      const ask = this.books.getBestAsk(slug, tokenSide);
      const bid = this.books.getBestBid(slug, tokenSide);

      if (ask === undefined || bid === undefined) {
        console.log(`[trader] ${slug}: no book data`);
        continue;
      }

      const spread = ask - bid;

      // Apply filters
      if (ask < this.config.minAsk || ask > this.config.maxAsk) {
        console.log(`[trader] ${slug}: ask ${ask.toFixed(2)} out of range [${this.config.minAsk}, ${this.config.maxAsk}]`);
        continue;
      }

      if (spread > this.config.maxSpread) {
        console.log(`[trader] ${slug}: spread ${spread.toFixed(2)} > ${this.config.maxSpread}`);
        continue;
      }

      // Calculate limit price and size
      const limitPrice = Math.round((ask + this.config.maxSlippage) * 100) / 100;
      const shares = Math.floor(this.config.stakeUsd / limitPrice);

      if (shares < 5) {
        console.log(`[trader] ${slug}: shares ${shares} < 5 minimum`);
        continue;
      }

      opportunities.push({
        signal,
        market,
        token,
        tokenId,
        preShockAsk: ask,
        preShockBid: bid,
        spread,
        tauS,
        limitPrice,
        shares,
      });
    }

    return opportunities;
  }

  private async executeOpportunity(opp: TradeOpportunity): Promise<void> {
    console.log(
      `[trade] ${opp.market.slug} ${opp.token} | ` +
      `ask=${opp.preShockAsk.toFixed(2)} spread=${opp.spread.toFixed(2)} tau=${opp.tauS.toFixed(0)}s | ` +
      `limit=${opp.limitPrice.toFixed(2)} size=${opp.shares}`
    );

    if (this.config.mode === 'PAPER' && this.paperExecutor) {
      const fill = this.paperExecutor.execute(opp);
      if (fill) {
        this.telemetry.recordFill(fill);
      }
    } else if (this.config.mode === 'LIVE' && this.liveExecutor) {
      const order = await this.liveExecutor.execute(opp);
      if (order) {
        this.telemetry.recordFill(order);
      }
    }
  }

  private onMarketDiscovered(market: MarketInfo): void {
    this.books.subscribeMarket(market);
  }

  private async checkResolutions(): Promise<void> {
    const executor = this.paperExecutor || this.liveExecutor;
    if (!executor) return;

    // In a full implementation, poll Gamma for market resolutions
    // For now, markets resolve at their window end based on outcome
    // This would be replaced with actual resolution checking
  }

  private printStatus(): void {
    const executor = this.paperExecutor || this.liveExecutor;
    const stats = executor?.getStats() || { trades: 0, pnl: 0, wins: 0, losses: 0 };
    const summary = this.telemetry.getSummary();

    console.log(
      `[status] ${this.config.mode} | signals=${summary.signals} opps=${summary.opportunities} ` +
      `trades=${stats.trades} W/L=${stats.wins}/${stats.losses} pnl=$${stats.pnl.toFixed(2)} | ` +
      `binance_p50=${summary.latency.binanceP50.toFixed(0)}ms`
    );
  }

  private scheduleDailyReport(): void {
    const now = new Date();
    const target = new Date(now);
    target.setUTCHours(this.config.dailyReportHour, 0, 0, 0);
    if (target <= now) {
      target.setDate(target.getDate() + 1);
    }

    const delay = target.getTime() - now.getTime();
    setTimeout(() => {
      this.sendDailyReport();
      setInterval(() => this.sendDailyReport(), 24 * 60 * 60 * 1000);
    }, delay);
  }

  private async sendDailyReport(): Promise<void> {
    const executor = this.paperExecutor || this.liveExecutor;
    const stats = executor?.getStats() || { trades: 0, pnl: 0, fees: 0, wins: 0, losses: 0 };

    const report = this.telemetry.generateDailyReport(
      stats.pnl,
      stats.fees,
      stats.wins,
      stats.losses
    );

    console.log('\n' + report + '\n');

    if (this.config.telegramEnabled) {
      await this.telemetry.sendTelegramReport(report);
    }

    // Reset daily counters for live mode
    if (this.liveExecutor) {
      this.liveExecutor.resetDaily();
    }
  }

  private checkHalt(): void {
    if (fs.existsSync(this.haltFile) && !this.stopped) {
      console.log('[trader] HALT file detected - stopping new trades');
    }
  }

  async stop(): Promise<void> {
    console.log('[trader] Stopping...');
    this.stopped = true;

    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    if (this.binanceWs) this.binanceWs.terminate();

    this.discovery.stop();
    this.books.stop();
    this.paperExecutor?.close();
    this.liveExecutor?.stop();
    this.telemetry.close();

    console.log('[trader] Stopped');
  }
}

async function main(): Promise<void> {
  const trader = new ShockTrader();

  process.on('SIGINT', async () => {
    await trader.stop();
    process.exit(0);
  });

  process.on('SIGTERM', async () => {
    await trader.stop();
    process.exit(0);
  });

  await trader.start();
}

main().catch((e) => {
  console.error('[trader] Fatal error:', e);
  process.exit(1);
});
