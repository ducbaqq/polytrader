/**
 * Shock Detector: monitors Binance BTCUSDT trades for sharp price moves.
 *
 * Trigger condition: |price(t) / price(t - 500ms) - 1| >= 0.0008 (8 bps)
 * After trigger: 15s cooldown before the next trigger.
 */

import { PricePoint, ShockSignal } from './types';
import { ShockConfig } from './config';

export class ShockDetector {
  private prices: PricePoint[] = [];
  private lastTriggerMs = -Infinity; // -Infinity so first trigger is not blocked

  constructor(private config: ShockConfig) {}

  /**
   * Process a new trade. Returns a ShockSignal if a shock is detected.
   */
  onTrade(eventMs: number, price: number, recvMs: number): ShockSignal | null {
    const now = recvMs;

    this.prices.push({ ms: eventMs, price });

    const cutoff = eventMs - this.config.shockWindowMs;
    while (this.prices.length > 1 && this.prices[0].ms < cutoff - 100) {
      this.prices.shift();
    }

    if (now < this.lastTriggerMs + this.config.cooldownMs) {
      return null;
    }

    const windowStart = eventMs - this.config.shockWindowMs;
    let refPoint: PricePoint | null = null;
    for (const p of this.prices) {
      if (p.ms <= windowStart) {
        refPoint = p;
      } else {
        break;
      }
    }

    if (!refPoint) {
      return null;
    }

    const priceMove = price / refPoint.price - 1;

    if (Math.abs(priceMove) >= this.config.shockThreshold) {
      this.lastTriggerMs = now;
      return {
        triggerMs: now,
        binanceEventMs: eventMs,
        direction: priceMove > 0 ? 1 : -1,
        priceMove,
        priceNow: price,
        priceThen: refPoint.price,
      };
    }

    return null;
  }

  reset(): void {
    this.prices = [];
    this.lastTriggerMs = -Infinity;
  }

  getPriceCount(): number {
    return this.prices.length;
  }
}
