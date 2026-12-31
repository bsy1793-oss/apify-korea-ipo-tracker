# 테스트·실측 결과 — Korea IPO Tracker (2026-12-31 KST)

환경: 이 작업 컨테이너, Python 3.12.16, `requests 2.34.2` (lxml 없음 — 파서는 표준 라이브러리 `html.parser`만 사용), Apify SDK 미설치 → Apify SDK 경로(`src/main.py`)는 로컬에서 실행하지 못했고, 동일한 파싱 로직을 `src/local_run.py`로 검증했습니다. `Dockerfile`은 공식 `apify/actor-python:3.13` 베이스 + `python -m src.main` 규격입니다.

---

## 1. 타깃 소스 실측 (2026-12-31)

| 후보 | 확인 결과 | 채택 |
| --- | --- | --- |
| **38.co.kr IPO/공모 섹션** | robots.txt `User-agent: *` / `Disallow:`(빈 값 = 전부 허용). HTTP 200, EUC-KR HTML, 로그인·캡차 없음. TLS가 구형 DH 키라 curl 신규 OpenSSL 기본값으로는 실패 → `DEFAULT:@SECLEVEL=1`로 접속 확인. | ✅ 채택 |
| dart.fss.or.kr (공시 원문) | 이 환경에서 연결 타임아웃(12초) — DART OpenAPI는 인증키 필요 | ✖ |
| kind.krx.co.kr / www.krx.co.kr | Akamai 403 Access Denied | ✖ |
| finance.naver.com | robots `Disallow: /` | ✖ |
| finance.daum.net | robots: 일반 UA `Disallow: /` | ✖ |
| KOSIS (국가통계) | SSO 리다이렉트·세션 의존, 표 ID 조회 실패 → 안정성 낮음 | ✖ |
| CRIS(임상), academyinfo, KIPRIS | robots `Disallow: /` | ✖ |

### 캡처한 페이지 (tests/fixtures, `capture_meta.json`)

| 파일 | URL | HTTP | 바이트 |
| --- | --- | --- | --- |
| schedule_p1.html | `https://www.38.co.kr/html/fund/?o=k` | 200 | 74,857 |
| bookbuilding_schedule_p1.html | `.../html/fund/?o=r` | 200 | 67,576 |
| bookbuilding_results_p1.html | `.../html/fund/?o=r1` | 200 | 69,832 |
| new_listings_p1.html | `.../html/fund/?o=nw` | 200 | 78,741 |
| pipeline_approved_p1.html | `.../html/ipo/ipo.htm?key=1` | 200 | 66,195 |
| pipeline_requested_p1.html | `.../html/ipo/ipo.htm?key=2` | 200 | 76,401 |
| rights_offerings_p1.html | `.../html/ipo/listed_plan.php` | 200 | 51,727 |
| detail_2366.html | `.../html/fund/?o=v&no=2366&l=&page=1` (제이앤티지, 공모 예정) | 200 | 266,273 |
| detail_2341.html | `.../html/fund/?o=v&no=2341&l=&page=1` (제논, 신규상장) | 200 | 260,425 |
| detail_fund2_1846.html | `.../html/fund2/index.htm?o=v&no=1846&l=&page=1` (실권/일반공모 디티앤씨알오) | 200 | 48,214 |

추가 확인: `?o=k&page=2~4`도 200(과거 일정 30여 행/페이지), `?o=nw&page=2` 200(과거 신규상장 20행), `?o=r1&page=2`는 빈 표(결과는 1페이지), `ipo.htm?key=1&page=2`는 빈 표(승인 12행으로 끝), `?o=k&page=3` 끝 행 2025.12.11.

---

## 2. 단위·통합 테스트 (오프라인, 캡처 페이지 재생)

```
$ python3 -m unittest discover -s tests
...........................................  (43 tests)
----------------------------------------------------------------------
Ran 43 tests in 0.288s — OK
```

