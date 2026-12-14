# salkka-web

살까말까 비교 사이트(1번 사업)와 AI 노출 모니터(2번 사업 v0)를 담은 저장소예요.
사이트 주소: https://salkkamalkka.kr/ (옛 주소 https://sah3579-netizen.github.io/salkka-web/ 는 자동으로 넘어감)

## 일하는 순서
1. **키워드 고르기**: 피클 키워드 CSV(`gajeon-clips/keywords/`)에서 검색량·경쟁·추이로 고름
2. **제품 고르기**: 살까말까 리뷰거름(`salkka-data/projects/*/리뷰거름.md`)이 있으면 재사용, 없으면 새로 조사
   - 탈락: 품목별 탈락 사유 2건 이상 또는 나쁜 리뷰 비율 3% 초과 (`/method/` 페이지 표)
3. **페이지 데이터**: `data/pages/<slug>.json` 하나 추가 → main에 올리면 자동 배포
4. **AI 노출 확인**: 매주 월요일 09:17 모니터가 ChatGPT·제미나이에 물어보고 `monitor/results/`에 기록

## 페이지 데이터 (`data/pages/*.json`)
| 키 | 뜻 |
|---|---|
| `keyword`, `related_keywords` | 노리는 검색어 |
| `summary` | 결론 2~3문장 (AI가 그대로 인용하기 좋게, 제품명·가격대·비율 포함) |
| `as_of`, `sample_size`, `criteria` | 기준일, 본 제품 수, 거른 기준 |
| `survivors[]` | 남은 제품: type, name, model, price, bad_ratio, note, link(쿠팡 파트너스 링크) |
| `excluded[]` | 뺀 제품: name, bad_ratio, reason |
| `picking_tip` | "고르는 기준 (구매자 평가로 보면)" 한 줄 |
| `faq[]` | 질문·답 (FAQPage 구조화 데이터로도 들어감) |

`build.py`가 금지 표현(써보니·써봤다·내 기준 등), 빠진 항목, 쿠팡이 아닌 링크를 막아요.

## 규칙
- [광고] 표기 + 쿠팡 파트너스 문구는 모든 비교 페이지 맨 위에 자동으로 들어가요.
- 직접 써 보지 않아요. 구매자 평가·스펙으로만 써요.
- 쿠팡 파트너스 링크는 **이 사이트를 파트너스 '사이트 관리'에 등록한 뒤에** 넣어요.
- API 키는 저장소에 쓰지 않아요. GitHub → Settings → Secrets and variables → Actions:
  - Secrets: `OPENAI_API_KEY`, `GEMINI_API_KEY`
  - Variables(선택): `OPENAI_MODEL`, `GEMINI_MODEL` (기본값은 `monitor/config.json`)
- 모니터는 네이버 검색 결과를 수집하지 않아요(약관). ChatGPT·제미나이 공식 API만 써요.

## 로컬 실행
```
pip install jinja2
python build.py                          # _site/ 생성
python monitor/ai_monitor.py --dry-run   # API 없이 모니터 점검
```
