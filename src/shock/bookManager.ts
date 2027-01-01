/**
 * Book Manager: maintains live order book state for target markets.
 *
 * Subscribes to Polymarket CLOB WebSocket for real-time book updates.
 */

import WebSocket from 'ws';
import { BookState, BookLevel, MarketBook, MarketInfo } from './types';
import { CLOB_WS_URL } from './config';

export class BookManager {
  private ws: WebSocket | null = null;
  private books = new Map<string, MarketBook>();
  private subscribedTokens = new Set<string>();
  private tokenToSlug = new Map<string, string>();
  private tokenToSide = new Map<string, 'up' | 'down'>();
  private reconnectTimer: NodeJS.Timeout | null = null;
  private pingTimer: NodeJS.Timeout | null = null;
  private lastMessage = 0;
  private stopped = false;

  async start(): Promise<void> {
    this.connect();
  }

  stop(): void {
    this.stopped = true;
    if (this.pingTimer) clearInterval(this.pingTimer);
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    if (this.ws) {
      this.ws.terminate();
      this.ws = null;
    }
  }

  private connect(): void {
    if (this.stopped) return;

    this.ws = new WebSocket(CLOB_WS_URL, { perMessageDeflate: false });

    this.ws.on('open', () => {
      console.log('[books] WebSocket connected');
      this.lastMessage = Date.now();

      if (this.subscribedTokens.size > 0) {
        this.sendSubscribe([...this.subscribedTokens]);
      }

      this.pingTimer = setInterval(() => {
        if (this.ws?.readyState === WebSocket.OPEN) {
          this.ws.send('PING');
        }
        if (Date.now() - this.lastMessage > 25_000) {
          console.log('[books] Stale connection, reconnecting');
          this.ws?.terminate();
        }
      }, 10_000);
    });

    this.ws.on('message', (data) => {
      this.lastMessage = Date.now();
      const raw = data.toString();
      if (raw === 'PONG' || raw === '') return;
      this.onMessage(raw);
    });

    this.ws.on('close', () => {
      console.log('[books] WebSocket closed');
      if (this.pingTimer) clearInterval(this.pingTimer);
      if (!this.stopped) {
        this.reconnectTimer = setTimeout(() => this.connect(), 1000);
      }
    });

    this.ws.on('error', (e) => {
      console.error('[books] WebSocket error:', e.message);
    });
  }

  private onMessage(raw: string): void {
    try {
      const parsed = JSON.parse(raw);
      const messages = Array.isArray(parsed) ? parsed : [parsed];

      for (const m of messages) {
        const et = m.event_type;
        if (et === 'book') {
          this.updateBook(m);
        } else if (et === 'price_change') {
          this.updatePriceChange(m);
        } else if (et === 'best_bid_ask') {
          this.updateBestBidAsk(m);
        }
      }
    } catch (e) {
      // Ignore parse errors
    }
  }

  private updateBook(m: any): void {
    const token = m.asset_id;
    const slug = this.tokenToSlug.get(token);
    const side = this.tokenToSide.get(token);
    if (!slug || !side) return;

    const book = this.books.get(slug);
    if (!book) return;

    const state = side === 'up' ? book.up : book.down;
    state.bids = this.parseLevels(m.bids);
    state.asks = this.parseLevels(m.asks);
    state.lastUpdate = Date.now();
  }

  private updatePriceChange(m: any): void {
    for (const c of m.price_changes || []) {
      const token = c.asset_id;
      const slug = this.tokenToSlug.get(token);
      const side = this.tokenToSide.get(token);
      if (!slug || !side) continue;

      const book = this.books.get(slug);
      if (!book) continue;

      const state = side === 'up' ? book.up : book.down;
      const priceSide = c.side?.toLowerCase();
      const price = parseFloat(c.price);
      const size = parseFloat(c.size);

      if (priceSide === 'buy' || priceSide === 'bid') {
        this.updateLevel(state.bids, price, size, true);
      } else if (priceSide === 'sell' || priceSide === 'ask') {
        this.updateLevel(state.asks, price, size, false);
      }

      if (c.best_bid !== undefined) {
        const bestBid = parseFloat(c.best_bid);
        if (state.bids.length === 0 || state.bids[0].price !== bestBid) {
          // BBO hint; the full book update is authoritative
        }
      }
      if (c.best_ask !== undefined) {
        const bestAsk = parseFloat(c.best_ask);
        if (state.asks.length === 0 || state.asks[0].price !== bestAsk) {
          // BBO hint
        }
      }

      state.lastUpdate = Date.now();
    }
  }

