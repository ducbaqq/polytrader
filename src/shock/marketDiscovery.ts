/**
 * Market Discovery: pre-fetches upcoming btc-updown-5m markets and their token IDs.
 *
 * Discovers the current and next 5m window's markets ahead of time so nothing
 * is fetched on the hot path.
 */

import { MarketInfo } from './types';
import { ShockConfig, GAMMA_URL } from './config';

interface GammaMarket {
  conditionId: string;
  outcomes: string;       // JSON: ["Up", "Down"]
  clobTokenIds: string;   // JSON: [up_token, down_token]
  eventStartTime?: string;
  endDate?: string;
  acceptingOrders?: boolean;
}

interface GammaEvent {
  slug: string;
  startTime: string;
  endDate: string;
  markets: GammaMarket[];
}

export class MarketDiscovery {
  private markets = new Map<string, MarketInfo>();
  private discoveryTimer: NodeJS.Timeout | null = null;
  private onMarketDiscovered: ((market: MarketInfo) => void) | null = null;

  constructor(private config: ShockConfig) {}

  async start(onMarketDiscovered: (market: MarketInfo) => void): Promise<void> {
    this.onMarketDiscovered = onMarketDiscovered;
    await this.discover();
    this.discoveryTimer = setInterval(() => this.discover(), 30_000);
  }

  stop(): void {
    if (this.discoveryTimer) {
      clearInterval(this.discoveryTimer);
      this.discoveryTimer = null;
    }
  }

  private async discover(): Promise<void> {
    const now = Date.now();
    const windowLength = 5 * 60 * 1000; // 5 minutes

    for (const coin of this.config.coins) {
      const currentWindowStart = Math.floor(now / windowLength) * windowLength;

      for (let offset = 0; offset <= 1; offset++) {
        const windowStart = currentWindowStart + offset * windowLength;
        const windowEnd = windowStart + windowLength;
        const slug = `${coin}-updown-5m-${Math.floor(windowStart / 1000)}`;

        if (this.markets.has(slug)) continue;

        try {
          const market = await this.fetchMarket(slug, coin, windowStart, windowEnd);
          if (market) {
            this.markets.set(slug, market);
            this.onMarketDiscovered?.(market);
            console.log(`[discovery] Found market: ${slug} (up=${market.upToken.slice(0, 8)}...)`);
          }
        } catch (e) {
          // Market may not exist yet; will retry
        }
      }
    }

    const expired = [...this.markets.entries()].filter(
      ([, m]) => m.windowEndMs < now - 10 * 60_000
    );
    for (const [slug] of expired) {
      this.markets.delete(slug);
    }
  }

  private async fetchMarket(
    slug: string,
    coin: string,
    windowStart: number,
    windowEnd: number
  ): Promise<MarketInfo | null> {
    const url = `${GAMMA_URL}/markets?slug=${slug}`;
    const res = await fetch(url, { signal: AbortSignal.timeout(5000) });
    if (!res.ok) return null;

    const data = (await res.json()) as GammaEvent[];
    if (!data || data.length === 0) return null;

    const event = data[0];
    const mk = (event as any).markets?.[0] || event;

    if (!mk.conditionId || !mk.clobTokenIds) return null;
    if (mk.acceptingOrders === false) return null;

    const tokens = JSON.parse(mk.clobTokenIds);
    const outcomes = JSON.parse(mk.outcomes || '["Up", "Down"]');

    if (outcomes[0] !== 'Up' || outcomes[1] !== 'Down') {
      console.warn(`[discovery] Unexpected outcomes for ${slug}: ${outcomes}`);
      return null;
    }

    const feeRate = coin === 'btc' ? this.config.feeRateBtc5m : this.config.feeRateOther;

    return {
      slug,
      conditionId: mk.conditionId,
      upToken: tokens[0],
      downToken: tokens[1],
      windowStartMs: windowStart,
      windowEndMs: windowEnd,
      coin,
      feeRate,
    };
  }

  getMarket(slug: string): MarketInfo | undefined {
    return this.markets.get(slug);
  }

  getActiveMarkets(nowMs: number): MarketInfo[] {
    return [...this.markets.values()].filter(
      (m) => m.windowStartMs <= nowMs && nowMs < m.windowEndMs
    );
  }

  getCurrentMarketSlug(coin: string, nowMs: number): string {
    const windowLength = 5 * 60 * 1000;
    const windowStart = Math.floor(nowMs / windowLength) * windowLength;
    return `${coin}-updown-5m-${Math.floor(windowStart / 1000)}`;
  }

  getAllMarkets(): MarketInfo[] {
    return [...this.markets.values()];
  }
}
