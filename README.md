# Telegram News Alert Bot

RSS 피드 → **minimax M3** 요약 + 긴급도 분류 → 텔레그램 자동 발송.

**완전 무료, 서버 0개, GitHub Actions만으로 작동.**

## 구조

```
네이버 RSS (15분마다) 
   ↓
[minimax M3] 2~3줄 요약 + 긴급도 분류 (high/medium/low)
   ↓
🔴 / ⚪ / 💤 이모지로 텔레그램 메시지
```

## 셋업 (5분)

1. **GitHub repo Fork/Clone** (또는 이 repo 사용)
2. **Settings → Secrets and variables → Actions** 에서 4개 등록:
   - `TELEGRAM_BOT_TOKEN` — BotFather에서 받은 토큰
   - `TELEGRAM_CHAT_ID` — 본인 chat_id
   - `MINIMAX_API_KEY` — minimax API 키
   - `FEED_URL` — RSS URL (기본값: 네이버 IT/과학)
3. Actions 탭 → **Run workflow** (수동 1회 테스트)
4. 15분마다 자동 실행

## 비용
- GitHub Actions: public repo 무제한 무료
- minimax API: ~0원 (월 1,000건 이내)
- 텔레그램: 무료
- **합계: 0원/월**

## 부업 판매용
- `alert.py` 단일 파일로 추출 가능
- README + 셋업 가이드 포함 → Gumroad/카페 판매
- 시크릿만 본인 것으로 교체하면 됨