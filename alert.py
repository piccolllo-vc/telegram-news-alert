#!/usr/bin/env python3
"""
Telegram News Alert Bot
- RSS 피드 fetch
- 새 기사만 (dedup by URL hash)
- minimax M3로 요약 + 긴급도 분류
- 텔레그램으로 전송 (🔴 high / ⚪ medium / 💤 low)
"""
import os
import sys
import json
import hashlib
import requests
import feedparser
from pathlib import Path
from datetime import datetime, timezone, timedelta

# ====== Secrets (GitHub Actions secrets에서 주입) ======
TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
MINIMAX_API_KEY = os.environ["MINIMAX_API_KEY"]
FEED_URL = os.environ.get("FEED_URL", "https://news.naver.com/main/rss/section.nhn?sectionId=105")

# ====== Dedup cache (GitHub Actions cache 또는 artifact 활용 가능. 일단 메모리) ======
SEEN_FILE = Path("/tmp/seen_news.json")

def load_seen():
    if SEEN_FILE.exists():
        try:
            return set(json.loads(SEEN_FILE.read_text()))
        except Exception:
            return set()
    return set()

def save_seen(seen):
    SEEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    SEEN_FILE.write_text(json.dumps(list(seen)))

def url_hash(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]

# ====== minimax M3 (Anthropic-compatible) ======
def summarize_with_minimax(title: str, link: str) -> dict:
    """summary + urgency 반환. urgency: high / medium / low"""
    prompt = (
        f"다음 한국어 뉴스를 2~3문장으로 요약하고, 긴급도를 high/medium/low 중 하나로 평가해줘.\n\n"
        f"제목: {title}\n"
        f"링크: {link}\n\n"
        f"응답은 JSON만:\n"
        f'{{"summary": "<요약>", "urgency": "<high|medium|low>"}}'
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
    # JSON만 추출 (코드펜스 제거)
    if text.startswith("```"):
        text = text.split("```", 2)[1]
        if text.startswith("json"):
            text = text[4:]
        text = text.strip().rstrip("`").strip()
    try:
        return json.loads(text)
    except Exception:
        # 폴백: 텍스트 그대로 요약 처리
        return {"summary": text[:300], "urgency": "medium"}

# ====== 텔레그램 send ======
URGENCY_EMOJI = {"high": "🔴", "medium": "⚪", "low": "💤"}

def send_telegram(title: str, summary: str, urgency: str, link: str) -> bool:
    emoji = URGENCY_EMOJI.get(urgency, "⚪")
    text = (
        f"{emoji} <b>[{urgency.upper()}] {title}</b>\n\n"
        f"{summary}\n\n"
        f"🔗 <a href=\"{link}\">원문 보기</a>"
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

# ====== 메인 ======
def main():
    print(f"[{datetime.now().isoformat()}] Fetching {FEED_URL}")
    feed = feedparser.parse(FEED_URL)
    if not feed.entries:
        print("No entries found", file=sys.stderr)
        return

    seen = load_seen()
    new_items = []
    for entry in feed.entries[:10]:  # 최근 10개만 (API 비용 절감)
        h = url_hash(entry.link)
        if h in seen:
            continue
        seen.add(h)
        new_items.append(entry)

    print(f"New items: {len(new_items)}")

    for entry in new_items:
        title = getattr(entry, "title", "(제목 없음)")
        link = entry.link
        try:
            result = summarize_with_minimax(title, link)
        except Exception as e:
            print(f"[minimax] error: {e}", file=sys.stderr)
            result = {"summary": "(요약 실패)", "urgency": "low"}
        ok = send_telegram(title, result.get("summary", ""), result.get("urgency", "medium"), link)
        print(f"  → {result.get('urgency', '?')} {title[:50]}... sent={ok}")

    save_seen(seen)

if __name__ == "__main__":
    main()