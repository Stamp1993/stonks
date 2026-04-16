from __future__ import annotations

import argparse
import csv
import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import requests


STOOQ_HISTORY_URL = "https://stooq.com/q/d/l/"
DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    )
}


@dataclass(slots=True)
class DailyMarketData:
    symbol: str
    source_symbol: str
    trading_day: str
    open: float
    high: float
    low: float
    close: float
    volume: int
    source: str = "stooq"


class MarketDataTool:
    def __init__(
        self,
        cache_dir: Path | None = None,
        session: requests.Session | None = None,
    ) -> None:
        project_root = Path(__file__).resolve().parents[1]
        self.cache_dir = cache_dir or project_root / "data" / "cache" / "market_data"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.session = session or requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)

    def get_market_data(
        self,
        symbol: str,
        trading_day: str,
        *,
        refresh: bool = False,
    ) -> DailyMarketData | None:
        target_day = self._parse_day(trading_day)
        source_symbol = self._normalize_symbol(symbol)
        rows = self._load_history(source_symbol, refresh=refresh)

        for row in rows:
            if row["Date"] != target_day.isoformat():
                continue

            return DailyMarketData(
                symbol=symbol.upper(),
                source_symbol=source_symbol,
                trading_day=row["Date"],
                open=float(row["Open"]),
                high=float(row["High"]),
                low=float(row["Low"]),
                close=float(row["Close"]),
                volume=int(float(row["Volume"])),
            )

        return None

    def _load_history(self, source_symbol: str, *, refresh: bool) -> list[dict[str, str]]:
        cache_path = self.cache_dir / f"{self._safe_filename(source_symbol)}.csv"

        if cache_path.exists() and not refresh:
            payload = cache_path.read_text(encoding="utf-8")
        else:
            response = self.session.get(
                STOOQ_HISTORY_URL,
                params={"s": source_symbol, "i": "d"},
                timeout=30,
            )
            response.raise_for_status()
            payload = response.text.strip()
            if "No data" in payload or "Warning" in payload:
                raise ValueError(f"Stooq returned no history for '{source_symbol}'.")
            cache_path.write_text(payload, encoding="utf-8")

        reader = csv.DictReader(payload.splitlines())
        rows = [
            row
            for row in reader
            if row.get("Date")
            and row.get("Open") not in {None, "", "0"}
            and row.get("Close") not in {None, "", "0"}
        ]
        if not rows:
            raise ValueError(f"No parsable price rows found for '{source_symbol}'.")
        return rows

    @staticmethod
    def _normalize_symbol(symbol: str) -> str:
        normalized = symbol.strip().lower()
        if "." in normalized:
            return normalized
        return f"{normalized}.us"

    @staticmethod
    def _parse_day(value: str) -> date:
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError("Date must be in YYYY-MM-DD format.") from exc

    @staticmethod
    def _safe_filename(value: str) -> str:
        digest = hashlib.sha1(value.encode("utf-8")).hexdigest()[:10]
        cleaned = value.replace("/", "_").replace("\\", "_").replace(".", "_")
        return f"{cleaned}_{digest}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Fetch open-market daily OHLCV data for a symbol and date."
    )
    parser.add_argument("symbol", help="Ticker symbol, e.g. AAPL or BMW.DE")
    parser.add_argument("date", help="Trading day in YYYY-MM-DD format")
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Ignore the local cache and re-download the history file.",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    tool = MarketDataTool()

    try:
        result = tool.get_market_data(args.symbol, args.date, refresh=args.refresh)
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, indent=2))
        return 1

    if result is None:
        print(
            json.dumps(
                {
                    "symbol": args.symbol.upper(),
                    "trading_day": args.date,
                    "data": None,
                    "message": "No market data found for that day.",
                },
                indent=2,
            )
        )
        return 0

    print(json.dumps(asdict(result), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
