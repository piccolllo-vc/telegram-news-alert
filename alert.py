#!/usr/bin/env python3
"""
Telegram News Alert Bot — 주식/코인 전문
- 다중 RSS feed (코인 + 주식)
- 영어 → 한국어 AI 요약
- urgent keyword 감지 → urgency 강화
"""
import os
import sys
import json
import time
import hashlib
import requests
import feedparser
from pathlib import Path
from datetime import datetime

# ====== Secrets ======
TELEGRAM_BOT_TOKEN = ***"TELEGRAM_BOT_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
MINIMAX_API_KEY = ***"MINIMAX_API_KEY"]
# 콤마 구분으로 여러 feed 지원
FEED_URL = os.environ.get("FEED_URL", "https://cointelegraph.com/rss,https://www.coindesk.com/arc/outboundfeeds/rss/,https://feeds.finance.yahoo.com/rss/2.0/headline?s=BTC-USD&region=US&lang=en-US")

SEEN_FILE = Path("/tmp/seen_news.json")

URGENCY_EMOJI = {"high": "🔴", "medium": "⚪", "low": "💤"}

# urgent 키워드 (코인/주식 시장 특화)
HIGH_KEYWORDS = [
    "surge", "plunge", "crash", "rally", "soar", "tumble", "jump", "spike",
    "all-time high", "ath", "record high", "record low", "halt", "halted",
    "circuit breaker", "circuit", "bankruptcy", "liquidation", "etf approval",
    "sec ", "fed ", "fomc", "rate cut", "rate hike", "emergency",
    "급등", "폭락", "사상최고", "서킷브레이커", "긴급", "신고가"
]

def load_seen():
    if SEEN_FILE.exists():
        try:
            return set(json.loads(SEEN_FILE.read_text()))
        except Exception:
            return set()
    return set()

def save_seen(seen):
    SEEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    # 최근 300개만 유지
    if len(seen) > 300:
        seen = set(list(seen)[-300:])
    SEEN_FILE.write_text(json.dumps(list(seen)))

def url_hash(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]

def is_high_urgency(title: str, summary: str) -> bool:
    """키워드 기반 urgent 1차 분류"""
    text = f"{title} {summary}".lower()
    return any(kw in text for kw in HIGH_KEYWORDS)

# ====== minimax M3 ======
def summarize_with_minimax(title: str, link: str) -> dict:
    prompt = (
        f"다음 주식/코인 뉴스를 한국어로 2~3문장 요약하고, 긴급도를 high/medium/low 중 하나로 평가해줘.\n\n"
        f"제목: {title}\n"
        f"링크: {link}\n\n"
        f"판단 기준:\n"
        f"- high: 시장 급변 (급등/폭락 5%+, 주요 정책, ETF 승인, 거래 정지)\n"
        f"- medium: 의미 있는 이슈 (실적, 신제품, M&A)\n"
        f"- low: 일반 정보, 분석, 전망\n\n"
        f"응답은 JSON만:\n"
        f'{{"summary": "<한국어 요약>", "urgency": "<high|medium|low>"}}'
    )
    resp = requests.post(
        "https://api.minimax.io/anthropic/v1/messages",
        headers={
            "x-api-key": MINIMAX_API_KEY,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        },
        json={
            "model": "MiniMax-M3",
            "max_tokens": 600,
            "messages": [{"role": "user", "content": prompt}]
        },
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    text = data["content"][0]["text"].strip()
    if text.startswith("```"):
        text = text.split("```", 2)[1]
        if text.startswith("json"):
            text = text[4:]
        text = text.strip().rstrip("`").strip()
    try:
        result = json.loads(text)
        # keyword 기반 override (high 후보는 한 단계 올림)
        if result.get("urgency") != "high" and is_high_urgency(title, result.get("summary", "")):
            result["urgency"] = "high"
        return result
    except Exception:
        # 폴백: 키워드 기반 분류
        return {
            "summary": text[:300] if text else "(요약 실패)",
            "urgency": "high" if is_high_urgency(title, "") else "medium"
        }

# ====== 텔레그램 ======
def send_telegram(title: str, summary: str, urgency: str, link: str, source: str) -> bool:
    emoji = URGENCY_EMOJI.get(urgency, "⚪")
    text = (
        f"{emoji} <b>[{urgency.upper()}] {title}</b>\n\n"
        f"{summary}\n\n"
        f"🔗 <a href=\"{link}\">원문</a> · 📰 {source}"
    )
    resp = requests.post(
        f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
        json={
            "chat_id": TELEGRAM_CHAT_ID,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        },
        timeout=20,
    )
    if resp.status_code != 200:
        print(f"[telegram] failed {resp.status_code}: {resp.text[:200]}", file=sys.stderr)
        return False
    return True

# ====== RSS fetch (다중 feed) ======
def fetch_all_feeds() -> list:
    feeds = [u.strip() for u in FEED_URL.split(",") if u.strip()]
    all_entries = []
    for feed_url in feeds:
        try:
            feed = feedparser.parse(feed_url)
            source = feed.feed.get("title", feed_url.split("/")[2])[:30]
            for entry in feed.entries[:8]:  # feed당 최대 8개
                all_entries.append({
                    "title": getattr(entry, "title", "(제목 없음)"),
                    "link": entry.link,
                    "source": source
                })
            print(f"  [{source}] {len(feed.entries[:8])} entries", file=sys.stderr)
        except Exception as e:
            print(f"  [ERROR] {feed_url}: {e}", file=sys.stderr)
    return all_entries

# ====== 메인 ======
def main():
    print(f"[{datetime.now().isoformat()}] Fetching feeds")
    entries = fetch_all_feeds()
    if not entries:
        print("No entries", file=sys.stderr)
        return

    seen = load_seen()
    new_items = []
    for entry in entries:
        h = url_hash(entry["link"])
        if h in seen:
            continue
        seen.add(h)
        new_items.append(entry)

    print(f"Total: {len(entries)}, New: {len(new_items)}")

    for entry in new_items:
        try:
            result = summarize_with_minimax(entry["title"], entry["link"])
        except Exception as e:
            print(f"[minimax] error: {e}", file=sys.stderr)
            result = {"summary": "(요약 실패)", "urgency": "low"}
        ok = send_telegram(entry["title"], result.get("summary", ""), result.get("urgency", "medium"), entry["link"], entry["source"])
        print(f"  → {result.get('urgency', '?')} {entry['title'][:50]}... sent={ok}")

    save_seen(seen)

if __name__ == "__main__":
    main()