/**
 * Tests for trading filters (tau, ask, spread).
 *
 * Run: npx ts-node src/shock/filters.test.ts
 */

import { DEFAULT_CONFIG } from './config';

interface MarketSnapshot {
  tauS: number;
  ask: number;
  bid: number;
}

interface FilterTestCase {
  name: string;
  market: MarketSnapshot;
  expectPass: boolean;
  failReason?: string;
}

function checkFilters(market: MarketSnapshot): { pass: boolean; reason?: string } {
  const config = DEFAULT_CONFIG;

  // Check tau
  if (market.tauS < config.minTauS) {
    return { pass: false, reason: `tau ${market.tauS}s < min ${config.minTauS}s` };
  }
  if (market.tauS > config.maxTauS) {
    return { pass: false, reason: `tau ${market.tauS}s > max ${config.maxTauS}s` };
  }

  // Check ask
  if (market.ask < config.minAsk) {
    return { pass: false, reason: `ask ${market.ask} < min ${config.minAsk}` };
  }
  if (market.ask > config.maxAsk) {
    return { pass: false, reason: `ask ${market.ask} > max ${config.maxAsk}` };
  }

  // Check spread
  const spread = market.ask - market.bid;
  if (spread > config.maxSpread) {
    return { pass: false, reason: `spread ${spread.toFixed(3)} > max ${config.maxSpread}` };
  }

  return { pass: true };
}

const testCases: FilterTestCase[] = [
  // Valid cases
  {
    name: 'Valid market in middle of ranges',
    market: { tauS: 150, ask: 0.50, bid: 0.48 },
    expectPass: true,
  },
  {
    name: 'Valid market at minimum tau',
    market: { tauS: 15, ask: 0.50, bid: 0.48 },
    expectPass: true,
  },
  {
    name: 'Valid market at maximum tau',
    market: { tauS: 285, ask: 0.50, bid: 0.48 },
    expectPass: true,
  },
  {
    name: 'Valid market at minimum ask',
    market: { tauS: 100, ask: 0.15, bid: 0.13 },
    expectPass: true,
  },
  {
    name: 'Valid market at maximum ask',
    market: { tauS: 100, ask: 0.85, bid: 0.83 },
    expectPass: true,
  },
  {
    name: 'Valid market at maximum spread',
    market: { tauS: 100, ask: 0.54, bid: 0.50 },  // spread 0.04, just under max 0.05
    expectPass: true,
  },

  // Invalid cases - tau
  {
    name: 'Reject: tau too low (14s)',
    market: { tauS: 14, ask: 0.50, bid: 0.48 },
    expectPass: false,
    failReason: 'tau',
  },
  {
    name: 'Reject: tau too high (286s)',
    market: { tauS: 286, ask: 0.50, bid: 0.48 },
    expectPass: false,
    failReason: 'tau',
  },
  {
    name: 'Reject: tau at 5s (too close to resolution)',
    market: { tauS: 5, ask: 0.50, bid: 0.48 },
    expectPass: false,
    failReason: 'tau',
  },

  // Invalid cases - ask
  {
    name: 'Reject: ask too low (0.10)',
    market: { tauS: 100, ask: 0.10, bid: 0.08 },
    expectPass: false,
    failReason: 'ask',
  },
  {
    name: 'Reject: ask too high (0.90)',
    market: { tauS: 100, ask: 0.90, bid: 0.88 },
    expectPass: false,
    failReason: 'ask',
  },
  {
    name: 'Reject: extreme longshot (ask 0.05)',
    market: { tauS: 100, ask: 0.05, bid: 0.03 },
    expectPass: false,
    failReason: 'ask',
  },
  {
    name: 'Reject: extreme favorite (ask 0.95)',
    market: { tauS: 100, ask: 0.95, bid: 0.93 },
    expectPass: false,
    failReason: 'ask',
  },

  // Invalid cases - spread
  {
    name: 'Reject: spread too wide (0.06)',
    market: { tauS: 100, ask: 0.53, bid: 0.47 },
    expectPass: false,
    failReason: 'spread',
  },
  {
    name: 'Reject: very wide spread (0.10)',
    market: { tauS: 100, ask: 0.55, bid: 0.45 },
    expectPass: false,
    failReason: 'spread',
  },

  // Edge cases
  {
    name: 'Valid: tight spread (0.01)',
    market: { tauS: 100, ask: 0.51, bid: 0.50 },
    expectPass: true,
  },
  {
    name: 'Valid: zero spread',
    market: { tauS: 100, ask: 0.50, bid: 0.50 },
    expectPass: true,
  },
];

function runTests(): void {
  let passed = 0;
  let failed = 0;

  for (const tc of testCases) {
    const result = checkFilters(tc.market);

    const testPassed = result.pass === tc.expectPass;
    const reasonMatches = !tc.failReason || (result.reason?.includes(tc.failReason) ?? false);

    if (testPassed && (tc.expectPass || reasonMatches)) {
      console.log(`✓ ${tc.name}`);
      passed++;
    } else {
      console.log(`✗ ${tc.name}`);
      console.log(`  Expected pass: ${tc.expectPass}, got: ${result.pass}`);
      if (tc.failReason) {
        console.log(`  Expected reason to contain: ${tc.failReason}, got: ${result.reason}`);
      }
      failed++;
    }
  }

  console.log(`\nResults: ${passed} passed, ${failed} failed`);
  process.exit(failed > 0 ? 1 : 0);
}

// Run tests
runTests();