커버 범위:
- 스칼라 파서(정수·비율 `:'1'`·퍼센트·가격범위·날짜범위 연말 넘김·MM/DD 연도 추론)
- 표 파서(닫히지 않은 `colgroup`/`tr` 등 깨진 HTML에서도 행 분리, 헤더 앞 빈 행 처리)
- `schedule` 30행: 예정 9 / 마감 21, 바이다(2027-02-02~02-03, 7,000~9,000, NH투자증권, ipoId 2367), 제논(8,000 확정, 경쟁률 123.88:1), 제이앤티지(주간사 2곳), 우리투자스팩1호(콜론 없는 145.33)
- `bookbuilding` 병합 29행(결과 20, 예정 9): 제논(확정 8,000 < 밴드 9,700~12,200 → `below_band`, 기관경쟁률 65.52), 엠디에스코리아(11,500 = 밴드 상단, 879.92:1, 의무보유 1.07%), 데스틴파워(6,000, 217.02, 1.85%), 결과 전용 행 이에스티(예측일 2026-10-14, 630.1, 0.24%)
- `new_listings` 20행: 제논(상장 2026-12-24, 공모 8,000 → 시초 25,300(+216.25%) → 첫날종가 22,850(+185.62%) → 현재 50,100(+526.25%)), 바로팜(`-` 값 null 처리), 유캐스트(-59.79%)
- `pipeline`: 승인 12행(소노인터내셔널 `(유가)`→KOSPI 힌트 분리, 청구일 `06/26`→2026-06-26 추론, 매출 2,093,051·순손익 -148,064백만), 청구 30행(제이더블유엠티 2026-12-22, 8,097 / -6,185)
- `rights_offerings` 8행: 디티앤씨알오(일반공모, 1차 1,427 → 확정 1,242, 발행가 대비 113.85, 경쟁률 0.96:1), 큐리언트(실권주, `실권없음` → 경쟁률 null·원문 보존)
- 상세 페이지 2종: 제이앤티지(코스닥 450550, 총공모 3,860,000주, 액면 500원, 공모금액 81,060백만, 수요예측 2027-01-04~08, 청약 2027-01-13~14, 인수단 2곳(대표주관 대신증권·공동주관 NH투자증권), 배정 우리사주 43,000주(1.1%)·기관 2,659,000~2,852,000주·일반 965,000~1,158,000주), 제논(신규상장, 확정 8,000, 기관경쟁률 65.52, 상장일 2026-12-24, 배정 100,000/1,220,000/440,000주)
- 오프라인 러너: 기본 `schedule` 9행(예정만), `onlyUpcoming=false` 30행, `maxItems=3` 3행, `includeDetails`에서 캡처된 제이앤티지만 `detail` 결합, `bookbuilding` 9/29행, `new_listings` 5행, `pipeline` 승인 12·청구 30·전체 42행, `rights_offerings` 8행, 잘못된 mode 예외

---

## 3. 라이브 실행 (실제 38.co.kr 요청, 2026-12-31 02:17~02:18 UTC)

`requestDelayMs` 기본 800ms, 총 약 15회 GET.

| 실행 | 입력 요약 | 결과 행 수 | 산출물 |
| --- | --- | --- | --- |
| 일정 + 상세 3건 | `schedule`, `maxPages=1`, `maxItems=5`, `includeDetails`, `maxDetails=3` | 5 (상세 3건 결합: 바이다·피지티·범한메카텍) | `sample_output.json` |
| 예정 일정만 | `schedule`, `maxPages=1`, `maxItems=20` | 9 (page 1 원본 30행 중 예정 9) | `samples/sample_schedule_upcoming.json` |
| 수요예측 병합 | `bookbuilding`, `maxPages=1`, `maxItems=12`, `onlyUpcoming=false` | 12 (원본 병합 29행) | `samples/sample_bookbuilding.json` |
| 신규상장 | `new_listings`, `maxPages=1`, `maxItems=10` | 10 (page 1 원본 20행) | `samples/sample_new_listings.json` |
| 승인 파이프라인 | `pipeline`, `pipelineScope=approved`, `maxPages=1`, `maxItems=15` | 12 (원본 12행) | `samples/sample_pipeline_approved.json` |
| 청구 파이프라인 | `pipeline`, `pipelineScope=requested`, `maxPages=1`, `maxItems=15` | 15 (원본 30행) | `samples/sample_pipeline_requested.json` |
| 실권/일반공모 | `rights_offerings`, `maxPages=1`, `maxItems=10` | 8 (원본 8행) | `samples/sample_rights_offerings.json` |

첫 라이브 실행 로그 발췌:
```
[korea-ipo] /html/fund/?o=k page 1: 30 rows (30 new)
[korea-ipo] summary: {"mode": "schedule", "today": "2026-12-31", "offline": false, "items": 5, "byRecordType": {"ipo_schedule": 5}}
```

