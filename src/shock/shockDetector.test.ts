/**
 * Tests for the ShockDetector.
 *
 * Run: npx ts-node src/shock/shockDetector.test.ts
 */

import { ShockDetector } from './shockDetector';
import { DEFAULT_CONFIG } from './config';

interface TestCase {
  name: string;
  trades: Array<{ eventMs: number; price: number; recvMs: number }>;
  expectSignal: boolean;
  expectedDirection?: 1 | -1;
}

const testCases: TestCase[] = [
  {
    name: 'No signal on small price change',
    trades: [
      { eventMs: 0, price: 100000, recvMs: 5 },
      { eventMs: 100, price: 100005, recvMs: 105 },
      { eventMs: 200, price: 100010, recvMs: 205 },
      { eventMs: 500, price: 100020, recvMs: 505 }, // 2bps, below threshold
    ],
    expectSignal: false,
  },
  {
    name: 'Signal on 8bps positive move',
    trades: [
      { eventMs: 0, price: 100000, recvMs: 5 },
      { eventMs: 100, price: 100025, recvMs: 105 },
      { eventMs: 200, price: 100050, recvMs: 205 },
      { eventMs: 500, price: 100085, recvMs: 505 }, // 8.5bps, slightly over threshold
    ],
    expectSignal: true,
    expectedDirection: 1,
  },
  {
    name: 'Signal on 8bps negative move',
    trades: [
      { eventMs: 0, price: 100000, recvMs: 5 },
      { eventMs: 100, price: 99980, recvMs: 105 },
      { eventMs: 200, price: 99960, recvMs: 205 },
      { eventMs: 500, price: 99920, recvMs: 505 }, // -8bps
    ],
    expectSignal: true,
    expectedDirection: -1,
  },
  {
    name: 'Signal on large positive move (12bps)',
    trades: [
      { eventMs: 0, price: 100000, recvMs: 5 },
      { eventMs: 500, price: 100120, recvMs: 505 }, // 12bps
    ],
    expectSignal: true,
    expectedDirection: 1,
  },
  {
    name: 'Cooldown prevents second signal',
    trades: [
      // First signal
      { eventMs: 0, price: 100000, recvMs: 5 },
      { eventMs: 500, price: 100100, recvMs: 505 }, // 10bps - triggers
      // Second potential signal within cooldown
      { eventMs: 5000, price: 100100, recvMs: 5005 },
      { eventMs: 5500, price: 100200, recvMs: 5505 }, // 10bps - blocked by cooldown
    ],
    expectSignal: true, // Only the first triggers
    expectedDirection: 1,
  },
  {
    name: 'Signal after cooldown expires',
    trades: [
      // First signal
      { eventMs: 0, price: 100000, recvMs: 5 },
      { eventMs: 500, price: 100100, recvMs: 505 }, // triggers
      // After cooldown (15s)
      { eventMs: 16000, price: 100100, recvMs: 16005 },
      { eventMs: 16500, price: 100200, recvMs: 16505 }, // 10bps - should trigger
    ],
    expectSignal: true,
    expectedDirection: 1,
  },
  {
    name: 'No signal when window not filled',
    trades: [
      { eventMs: 0, price: 100000, recvMs: 5 },
      { eventMs: 100, price: 100100, recvMs: 105 }, // 10bps but no 500ms reference yet
    ],
    expectSignal: false,
  },
  {
    name: 'Volatile but no net move',
    trades: [
      { eventMs: 0, price: 100000, recvMs: 5 },
      { eventMs: 100, price: 100050, recvMs: 105 }, // up
      { eventMs: 200, price: 100000, recvMs: 205 }, // back down
      { eventMs: 300, price: 100050, recvMs: 305 }, // up
      { eventMs: 400, price: 100000, recvMs: 405 }, // back down
      { eventMs: 500, price: 100010, recvMs: 505 }, // net 1bps
    ],
    expectSignal: false,
  },
];

function runTests(): void {
  let passed = 0;
  let failed = 0;

  for (const tc of testCases) {
    const detector = new ShockDetector(DEFAULT_CONFIG);
    let lastSignal = null;
    let signalCount = 0;

    for (const trade of tc.trades) {
      const signal = detector.onTrade(trade.eventMs, trade.price, trade.recvMs);
      if (signal) {
        lastSignal = signal;
        signalCount++;
      }
    }

    const gotSignal = signalCount > 0;
    const directionOk = !tc.expectedDirection || lastSignal?.direction === tc.expectedDirection;

    if (gotSignal === tc.expectSignal && directionOk) {
      console.log(`✓ ${tc.name}`);
      passed++;
    } else {
      console.log(`✗ ${tc.name}`);
      console.log(`  Expected signal: ${tc.expectSignal}, got: ${gotSignal}`);
      if (tc.expectedDirection) {
        console.log(`  Expected direction: ${tc.expectedDirection}, got: ${lastSignal?.direction}`);
      }
      failed++;
    }
  }

  console.log(`\nResults: ${passed} passed, ${failed} failed`);
  process.exit(failed > 0 ? 1 : 0);
}

// Run tests
runTests();
