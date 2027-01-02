# 재무 교수 추천 금융서 20선 실전 워크벤치 (Finance Classics 20 Workbench)

유튜브 엉드루 채널 「재무 교수들이 학생에게 추천한 금융서」 및 Kester & Michael(2019) 논문의 Top 20 도서를 실전 투자·재무 도구로 구현한 웹 앱입니다.

## 퀀트 팩터 실습기

[실데이터 팩터 실습기](factor-lab/README.md)에서 시장·규모·가치·모멘텀으로 수익률을 설명하고 후속 구간에서 오차를 확인할 수 있습니다. 공식 연구 데이터를 실행 시 읽거나, 이용 권한이 있는 시세 CSV를 로컬에서 분석합니다.

[오프라인 백테스트](factor-lab/BACKTEST.md)는 월별 동일가중과 최초 매수 후 보유, 벤치마크를 비교합니다. 합성 예제는 `python factor-lab/backtest.py --demo --out ../quant-demo`로 실행합니다. 주문 기능과 네트워크 호출이 없습니다.

## 포함된 실데이터 연동 방식
1. **GitHub Actions 일일 자동 수집 (`scripts/fetch_real_data.py`)**: 평일 오전 7시(KST)마다 `yfinance`와 Frankfurter 환율 API로 삼성전자(`005930.KS`), `AAPL`, `MSFT`, `VOO`의 최신 주가·EPS·BPS·PER·ROE·영업현금흐름(OCF)·부채비율과 USD/KRW 환율을 `data/market_data.json`에 자동 업데이트합니다.
2. **브라우저 실시간 환율 조회**: 접속 시 Frankfurter 공식 API(`https://api.frankfurter.app`)에서 실시간 USD/KRW 환율을 바로 가져옵니다.
3. **Alpha Vantage API 직접 조회 & CSV/JSON 업로드**: 앱 상단의 **실데이터 연동** 버튼에서 무료 Alpha Vantage API 키로 임의의 미국 종목을 즉시 조회하거나, DART·FnGuide·Yahoo Finance에서 내보낸 CSV/JSON 파일을 업로드해 분석할 수 있습니다.

## 2분 만에 GitHub Pages 배포하기
1. GitHub에서 새 공개 저장소(예: `finance-classics-workbench`)를 생성합니다.
2. 이 폴더에서 아래 명령을 실행합니다:
   ```bash
   ./deploy.sh https://github.com/<본인아이디>/finance-classics-workbench.git
   ```
3. GitHub 저장소의 **Settings → Pages → Build and deployment → Source**를 **`GitHub Actions`**로 변경하면 자동 빌드·배포가 완료됩니다.
   - 배포 주소: `https://<본인아이디>.github.io/finance-classics-workbench/`
   - 수동 데이터 갱신: **Actions → Update Market Data & Deploy GitHub Pages → Run workflow** 클릭
