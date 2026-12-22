"""Offline unit tests for free-tier market intelligence parsers."""

from app.market_data.intelligence import parse_google_news_rss, _parse_num


def test_parse_google_news_rss_extracts_clean_items():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>Infosys wins $500M deal - Moneycontrol</title>
        <link>https://www.moneycontrol.com/news/infosys</link>
        <pubDate>Tue, 22 Dec 2026 09:30:00 GMT</pubDate>
        <source url="https://www.moneycontrol.com">Moneycontrol</source>
      </item>
      <item>
        <title>Invalid javascript link</title>
        <link>javascript:alert(1)</link>
        <pubDate>Tue, 22 Dec 2026 09:30:00 GMT</pubDate>
      </item>
    </channel></rss>"""
    items = parse_google_news_rss(xml, limit=10)
    assert len(items) == 1
    assert items[0]["title"] == "Infosys wins $500M deal"
    assert items[0]["publisher"] == "Moneycontrol"
    assert items[0]["url"].startswith("https://")
    assert items[0]["published_at"] is not None


def test_parse_google_news_rss_handles_malformed_xml():
    assert parse_google_news_rss("<broken") == []


def test_parse_num_handles_commas_and_blank():
    assert _parse_num("12,345.67") == 12345.67
    assert _parse_num("-1,000.50") == -1000.5
    assert _parse_num("") is None
    assert _parse_num(None) is None
