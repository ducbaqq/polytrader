/**
 * Tests for fee calculations.
 *
 * Fee formula: shares * rate * p * (1 - p), rounded to 5 decimals
 * BTC 5m/15m: rate = 0.05
 * Other coins: rate = 0.01
 *
 * Run: npx ts-node src/shock/fees.test.ts
 */

interface FeeTestCase {
  name: string;
  shares: number;
  price: number;
  rate: number;
  expectedFee: number;
}

function calculateFee(shares: number, price: number, rate: number): number {
  return Math.round(shares * rate * price * (1 - price) * 100000) / 100000;
}

const testCases: FeeTestCase[] = [
  // BTC 5m examples (rate = 0.05)
  {
    name: 'BTC 5m: 10 shares at 0.50 (max fee point)',
    shares: 10,
    price: 0.50,
    rate: 0.05,
    expectedFee: 0.125, // 10 * 0.05 * 0.5 * 0.5 = 0.125
  },
  {
    name: 'BTC 5m: 10 shares at 0.30',
    shares: 10,
    price: 0.30,
    rate: 0.05,
    expectedFee: 0.105, // 10 * 0.05 * 0.3 * 0.7 = 0.105
  },
  {
    name: 'BTC 5m: 10 shares at 0.70',
    shares: 10,
    price: 0.70,
    rate: 0.05,
    expectedFee: 0.105, // symmetric with 0.30
  },
  {
    name: 'BTC 5m: 10 shares at 0.90 (favorite)',
    shares: 10,
    price: 0.90,
    rate: 0.05,
    expectedFee: 0.045, // 10 * 0.05 * 0.9 * 0.1 = 0.045
  },
  {
    name: 'BTC 5m: 10 shares at 0.10 (longshot)',
    shares: 10,
    price: 0.10,
    rate: 0.05,
    expectedFee: 0.045, // symmetric with 0.90
  },
  {
    name: 'BTC 5m: 5 shares at 0.32 (minimum order)',
    shares: 5,
    price: 0.32,
    rate: 0.05,
    expectedFee: 0.0544, // 5 * 0.05 * 0.32 * 0.68 = 0.0544
  },

  // XRP/other examples (rate = 0.01)
  {
    name: 'XRP 5m: 10 shares at 0.50',
    shares: 10,
    price: 0.50,
    rate: 0.01,
    expectedFee: 0.025, // 10 * 0.01 * 0.5 * 0.5 = 0.025
  },
  {
    name: 'XRP 5m: 10 shares at 0.30',
    shares: 10,
    price: 0.30,
    rate: 0.01,
    expectedFee: 0.021, // 10 * 0.01 * 0.3 * 0.7 = 0.021
  },
  {
    name: 'XRP 5m: 10 shares at 0.90',
    shares: 10,
    price: 0.90,
    rate: 0.01,
    expectedFee: 0.009, // 10 * 0.01 * 0.9 * 0.1 = 0.009
  },

  // Edge cases
  {
    name: 'Zero shares (should be zero fee)',
    shares: 0,
    price: 0.50,
    rate: 0.05,
    expectedFee: 0,
  },
  {
    name: 'Price at 0 (zero fee)',
    shares: 10,
    price: 0,
    rate: 0.05,
    expectedFee: 0,
  },
  {
    name: 'Price at 1 (zero fee)',
    shares: 10,
    price: 1,
    rate: 0.05,
    expectedFee: 0,
  },

  // Fee as percentage of cost
  {
    name: 'BTC 5m: fee as % of cost at 0.50',
    shares: 100,
    price: 0.50,
    rate: 0.05,
    // Cost = 100 * 0.50 = 50, Fee = 1.25, Percent = 2.5%
    expectedFee: 1.25,
  },
  {
    name: 'BTC 5m: fee as % of cost at 0.90',
    shares: 100,
    price: 0.90,
    rate: 0.05,
    // Cost = 100 * 0.90 = 90, Fee = 0.45, Percent = 0.5%
    expectedFee: 0.45,
  },
];

function runTests(): void {
  let passed = 0;
  let failed = 0;

  for (const tc of testCases) {
    const calculated = calculateFee(tc.shares, tc.price, tc.rate);
    const tolerance = 0.00001; // 5 decimal places

    if (Math.abs(calculated - tc.expectedFee) < tolerance) {
      console.log(`✓ ${tc.name}: ${calculated}`);
      passed++;
    } else {
      console.log(`✗ ${tc.name}`);
      console.log(`  Expected: ${tc.expectedFee}, got: ${calculated}`);
      failed++;
    }
  }

  // Print fee table for documentation
  console.log('\n--- Fee Table (10 shares) ---');
  console.log('Price | BTC 5m (5%) | Other (1%)');
  console.log('------|-------------|------------');
  for (const p of [0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90]) {
    const btcFee = calculateFee(10, p, 0.05);
    const otherFee = calculateFee(10, p, 0.01);
    console.log(`${p.toFixed(2)}  | $${btcFee.toFixed(4).padStart(7)}   | $${otherFee.toFixed(4).padStart(6)}`);
  }

  console.log(`\nResults: ${passed} passed, ${failed} failed`);
  process.exit(failed > 0 ? 1 : 0);
}

// Run tests
runTests();
