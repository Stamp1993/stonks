from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

import feedparser
import requests
from bs4 import BeautifulSoup


GOOGLE_NEWS_RSS = "https://news.google.com/rss/search"
DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    )
}


@dataclass(slots=True)
class NewsArticle:
    company: str
    requested_day: str
    title: str
    publisher: str
    published_at: str | None
    url: str
    summary: str
    source: str = "google_news_rss"


class CompanyNewsTool:
    def __init__(
        self,
        cache_dir: Path | None = None,
        session: requests.Session | None = None,
    ) -> None:
        project_root = Path(__file__).resolve().parents[1]
        self.cache_dir = cache_dir or project_root / "data" / "cache" / "news"
        self.feed_cache_dir = self.cache_dir / "feeds"
        self.article_cache_dir = self.cache_dir / "articles"
        self.feed_cache_dir.mkdir(parents=True, exist_ok=True)
        self.article_cache_dir.mkdir(parents=True, exist_ok=True)
        self.session = session or requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)

    def get_news(
        self,
        company: str,
        day_str: str,
        *,
        limit: int = 10,
        include_article_text: bool = True,
        refresh: bool = False,
    ) -> list[NewsArticle]:
        target_day = self._parse_day(day_str)
        entries = self._load_feed(company, target_day, refresh=refresh)
        articles: list[NewsArticle] = []

        for entry in entries:
            published_at = self._extract_published_at(entry)
            if published_at and published_at.date() != target_day:
                continue

            link = entry.get("link", "")
            resolved_url = self._resolve_url(link, refresh=refresh) if link else ""
            summary = ""

            if include_article_text and resolved_url:
                summary = self._extract_article_summary(resolved_url, refresh=refresh)

            if not summary:
                summary = self._fallback_summary(entry)

            articles.append(
                NewsArticle(
                    company=company,
                    requested_day=target_day.isoformat(),
                    title=entry.get("title", "").strip(),
                    publisher=self._extract_publisher(entry),
                    published_at=published_at.isoformat() if published_at else None,
                    url=resolved_url or link,
                    summary=summary,
                )
            )

            if len(articles) >= limit:
                break

        return articles

    def _load_feed(
        self,
        company: str,
        target_day: datetime.date,
        *,
        refresh: bool,
    ) -> list[dict[str, Any]]:
        query = self._build_query(company, target_day)
        cache_path = self.feed_cache_dir / f"{self._safe_filename(query)}.xml"

        if cache_path.exists() and not refresh:
            feed_text = cache_path.read_text(encoding="utf-8")
        else:
            response = self.session.get(
                GOOGLE_NEWS_RSS,
                params={
                    "q": query,
                    "hl": "en-US",
                    "gl": "US",
                    "ceid": "US:en",
                },
                timeout=30,
            )
            response.raise_for_status()
            feed_text = response.text
            cache_path.write_text(feed_text, encoding="utf-8")

        parsed = feedparser.parse(feed_text)
        return list(parsed.entries)

    @staticmethod
    def _build_query(company: str, target_day: datetime.date) -> str:
        next_day = target_day + timedelta(days=1)
        return (
            f'"{company}" '
            f"after:{target_day.isoformat()} before:{next_day.isoformat()}"
        )

    @staticmethod
    def _extract_published_at(entry: dict[str, Any]) -> datetime | None:
        value = entry.get("published") or entry.get("updated")
        if not value:
            return None
        try:
            return parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _extract_publisher(entry: dict[str, Any]) -> str:
        source = entry.get("source")
        if isinstance(source, dict):
            return str(source.get("title", "")).strip()
        return ""

    def _resolve_url(self, url: str, *, refresh: bool) -> str:
        cache_path = self.article_cache_dir / f"{self._safe_filename(url)}.url"
        if cache_path.exists() and not refresh:
            return cache_path.read_text(encoding="utf-8").strip()

        try:
            response = self.session.get(url, timeout=30, allow_redirects=True)
            response.raise_for_status()
            resolved = response.url
        except requests.RequestException:
            resolved = url

        cache_path.write_text(resolved, encoding="utf-8")
        return resolved

    def _extract_article_summary(self, url: str, *, refresh: bool) -> str:
        cache_path = self.article_cache_dir / f"{self._safe_filename(url)}.json"

        if cache_path.exists() and not refresh:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            return str(cached.get("summary", ""))

        summary = ""
        try:
            response = self.session.get(url, timeout=30, allow_redirects=True)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")
            summary = self._extract_summary_from_html(soup)
        except requests.RequestException:
            summary = ""

        cache_path.write_text(json.dumps({"summary": summary}, indent=2), encoding="utf-8")
        return summary

    @staticmethod
    def _extract_summary_from_html(soup: BeautifulSoup) -> str:
        meta_description = soup.find("meta", attrs={"name": "description"})
        if meta_description and meta_description.get("content"):
            return str(meta_description["content"]).strip()

        og_description = soup.find("meta", attrs={"property": "og:description"})
        if og_description and og_description.get("content"):
            return str(og_description["content"]).strip()

        paragraphs = []
        for paragraph in soup.find_all("p"):
            text = paragraph.get_text(" ", strip=True)
            if len(text) >= 80:
                paragraphs.append(text)
            if len(" ".join(paragraphs)) >= 400:
                break

        return " ".join(paragraphs)[:500].strip()

    @staticmethod
    def _fallback_summary(entry: dict[str, Any]) -> str:
        if entry.get("summary"):
            soup = BeautifulSoup(entry["summary"], "html.parser")
            return soup.get_text(" ", strip=True)
        return ""

    @staticmethod
    def _parse_day(value: str) -> datetime.date:
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError("Date must be in YYYY-MM-DD format.") from exc

    @staticmethod
    def _safe_filename(value: str) -> str:
        digest = hashlib.sha1(value.encode("utf-8")).hexdigest()[:10]
        cleaned = quote_plus(value)[:80]
        return f"{cleaned}_{digest}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Fetch company news for a specific day from open RSS sources."
    )
    parser.add_argument("company", help="Company name, e.g. Apple or Microsoft")
    parser.add_argument("date", help="Calendar day in YYYY-MM-DD format")
    parser.add_argument("--limit", type=int, default=10, help="Maximum number of articles")
    parser.add_argument(
        "--skip-article-text",
        action="store_true",
        help="Only use feed metadata and do not fetch article pages.",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Ignore local cache and re-fetch the RSS feed and article pages.",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    tool = CompanyNewsTool()

    try:
        news = tool.get_news(
            args.company,
            args.date,
            limit=args.limit,
            include_article_text=not args.skip_article_text,
            refresh=args.refresh,
        )
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, indent=2))
        return 1

    print(json.dumps([asdict(article) for article in news], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
