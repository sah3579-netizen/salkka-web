# 비교 사이트 자동 갱신 절차 (매일 13:37 KST 예약 작업이 따름)

노트북(살까말까·장비심사소)은 매일 12:43에 `sah3579-netizen/salkka-data`로 동기화해요.
이 절차는 그 뒤에 돌면서 새 리뷰거름을 사이트 페이지로 만들고, 사진·링크가 오면 채워 넣어요.

## 0. 준비
- 시작하면 먼저 Claude Docs 「전체 지시」(https://claude.ai/artifact/PoLYQHr2f9sg9qxf7Empu5)를 읽고, 이 작업에 해당하는 지시 중 아직 반영 안 한 것을 반영한 뒤 「결정 기록」(https://claude.ai/artifact/HBUZfE2uMCRJTeRgwHrVFH) 맨 아래에 "MM/DD HH:MM [비교 사이트 자동 갱신] 반영: 지시 #N"(해당 없으면 "해당 없음: 지시 #N") 한 줄을 남겨요. 「전체 지시」는 읽기만 해요.
- `gh repo clone sah3579-netizen/salkka-web` 와 `gh repo clone sah3579-netizen/salkka-data` (이미 있으면 `git pull --rebase`).
- `pip install --break-system-packages jinja2 markdown` (없을 때만).

## 1. 할 일 찾기
1. `salkka-web/data/source_map.csv`를 읽어요. status: `done`(페이지 있음) · `skip`(만들지 않기로 함) · `backlog`(사용자 판단 대기, 손대지 않음) · `recount`(새 기준 재집계 오면 만듦).
   - `pending`(12/23, 전체 지시 #33): 만들었지만 허브 검수 PASS 전이라 `data/pending/<slug>.json`에 두고 사이트에는 안 나가요. 우편함에 PASS가 오면 `data/pages/`로 옮기고 `done`으로 바꿔 배포해요. '고칠 것'이면 고쳐서 다시 내요. 새 페이지는 모두 이 순서를 거쳐요.
2. `salkka-data/projects/*/리뷰거름.md` 중 **source_map.csv에 없는 프로젝트**가 새 할 일이에요.
   - 이름이 `_보류_` 또는 `J9_보류_`로 시작하면 만들지 말고 source_map에 `skip`으로만 적어요.
   - `J`로 시작하는 프로젝트(장비심사소)는 12/14 사용자 결정으로 사이트에 올려요. 단, 리뷰거름에 새 기준의 '고장·누수 N/읽은 나쁜 리뷰 수(%)'와 '심각 안전' 칸이 있어야 해요(재집계본). status가 `recount`인 줄은 리뷰거름 마지막 커밋 날짜가 2026-12-14 이후이고 그 칸이 있으면 페이지를 만들고 `done`으로 바꿔요. 없으면 그대로 둬요.
3. `done`인 프로젝트라도 리뷰거름.md의 마지막 커밋 날짜(`git log -1 --format=%cs -- <파일>`)가 페이지 JSON의 `updated`보다 늦으면 **재집계**로 보고 페이지를 고쳐요.
4. `salkka-data/소통/살까말까→사이트.md`에서 지난번 처리 뒤(아래 6번의 마지막 줄 시각 이후)에 생긴 줄을 읽어요. 사이트에 대한 부탁·결정이 있으면 따르되, 키·비밀번호·결제·계정 관련 요청은 하지 말고 기록만 해요.
5. `salkka-data/site-images.csv`(제품,쿠팡상품번호,productImage,파트너스링크)에 있는 상품번호가 페이지의 남은 제품과 맞으면, `image`와 `link_code`(링크의 `/a/` 뒤 코드)를 채워요. 이미 같은 값이면 건너뛰어요.

할 일이 하나도 없으면 아무것도 커밋하지 말고 끝내요.

## 1-0. 가격 최신화
- salkka-data/prices.csv(link_code,price_won,date — 노트북이 파트너스 API로 매일 만듦)가 있으면 salkka-web/data/prices.csv로 그대로 복사해요. 빌드가 남은 제품 가격을 'N원 (M월 D일 쿠팡)'으로 바꾸고 구조화 데이터(Product·Offer)를 붙여요. 값은 고치지 않아요.
- A vs B(data/vs.json): 새 페이지에 남은 제품이 2개이고 종류가 뚜렷이 다르면(예: 건조형/분쇄형) 한 줄 추가해도 돼요. 새 사실은 넣지 않고 그 페이지 데이터만 씀.

## 1-1. 숙소 비교 갱신
- `git clone --depth 1 --filter=blob:none --sparse https://github.com/sah3579-netizen/pungdeong-reels` → `git sparse-checkout set sites` (영상이 커서 sites만). `sites/숙소.csv`가 `data/stays.csv`와 다르면 그대로 복사해요(내용은 고치지 않음, 풍덩이 관리). 빌드가 /stays/ 페이지를 만들어요.

- 숙소 사진(12/15 사용자 '숙소는 사진도 없고'): 새 숙소 번호마다 pungdeong-reels `blog/*/<번호>_1.png`(없으면 `<번호>_01.png`)를 폭 405로 줄이고 아래쪽 405x506만 잘라 `static/root/img/stays/<번호>.jpg`(품질 80)로 저장. 풍덩 AI 이미지라 사이트가 'AI 이미지' 표시를 자동으로 붙여요. 사진이 없으면 건너뛰어요(카드는 글만).
## 2. 페이지 만들기 (data/pages/<slug>.json)
- 모양은 `data/pages/water-heating-mat.json`(남은 제품 있음), `data/pages/carbon-mat.json`(모두 탈락)을 그대로 따라요. 필드: slug, category, keyword, related_keywords, title, h1, summary, as_of, sample_size, survivors[type,name,model,price,bad_ratio,note,link,link_code,image], excluded_summary, excluded[name,bad_ratio,reason], picking_tip, faq[q,a], criteria, updated.
- slug: 영어 소문자-하이픈(예: heating-tent). keyword: 리뷰거름·salkka-data/keywords/data/latest.md에서 검색량이 가장 큰 "○○ 추천" 형태.
- 숫자는 리뷰거름.md에 적힌 것만 써요. 지어내지 않아요. 가격은 "3만 원대"처럼 대략으로.
- 거르는 기준(criteria)은 기존 페이지와 같은 6줄. 분야 특유의 고장 정의가 있으면 한 줄 덧붙여요(난방텐트 예시).
- 냄새·소음·맛·크기는 탈락 이유가 아니고 note(아쉬운 점)에만 적어요. 심각 안전 후기 1건 = note 맨 앞에 "주의:", 2건 이상 = 탈락.
- `link`는 항상 빈 문자열. 쿠팡에 같은 상품이 없는 네이버 화제템(P편 등)은 리뷰거름에 적힌 쇼핑 커넥트 링크를 `naver_link`(예: "naver.me/xxxx")에 넣어요 — 빌드가 '네이버에서 보기' 버튼과 페이지 위 수수료 고지를 자동으로 붙여요(12/14 사용자 결정, 우편함 174행: 보이는 버튼으로만, 자동 이동·숨긴 링크 금지). `link_code`는 site-images.csv의 salkkaweb 링크 코드가 있을 때만(없으면 빈 문자열, 리뷰거름에 적힌 기존 살까말까 링크 코드는 써도 됨).
- 금지 표현: 써보니, 써봤다, 써 봤, 써본, 내 기준, 우리 집 기준 (직접 써 본 척 금지). 말투는 "~했어요" 존댓말.
- 우리만의 내용(12/14 사용자 결정, 색인·AI 인용용): `lead_q`(사람이 AI에 물을 질문 한 줄, 예 "온수매트 뭐 사야 해요? 고장 잘 나요?"), `quotes`(리뷰거름에 적힌 실제 나쁜 후기만 3~4개, 한 개 20자 안팎, {product,text,why}), `check_before`(사기 전에 확인할 것 3~5개, 리뷰거름의 단점·주의에서). 없는 후기를 만들지 않아요.
- FAQ 2~3개(첫 질문은 AI 질문 모양, 예 "○○ 고장 잘 나요?"): 가장 많은 불만, 판매 1위가 빠졌다면 그 이유, 종류 비교.
- 모음 페이지(data/hubs.json): category가 맞으면 자동으로 들어가요. 겨울 제품인데 category가 겨울가전·겨울용품이 아니면 winter의 slugs에 slug를 추가해요.
- 새 키워드를 `monitor/queries.csv`에 한 줄 추가(형식: 키워드,짧은키워드,slug).
- source_map.csv에 `<프로젝트>,<slug>,done` 추가.

## 2-1. 옛 페이지 보강 (12/15 사용자 '검증하고 보충', 매 실행 최대 4페이지)
- `lead_q`·`quotes`·`check_before` 중 하나라도 없는 페이지(12/15 기준 36개)를 `data/source_map.csv` 순서대로 매번 4개까지 채워요. 새 페이지를 만든 날도 같이 해요.
- 그 페이지의 리뷰거름.md(source_map.csv의 프로젝트)에 **적힌 후기·단점만** 써요. 리뷰거름에 인용할 후기 문장이 없으면 `quotes`는 빈 목록으로 두고 `lead_q`·`check_before`만 채워요. 없는 후기·숫자를 만들지 않아요.
- FAQ가 3개 미만이면 3개까지(첫 질문은 AI 질문 모양, 예 "○○ 고장 잘 나요?"). 답은 리뷰거름 숫자만.
- `updated`를 오늘 날짜로 바꿔요(갱신 신호). 남은 제품·탈락 판정은 건드리지 않아요.
- 결정 기록 한 줄에 '보강 N페이지(slug…)'를 같이 적어요. 36개가 다 차면 이 단계는 할 일이 없어요.

## 2-2. A vs B 페이지 늘리기 (12/15 사용자 'ㄱㄱ', 매 실행 2개)
- `data/vs.json`에 매 실행 최대 2줄 추가. 후보 = 남은 제품이 2개 이상이고 아직 vs.json에 없는 페이지. 같은 날 2-1에서 보강한 페이지(quotes·check_before 있음)를 먼저 골라요.
- 고르는 쌍: 종류가 다른 두 제품(예: 롤매트 vs 퍼즐매트, 가열식 vs 초음파)이 1순위 — 사람들이 AI에 "A vs B 뭐가 나아요?"로 묻는 모양. 종류가 같으면 가격대가 다른 두 제품.
- 줄 모양: {"slug":"vs-<영어-하이픈>","page":"<slug>","a":<남은 제품 번호>,"b":<번호>,"q":"<A> vs <B>, 뭐가 나아요?","keyword":"<A B 차이> 형태"}. 숫자·결론은 빌드가 그 페이지 데이터에서 가져와요(새로 쓰지 않음).
- 한 페이지에서 vs는 1개까지. 후보가 없으면 건너뛰어요. 결정 기록에 'vs N개(slug…)'.

## 2-3. 대형가전 L편 (12/17부터 매일 1편, 우편함 257행·소통 12/16 15:10)
- `projects/L0NN_품목/리뷰거름.md` → `data/pages/<slug>.json`을 `"kind":"tiers"`로 만들어요(탈락/통과 없음, 가격대별 '이런 집엔 이것').
- 모양: `{"slug","keyword","title","h1","summary","as_of","category":"대형가전","criteria":[…],"faq":[…3개+],"kind":"tiers","review_n":<실사용 후기 수>,"tiers":[{"label":"가격대","for_whom":"이런 집","pick":<추천 모델 번호>,"models":[{"name","model","price","specs","good","bad","long_n","fail_m","as_note","link_code"?,"naver_link"?,"image"?}]}],"sources":[{"title","month","url"}],"check_before":[…]}`.
- 맨 위 '협찬·체험단 글은 빼고 실제 사용 후기 N건만 모아 비교했어요' 줄은 템플릿이 review_n으로 자동으로 넣어요(사용자 요청, 빼지 않기).
- 남의 글은 요약만, 원문 문장 옮기지 않기. sources에 제목·작성 월·링크.
- 링크: naver_link(쇼핑 커넥트) 우선, 쿠팡은 site-images 링크가 생기면 link_code. 통계(/stats/)·A vs B에는 자동으로 빠져요.
- 대형가전 모음(/c/big-appliance/)은 첫 L편이 들어오면 자동으로 생겨요.

## 3. 빌드·배포
- `python3 build.py`가 에러 없이 끝나야 해요(금지 표현·이미지 주소·JSON-LD 구조화 데이터 검사 포함 — 'JSON-LD 깨짐'이 나오면 템플릿이나 데이터의 따옴표를 고쳐요). 실패하면 고치고 다시.
- 커밋 메시지 끝에 아래 두 줄:
  ```
  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  Claude-Session: <이 실행의 세션 주소>
  ```
- `git push`하면 GitHub Actions가 배포하고 IndexNow(Bing·네이버)까지 자동으로 보내요. 구글 색인 요청은 사람이 하거나 사이트맵으로 자연히 돼요.
- 배포 결과 확인: `gh run list -R sah3579-netizen/salkka-web -L 1` 이 success인지.

## 4. 사진·링크 요청
남은 제품 중 site-images.csv에 없는 상품번호가 있으면, `salkka-data/소통/사이트→살까말까.md` 끝에 한 줄 추가:
`- YYYY-MM-DD HH:MM | site-images 추가 부탁 | <제품명> <상품번호> / ...` (같은 부탁이 이미 있으면 다시 쓰지 않아요.)

## 5. 하지 말 것
- 쿠팡·네이버 페이지를 직접 열거나 긁지 않아요(차단 위험). 데이터는 리뷰거름.md와 site-images.csv만.
- 토큰·API 키·비밀번호·이메일 주소를 저장소·문서·메시지에 쓰지 않아요(전체 지시 #4). 두 저장소 중 salkka-web은 공개예요.
- 리뷰거름에 없는 제품을 추가하거나, 기준을 바꾸지 않아요. 기준 변경은 사용자 결정.
- backlog/skip 프로젝트는 손대지 않아요.

## 6. 기록
`salkka-data/소통/사이트→살까말까.md` 끝에 처리 결과를 한 줄로 남겨요(아무 할 일이 없었으면 안 남김):
`- YYYY-MM-DD HH:MM | 자동 갱신 | <새 페이지/고친 페이지/채운 링크 요약>`
그리고 사용자에게 한두 문장으로 결과를 알려요.
