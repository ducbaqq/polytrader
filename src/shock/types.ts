/**
 * Type definitions for the BTC Shock Trader.
 */

export interface BinanceTrade {
  eventMs: number;    // E: Event time
  tradeMs: number;    // T: Trade time
  price: number;      // p: Price
  qty: number;        // q: Quantity
  isBuyerMaker: boolean;  // m: Is buyer the maker
}

export interface PricePoint {
  ms: number;
  price: number;
}

export interface MarketInfo {
  slug: string;               // e.g., 'btc-updown-5m-1798838400'
  conditionId: string;
  upToken: string;
  downToken: string;
  windowStartMs: number;
  windowEndMs: number;
  coin: string;
  feeRate: number;
}

export interface BookLevel {
  price: number;
  size: number;
}

export interface BookState {
  token: string;
  bids: BookLevel[];
  asks: BookLevel[];
  lastUpdate: number;
}

export interface MarketBook {
  up: BookState;
  down: BookState;
}

export interface ShockSignal {
  triggerMs: number;            // When the shock was detected
  binanceEventMs: number;       // Binance event timestamp
  direction: 1 | -1;            // 1 = positive (Up), -1 = negative (Down)
  priceMove: number;            // Actual price change ratio
  priceNow: number;
  priceThen: number;
}

export interface TradeOpportunity {
  signal: ShockSignal;
  market: MarketInfo;
  token: 'Up' | 'Down';
  tokenId: string;
  preShockAsk: number;
  preShockBid: number;
  spread: number;
  tauS: number;                 // Time to resolution in seconds
  limitPrice: number;
  shares: number;
}

export interface PaperFill {
  opportunity: TradeOpportunity;
  fillPrice: number;
  fillShares: number;
  fillMs: number;
  latencyMs: number;            // Time from signal to simulated fill
  fee: number;
}

export interface LiveOrder {
  opportunity: TradeOpportunity;
  orderId: string;
  sendMs: number;
  ackMs: number;
  status: 'pending' | 'filled' | 'rejected' | 'expired';
  fillPrice?: number;
  fillShares?: number;
  fee?: number;
  error?: string;
}

export interface Position {
  market: MarketInfo;
  token: 'Up' | 'Down';
  shares: number;
  entryPrice: number;
  entryFee: number;
  entryMs: number;
  resolved?: boolean;
  outcome?: 'Up' | 'Down';
  pnl?: number;
}

export interface LatencyMetrics {
  binanceEventToRecv: number[];   // Event time vs receive time
  decisionTime: number[];         // Time to process shock
  orderSendTime: number[];        // Time to send order
  orderAckTime: number[];         // Time to receive ack
}

export interface DailyStats {
  date: string;
  signals: number;
  opportunities: number;
  trades: number;
  wins: number;
  losses: number;
  pnlUsd: number;
  feesUsd: number;
  latencyMetrics: LatencyMetrics;
}
