/**
 * BTC Shock Trader configuration.
 * All timing is in milliseconds unless noted.
 */

export interface ShockConfig {
  mode: 'PAPER' | 'LIVE';

  // Strategy parameters (from backtest report section 4)
  shockThreshold: number;     // 0.0008 = 8bps
  shockWindowMs: number;      // 500ms lookback
  cooldownMs: number;         // 15000ms between triggers
  minTauS: number;            // 15s minimum time to resolution
  maxTauS: number;            // 285s maximum time to resolution
  minAsk: number;             // 0.15 minimum pre-shock ask
  maxAsk: number;             // 0.85 maximum pre-shock ask
  maxSpread: number;          // 0.05 maximum spread
  maxSlippage: number;        // 0.06 limit price = ask + slippage

  // Trading parameters
  stakeUsd: number;           // Default $5 per trade
  maxConcurrentPositions: number;
  maxDailyLossUsd: number;
  maxTradesPerHour: number;

  // Markets
  enableBtc5m: boolean;
  enableXrp5m: boolean;
  coins: string[];            // ['btc'] or ['btc', 'xrp']

  // Fees (from docs/FEES.md)
  feeRateBtc5m: number;       // 0.05
  feeRateOther: number;       // 0.01

  // Telemetry
  telegramEnabled: boolean;
  dailyReportHour: number;    // UTC hour for daily report
}

export const DEFAULT_CONFIG: ShockConfig = {
  mode: 'PAPER',
  shockThreshold: 0.0008,
  shockWindowMs: 500,
  cooldownMs: 15000,
  minTauS: 15,
  maxTauS: 285,
  minAsk: 0.15,
  maxAsk: 0.85,
  maxSpread: 0.05,
  maxSlippage: 0.06,
  stakeUsd: 5,
  maxConcurrentPositions: 5,
  maxDailyLossUsd: 50,
  maxTradesPerHour: 20,
  enableBtc5m: true,
  enableXrp5m: false,
  coins: ['btc'],
  feeRateBtc5m: 0.05,
  feeRateOther: 0.01,
  telegramEnabled: false,
  dailyReportHour: 0,
};

export function loadConfig(): ShockConfig {
  const env = process.env;
  const mode = (env.MODE || 'PAPER').toUpperCase() as 'PAPER' | 'LIVE';

  if (mode === 'LIVE') {
    if (!env.PM_PRIVATE_KEY) throw new Error('LIVE mode requires PM_PRIVATE_KEY');
    if (!env.PM_FUNDER) throw new Error('LIVE mode requires PM_FUNDER');
    if (env.LIVE_CONFIRM !== 'I_UNDERSTAND_REAL_MONEY') {
      throw new Error('LIVE mode requires LIVE_CONFIRM=I_UNDERSTAND_REAL_MONEY');
    }
  }

  const coins: string[] = [];
  if (env.ENABLE_BTC_5M !== 'false') coins.push('btc');
  if (env.ENABLE_XRP_5M === 'true') coins.push('xrp');

  return {
    ...DEFAULT_CONFIG,
    mode,
    shockThreshold: parseFloat(env.SHOCK_THRESHOLD || '0.0008'),
    shockWindowMs: parseInt(env.SHOCK_WINDOW_MS || '500'),
    cooldownMs: parseInt(env.COOLDOWN_MS || '15000'),
    minTauS: parseInt(env.MIN_TAU_S || '15'),
    maxTauS: parseInt(env.MAX_TAU_S || '285'),
    minAsk: parseFloat(env.MIN_ASK || '0.15'),
    maxAsk: parseFloat(env.MAX_ASK || '0.85'),
    maxSpread: parseFloat(env.MAX_SPREAD || '0.05'),
    maxSlippage: parseFloat(env.MAX_SLIPPAGE || '0.06'),
    stakeUsd: parseFloat(env.STAKE_USD || '5'),
    maxConcurrentPositions: parseInt(env.MAX_CONCURRENT_POSITIONS || '5'),
    maxDailyLossUsd: parseFloat(env.MAX_DAILY_LOSS_USD || '50'),
    maxTradesPerHour: parseInt(env.MAX_TRADES_PER_HOUR || '20'),
    enableBtc5m: env.ENABLE_BTC_5M !== 'false',
    enableXrp5m: env.ENABLE_XRP_5M === 'true',
    coins,
    telegramEnabled: !!env.TELEGRAM_BOT_TOKEN && !!env.TELEGRAM_CHAT_ID,
    dailyReportHour: parseInt(env.DAILY_REPORT_HOUR || '0'),
  };
}

export const BINANCE_FUT_WS = 'wss://fstream.binance.com/ws/btcusdt@trade';
export const CLOB_WS_URL = 'wss://ws-subscriptions-clob.polymarket.com/ws/market';
export const CLOB_REST_URL = 'https://clob.polymarket.com';
export const GAMMA_URL = 'https://gamma-api.polymarket.com';
