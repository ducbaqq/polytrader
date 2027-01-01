#!/usr/bin/env python3
"""Order executor for the BTC Shock Trader.

Handles real order placement using the polymarket-client SDK with POLY_1271
signature type (deposit wallet flow). Communicates with the TypeScript main
process via JSON over stdin/stdout.

Usage: Spawned by the TypeScript process; not run directly.
"""

import json
import os
import sys
import time
from decimal import Decimal

def now_ms() -> int:
    return int(time.time() * 1000)


def main() -> int:
    # Check required environment variables
    pk = os.environ.get("PM_PRIVATE_KEY")
    funder = os.environ.get("PM_FUNDER")

    if not pk or not funder:
        print(json.dumps({"error": "PM_PRIVATE_KEY and PM_FUNDER required"}), flush=True)
        return 1

    # Import the SDK only after env check
    try:
        from polymarket import SecureClient
    except ImportError:
        print(json.dumps({"error": "polymarket-client not installed: pip install polymarket-client"}), flush=True)
        return 1

    # Create client with deposit wallet flow (POLY_1271 signature)
    try:
        client = SecureClient.create(private_key=pk, wallet=funder)
    except Exception as e:
        print(json.dumps({"error": f"Failed to create client: {type(e).__name__}: {e}"}), flush=True)
        return 1

    print("READY", flush=True)

    # Process requests from stdin
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue

        try:
            req = json.loads(line)
        except json.JSONDecodeError as e:
            print(json.dumps({"error": f"Invalid JSON: {e}"}), flush=True)
            continue

        if req.get("type") == "shutdown":
            break

        req_id = req.get("id", "unknown")
        send_ms = now_ms()

        try:
            result = process_order(client, req)
            result["id"] = req_id
            result["sendMs"] = send_ms
            result["ackMs"] = now_ms()
        except Exception as e:
            result = {
                "id": req_id,
                "success": False,
                "error": f"{type(e).__name__}: {str(e)[:300]}",
                "sendMs": send_ms,
                "ackMs": now_ms(),
            }

        print(json.dumps(result), flush=True)

    return 0


def process_order(client, req: dict) -> dict:
    """Process a single order request."""
    token_id = req["tokenId"]
    price = req["price"]
    size = req["size"]
    order_type = req.get("orderType", "FOK")

    # Create and post the order
    # The SDK handles POLY_1271 signing automatically when created with the deposit wallet
    try:
        signed = client.create_limit_order(
            token_id=token_id,
            price=price,
            size=size,
            side="BUY",
        )

        if order_type == "FOK":
            resp = client.post_order(signed, order_type="FOK")
        else:
            resp = client.post_order(signed)

        # Parse response
        order_id = getattr(resp, "order_id", None) or getattr(resp, "id", None)
        status = getattr(resp, "status", None)

        if status in ("MATCHED", "matched", "filled"):
            # Get fill details
            filled_shares = float(getattr(resp, "size_matched", 0) or 0)
            filled_price = float(price)  # FOK fills at limit or better

            # Calculate fee: rate * p * (1 - p) * shares
            # Use 0.05 for BTC 5m, 0.01 for others (we don't know the market here, use worst case)
            p = filled_price
            fee_rate = 0.05
            fee = round(filled_shares * fee_rate * p * (1 - p), 5)

            return {
                "success": True,
                "orderId": str(order_id),
                "status": status,
                "filledShares": filled_shares,
                "filledPrice": filled_price,
                "fee": fee,
            }
        elif status in ("live", "LIVE", "open", "OPEN"):
            # Order resting (shouldn't happen with FOK)
            return {
                "success": False,
                "orderId": str(order_id),
                "status": status,
                "error": "Order resting (expected FOK)",
            }
        else:
            # No fill
            msg = getattr(resp, "message", None) or getattr(resp, "error", None) or ""
            return {
                "success": False,
                "orderId": str(order_id) if order_id else None,
                "status": status,
                "error": f"No fill: {status} - {msg}"[:200],
            }

    except Exception as e:
        error_msg = str(e).lower()

        # Known rejection reasons that aren't errors
        if any(x in error_msg for x in ("no match", "not enough liquidity", "no orders found")):
            return {
                "success": False,
                "status": "no_match",
                "error": str(e)[:200],
            }

        raise


if __name__ == "__main__":
    sys.exit(main())
