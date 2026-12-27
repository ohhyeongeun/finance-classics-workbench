# 실데이터 팩터 실습기

[금융 디지털 전략 강의](https://github.com/htk1019/DFC613)에서 다루는 가치투자와 퀀트 실증을 출발점으로 삼아, **미국 주식 수익률을 시장·규모·가치·모멘텀으로 설명하는 실습**을 새로 만들었습니다. 원 강의의 본문, 그림, 코드, 과제, 데이터는 포함하지 않았습니다. 이 도구는 강의 제작자나 자료 제공자와 제휴하지 않습니다.

## 바로 실행

Python 3.10 이상, 표준 라이브러리만 사용합니다. 루트에서:

```sh
python factor-lab/factor_lab.py
python factor-lab/factor_lab.py --portfolio "BIG LoBM" --start 2012-01 --test-start 2020-01 --end 2025-12
python -m unittest discover -s factor-lab -v
```

기본 모드는 [Kenneth French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html)에서 Fama–French 3요인, 미국 모멘텀, 자산 규모·장부가치 기준 25개 연구 포트폴리오의 월간 ZIP 3개를 실행 중 직접 읽습니다. 기본 피설명 수익률은 소형·고장부가치 그룹의 가치가중 포트폴리오입니다. 키는 필요 없습니다. 인터넷이 없으면 공식 ZIP을 각각 내려받고 `--factors-dir`로 파일이 있는 디렉터리를 지정합니다.

- `Mkt-RF`: 시장 초과수익률, `SMB`: 규모, `HML`: 가치, `Mom`: 모멘텀.
- 회귀는 훈련 기간에만 맞추고 계수를 고정한 뒤, 이후 월의 오차를 훈련 기간 평균 기준선과 비교합니다. 월별 종속변수는 관측 수익률에서 무위험수익률을 뺀 값입니다.
- 테스트 기간 결과는 미래 예측이 아니라, **같은 달에 관측된 요인**으로 해당 달 수익률을 얼마나 설명하는지 보여줍니다. 결과의 알파는 매매 수익이나 투자 추천이 아닙니다. 연구 포트폴리오와 요인에 구성 종목이 겹칠 수 있습니다.
- 월별 누락값을 0으로 바꾸지 않습니다. 자료의 개정 및 빈티지 차이, 거래비용·세금·실행가격은 별도 검토가 필요합니다.

## 자신의 실데이터로 분석

```sh
python factor-lab/factor_lab.py --prices my-authorized-usd-prices.csv --start 2015-01 --test-start 2021-01 --end 2025-12
```

Yahoo Finance에서 **허용된 방식으로 직접 내보낸 CSV**나 이용권이 있는 데이터의 `Date,Adj Close` 열을 읽습니다. Fama–French 미국 요인과 비교하므로 **미국 주식·ETF의 달러 표시 가격**만 입력하세요. 수정종가 의미는 제공처 정의를 확인하세요. `Close`만 있으면 `--price-only`를 명시합니다. 이 모드는 분할·배당 미조정 가격 분석이며 총수익률이 아닙니다. 일별 가격에서는 월의 마지막 관측값을 쓰고, 마지막 달은 불완전할 수 있어 제외합니다. 건너뛴 달을 보간하지 않습니다.

Yahoo Finance는 [공식 도움말](https://help.yahoo.com/kb/account/account-security-sln2311.html)에 CSV 다운로드 방법이 안내돼 있지만, [Yahoo 이용약관](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html)은 사전 허가 없는 자동 수집을 제한합니다. 이 실습기는 Yahoo 프록시·다운로더를 만들지 않으며 계정이나 쿠키도 요구하지 않습니다.

## 검증과 권리

- 공식 ZIP 3개를 받아 기본 구간(2010–2025)을 실행했습니다. 훈련 월 120개, 별도 검증 월 72개, 누락 월 0개였습니다. 사용된 원자료에 기재된 CRSP 데이터 표기는 202610입니다. 이 숫자는 실행 검증 정보이지 원 관측값의 재배포가 아닙니다.
- 오프라인 테스트 8개: 월별/연간 구분, 누락값, 중복 월, QR 회귀, 계수 식별 불가, 불완전 월·누락월, 비수정 가격 선택, 검증 데이터가 계수에 영향을 주지 않음을 점검합니다.
- [MIT](LICENSE)는 **이 디렉터리에서 새로 작성한 프로그램과 문서에만** 적용합니다. 원 강의와 기존 워크벤치의 다른 자료에는 적용하지 않습니다. French 데이터는 [제공 페이지의 연구 사용 조건](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html)을 따릅니다. 원 데이터를 저장소나 배포물에 포함하거나 재배포하지 않습니다.