  private updateBestBidAsk(m: any): void {
    const token = m.asset_id;
    const slug = this.tokenToSlug.get(token);
    const side = this.tokenToSide.get(token);
    if (!slug || !side) return;

    const book = this.books.get(slug);
    if (!book) return;

    const state = side === 'up' ? book.up : book.down;

    // BBO-only update when we have no full book
    if (state.bids.length === 0 && m.best_bid) {
      state.bids = [{ price: parseFloat(m.best_bid), size: 0 }];
    }
    if (state.asks.length === 0 && m.best_ask) {
      state.asks = [{ price: parseFloat(m.best_ask), size: 0 }];
    }
    state.lastUpdate = Date.now();
  }

  private parseLevels(levels: any[]): BookLevel[] {
    if (!levels) return [];
    return levels
      .map((l) => ({ price: parseFloat(l.price), size: parseFloat(l.size) }))
      .filter((l) => l.size > 0);
  }

  private updateLevel(levels: BookLevel[], price: number, size: number, isBid: boolean): void {
    const idx = levels.findIndex((l) => l.price === price);
    if (size <= 0) {
      if (idx >= 0) levels.splice(idx, 1);
    } else if (idx >= 0) {
      levels[idx].size = size;
    } else {
      levels.push({ price, size });
      levels.sort((a, b) => (isBid ? b.price - a.price : a.price - b.price));
    }
  }

  private sendSubscribe(tokens: string[]): void {
    if (this.ws?.readyState !== WebSocket.OPEN || tokens.length === 0) return;
    this.ws.send(
      JSON.stringify({
        assets_ids: tokens,
        type: 'market',
        custom_feature_enabled: true,
      })
    );
  }

  subscribeMarket(market: MarketInfo): void {
    const tokens = [market.upToken, market.downToken];
    const newTokens = tokens.filter((t) => !this.subscribedTokens.has(t));

    for (const t of tokens) {
      this.subscribedTokens.add(t);
      this.tokenToSlug.set(t, market.slug);
    }
    this.tokenToSlug.set(market.upToken, market.slug);
    this.tokenToSlug.set(market.downToken, market.slug);
    this.tokenToSide.set(market.upToken, 'up');
    this.tokenToSide.set(market.downToken, 'down');

    if (!this.books.has(market.slug)) {
      this.books.set(market.slug, {
        up: { token: market.upToken, bids: [], asks: [], lastUpdate: 0 },
        down: { token: market.downToken, bids: [], asks: [], lastUpdate: 0 },
      });
    }

    if (newTokens.length > 0 && this.ws?.readyState === WebSocket.OPEN) {
      this.sendSubscribe(newTokens);
    }
  }

  unsubscribeMarket(slug: string): void {
    const book = this.books.get(slug);
    if (!book) return;

    const tokens = [book.up.token, book.down.token];
    for (const t of tokens) {
      this.subscribedTokens.delete(t);
      this.tokenToSlug.delete(t);
      this.tokenToSide.delete(t);
    }
    this.books.delete(slug);

    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ assets_ids: tokens, operation: 'unsubscribe' }));
    }
  }

  getBook(slug: string): MarketBook | undefined {
    return this.books.get(slug);
  }

  getBestAsk(slug: string, side: 'up' | 'down'): number | undefined {
    const book = this.books.get(slug);
    if (!book) return undefined;
    const state = side === 'up' ? book.up : book.down;
    return state.asks[0]?.price;
  }

  getBestBid(slug: string, side: 'up' | 'down'): number | undefined {
    const book = this.books.get(slug);
    if (!book) return undefined;
    const state = side === 'up' ? book.up : book.down;
    return state.bids[0]?.price;
  }

  getSpread(slug: string, side: 'up' | 'down'): number | undefined {
    const bid = this.getBestBid(slug, side);
    const ask = this.getBestAsk(slug, side);
    if (bid === undefined || ask === undefined) return undefined;
    return ask - bid;
  }

  walkBook(slug: string, side: 'up' | 'down', maxPrice: number): { shares: number; avgPrice: number } {
    const book = this.books.get(slug);
    if (!book) return { shares: 0, avgPrice: 0 };

    const state = side === 'up' ? book.up : book.down;
    let shares = 0;
    let cost = 0;

    for (const level of state.asks) {
      if (level.price > maxPrice) break;
      shares += level.size;
      cost += level.price * level.size;
    }

    return { shares, avgPrice: shares > 0 ? cost / shares : 0 };
  }
}
