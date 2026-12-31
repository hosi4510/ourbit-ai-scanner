"""Manual read-only OURBIT credential and account connectivity check."""
from __future__ import annotations

import argparse
import json

from ourbit_readonly_api import OurbitReadOnlyClient


def shape(value):
    if isinstance(value, dict):
        return {"type": "object", "keys": sorted(str(k) for k in value.keys())[:30]}
    if isinstance(value, list):
        return {"type": "array", "items": len(value)}
    return {"type": type(value).__name__}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbol", default="BTC_USDT")
    args = parser.parse_args()
    client = OurbitReadOnlyClient()
    results = {
        "account_assets": shape(client.account_assets()),
        "usdt_asset": shape(client.usdt_asset()),
        "risk_limits": shape(client.risk_limits()),
        "leverage": shape(client.leverage(args.symbol)),
    }
    # Never print balances, API credentials, positions, or order details to CI logs.
    print(json.dumps({"status": "READ_ONLY_API_OK", "symbol": args.symbol,
                      "response_shapes": results}, sort_keys=True))


if __name__ == "__main__":
    main()