라이브 결과에서 확인한 값(샘플): 바이다 → 코스닥 489620, 수요예측 2027-01-25~29, 청약 2027-02-02~03, 납입·환불 2027-02-05, 공모금액 15,400백만, 주간사 NH투자증권(단독 → 인수단 표 없음 = `syndicate: []`, 우리사주 배정은 원문 `주`만 있어 null 정규화). 피지티 → 코스닥 483490, 인수단 한국투자증권(대표주관)·유안타증권(인수회사).

---

## 4. 스키마·샘플 검증

```
$ python3 tests/validate_output.py --check-schemas
schema files OK (actor.json, input_schema.json, dataset_schema.json, output_schema.json)

$ python3 tests/validate_output.py sample_output.json samples/*.json
sample_output.json: 5 items -> OK
samples/sample_bookbuilding.json: 12 items -> OK
samples/sample_new_listings.json: 10 items -> OK
samples/sample_pipeline_approved.json: 12 items -> OK
samples/sample_pipeline_requested.json: 15 items -> OK
samples/sample_rights_offerings.json: 8 items -> OK
samples/sample_schedule_upcoming.json: 9 items -> OK
TOTAL 71 items validated, all valid
```

검증기(`tests/validate_output.py`)는 `.actor/dataset_schema.json`의 `fields`(JSON Schema Draft-07 부분집합: type/union-null/enum/required/properties/items)로 모든 행을 검사합니다. 예상 밖 필드·누락 필수 필드·타입 불일치를 모두 잡아냈으며(초기 `ipoId` 누락을 이 검증으로 발견해 스키마에 추가), 최종 71행 오류 0건.

### 2026-12-31 빌드 #2 수정 — dataset schema Draft-07 전환

Apify Console 빌드 #2(`de5dc79`)에서 `ERROR: Dataset schema compilation failed`가 발생해 `fields.$schema`를 `https://json-schema.org/draft/2020-12/schema` → `http://json-schema.org/draft-07/schema#`로 고쳤습니다(Apify 문서: 「valid JSON schema draft-07, so the `$schema` line … must be exactly this value or it must be omitted」).

- Python `jsonschema 4.26.0` `Draft7Validator.check_schema(fields)` → OK(메타스키마 검증), `Draft7Validator(fields)` 컴파일 OK
- 샘플 71행(`sample_output.json` + `samples/*.json` 6종) Draft-07 검증 오류 0건
- 뷰 6종의 `transformation.fields`·`display.properties`가 모두 `fields.properties`에 존재, 예제(`example`) 값 전부 해당 필드 스키마에 부합
- `python3 -m unittest discover -s tests -p 'test_*.py'` → Ran 43 tests, OK
- `tests/validate_output.py --check-schemas`에 `fields.$schema`가 draft-07(또는 생략)인지 검사하는 가드를 추가

---

## 5. 검증하지 못한 것 / 남은 위험

- **Apify SDK 경로(`src/main.py`)는 로컬에서 미실행** — `apify` 패키지가 이 환경에 없습니다. 코드는 문서의 `Actor.init/get_input/push_data/charge/set_value/exit` 패턴을 따랐고 `charge`는 실패해도 경고만 남기도록 감쌌지만, **첫 빌드·실행은 Apify Console에서 확인**이 필요합니다(구독 체크리스트 3단계).
- **유료화 이벤트 이름** `ipo-record`가 Console Monetization 설정과 일치해야 과금됩니다(다르면 데이터만 나오고 경고 로그).
- **수요예측 결과 페이지(`?o=r1`)는 1페이지뿐**(20행)이라 `maxPages`를 늘려도 과거 결과가 더 나오지 않습니다. 과거 이력이 필요하면 정기 실행으로 누적하거나 `schedule`+`new_listings` 이력을 읽어야 합니다.
- 38.co.kr 표 HTML이 바뀌면 파서 수정이 필요합니다. `scripts/capture_fixtures.py`로 재캡처 → `python3 -m unittest discover -s tests`로 회귀 확인.
- 38.co.kr 약관 원문을 별도로 열람하지는 않았습니다(robots.txt가 전면 허용이고 로그인 없이 누구나 보는 공개 페이지). 상용 공개 전 약관 페이지를 한 번 눈으로 확인하시길 권합니다.
