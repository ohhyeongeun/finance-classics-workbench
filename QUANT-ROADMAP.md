# 퀀트 워크벤치 확장 계획: 읽기 전용과 모의 분석

**현재 상태:** 도구 후보와 보안 통과 조건. 아래 라이브러리를 새로 설치하거나 브로커·거래소 계정에 연결하지 않았다. 실거래, 주문·출금 API, 지갑 서명, 예측시장·따라 매매 봇, AI의 직접 주문 기능은 이 계획의 범위 밖이다.

## 1순위: 한 번의 오프라인 실행으로 재현되는 리포트

[기존 팩터 실습기](factor-lab/README.md)와 [공개 데이터 허브](https://github.com/ohhyeongeun/open-data-api-hub)를 재사용한다. 새 모듈은 이용 권한이 있는 일봉 CSV와 벤치마크를 읽고, 월별 동일가중 기준선을 수수료·슬리피지 적용 전후로 비교한다. 보고서에 데이터 출처·시각대·통화·조정주가 여부·실행 조건을 남긴다. AI는 리포트 설명만 담당하고 쿼리·명령·주문 실행 권한은 갖지 않는다.

| 순서 | 도구 | 사용 범위 |
|---|---|---|
| 1 | [DuckDB](https://github.com/duckdb/duckdb) | 로컬 데이터 저장과 고정 쿼리. 사용자·AI 임의 SQL, 확장, 원격 파일은 금지. |
| 2 | [QuantStats](https://github.com/ranaroussi/quantstats) | 미리 계산한 로컬 수익률과 벤치마크로 리포트. 티커 문자열 기반 자동 다운로드 금지. |
| 3 | [TradingView Lightweight Charts](https://github.com/tradingview/lightweight-charts) | 차트 렌더링만 적용. 시세 공급 아님. NOTICE와 [출처 표시](https://tradingview.github.io/lightweight-charts/docs/api/interfaces/LayoutOptions) 준수. |
| 4 | [APScheduler](https://github.com/agronholm/apscheduler) | 로컬 읽기 전용 수집 예약 후보. 미리 정한 작업만 허용하고 비신뢰 직렬화 데이터를 읽지 않음. |
| 5 | [skfolio](https://github.com/skfolio/skfolio) | 배분·회전율·비용 가정을 오프라인에서 비교. 주문 미연결. |
| 6 | [TA-Lib Python](https://github.com/TA-Lib/ta-lib-python) | 기존 지표 계산을 재현할 때 선택 사항. 준비 구간과 누락값을 테스트. |
| 7 | [VectorBT](https://github.com/polakowo/vectorbt) | 대량 백테스트 후보. 검토한 공식 README는 Apache 2.0 + Commons Clause를 명시하므로 채택 버전의 조건 검토 전 번들 금지. |
| 8 | [CCXT](https://github.com/ccxt/ccxt) | 공식 [public API](https://github.com/ccxt/ccxt/wiki/manual)로 허용된 시장 데이터만. 개인 API키와 private 메서드 미사용. |
| 9 | [Cryptofeed](https://github.com/bmoscon/cryptofeed) | 공개 호가·체결 스트림 후보. 원 목록의 skfolio 링크를 바로잡음. 지연·재연결·시퀀스 누락 표시. |
| 10 | [Freqtrade](https://github.com/freqtrade/freqtrade) | 별도 격리 환경의 무자격증명 [dry-run](https://www.freqtrade.io/en/stable/configuration/)만 비교 검토. REST 서버와 실거래는 끔. |

## 보안·데이터 통과 조건

- 의존성 채택 시 직접·간접 버전을 잠그고 공급망과 라이선스를 재검토한다. [DuckDB npm 공급망 권고](https://github.com/advisories/GHSA-w62p-hx95-gf2c)의 해당 버전은 설치하지 않는다. 이 권고를 Python 배포판에 그대로 적용하거나 다른 버전이 모두 안전하다고 해석하지 않는다.
- [DuckDB 보안 문서](https://duckdb.org/security)에 따라 SQL을 실행 코드로 취급한다. 고정 쿼리, 분리된 읽기 전용 입력 폴더, 파일 크기·열·타입·날짜 검증, 네트워크가 없는 분석 프로세스를 기본값으로 둔다.
- [APScheduler 문서](https://apscheduler.readthedocs.io/en/master/userguide.html)의 직렬화 경고를 따른다. 초기는 메모리 스케줄로 하고, 외부에서 받은 작업 정의와 객체를 복원하지 않는다.
- 자격증명은 첫 단계에 필요 없다. 예시·Git·브라우저 저장소·리포트·로그에 키를 기록하지 않는다. 공개 파일 및 텍스트는 HTML이나 명령으로 해석하지 않는다.
- 정상 입력과 오류 입력 모두 네트워크 없이 확인한다. 잘못된 스키마·과대 파일·비정상 수치·중복·오래된 데이터는 거부하거나 별도로 표시한다. 모의 체결 장부는 별도 파일에 남기고 중복 이벤트는 한 번만 처리한다.
- 학습·검증 구간을 시간 순서로 분리한다. 미래 정보 혼입, 생존자 편향, 비용 무시를 재현 테스트로 점검한다. 거래시간·정규장 여부와 시세 지연을 표시하고, 원천의 이용 조건이 불명확한 데이터는 재배포하지 않는다.
- 운영할 경우 일 손실·포지션·시세 노후 한도는 설명용 AI가 바꿀 수 없게 한다. 모의 상태에서만 작동하는지 테스트하며, 실패 시 신호를 멈춘다.

첫 PR에서는 새 데이터베이스나 스케줄러가 없어도 재현 가능한 기준선과 테스트를 먼저 마련한다. 이 문서는 실행 중인 봇, 투자 권유 또는 수익성 보장이 아니다.
