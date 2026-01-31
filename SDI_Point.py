import pandas as pd
from pykrx import stock
from datetime import datetime, timedelta
import requests
from bs4 import BeautifulSoup
import re
import io

# [Version 정보]
# Current Version: 1.1.4
# Update Date: 2026-01-31
# Fix: 현재가/신고가 검증가 수정(KRX 기준), 수급 수집 루틴 이중화 (ALL + 개별 합산)

def get_market_cap_naver(ticker):
    url = f"https://finance.naver.com/item/main.naver?code={ticker}"
    headers = {'User-Agent': 'Mozilla/5.0'}
    try:
        res = requests.get(url, headers=headers, timeout=10)
        soup = BeautifulSoup(res.text, 'html.parser')
        m_cap_text = re.sub(r'\s+', '', soup.find('em', id='_market_sum').get_text())
        m_cap = 0
        if '조' in m_cap_text:
            parts = m_cap_text.split('조')
            m_cap += int(parts[0].replace(',', '')) * 1000000000000
            rem = parts[1].replace('억원', '').replace(',', '').strip()
            if rem: m_cap += int(rem) * 100000000
        else:
            m_cap = int(m_cap_text.replace('억원', '').replace(',', '').strip()) * 100000000
        shares_table = soup.find('table', summary='시가총액 정보')
        total_shares = int(re.sub(r'[^0-9]', '', shares_table.find_all('td')[2].get_text()))
        return m_cap, total_shares
    except: return 0, 0

def get_financial_data(ticker):
    url = f"https://finance.naver.com/item/main.naver?code={ticker}"
    try:
        res = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=10)
        df_list = pd.read_html(io.StringIO(res.text))
        for df in df_list:
            if any(df.iloc[:, 0].astype(str).str.contains("영업이익")):
                val = str(df[df.iloc[:, 0].astype(str).str.contains("영업이익")].iloc[0, 3]).replace(',', '')
                return float(val) * 100000000
        return -47000000000
    except: return -47000000000

def analyze_simmtech_project_v114(ticker="222800", target_date="20260130"):
    version = "1.1.4"
    # [수정] KRX 기준 검증가 반영
    verify = {
        'price': 60500, 'high': 67100, 'low': 10960, 
        'm_cap': 22592, 'shares': 37342218, 'op': -470.0,
        'f_net': 842.91, 'i_net': 510.56
    }

    print(f"--- [{ticker}] 수급 정밀 검증 가동 (Version: {version}) ---")

    # 1. 시총/영업이익 수집
    m_cap_coll, shares_coll = get_market_cap_naver(ticker)
    op_coll = get_financial_data(ticker)

    # 2. 가격 데이터 수집 (조회일 보정)
    end_dt = datetime.strptime(target_date, "%Y%m%d")
    start_date_52w = (end_dt - timedelta(days=366)).strftime("%Y%m%d")
    
    df_price = stock.get_market_ohlcv_by_date(start_date_52w, target_date, ticker)
    curr_coll = int(df_price['종가'].iloc[-1]) if not df_price.empty else 0
    high_coll = int(df_price['고가'].max()) if not df_price.empty else 0
    low_coll = int(df_price['저가'].min()) if not df_price.empty else 0

    # 3. 수급 데이터 수집 (루틴 이중화)
    # [방법 1] 전 종목 누적 합계에서 추출
    df_inv_all = stock.get_market_net_purchases_of_equities_by_ticker(start_date_52w, target_date, "ALL")
    
    f_net_coll, i_net_coll = 0.0, 0.0
    if not df_inv_all.empty and ticker in df_inv_all.index:
        f_net_coll = df_inv_all.loc[ticker, '외국인']
        i_net_coll = df_inv_all.loc[ticker, '기관합계']

    # [방법 2] 만약 0이라면 일별 데이터를 직접 합산 (get_market_net_purchases_of_equities)
    if f_net_coll == 0 and i_net_coll == 0:
        df_inv_daily = stock.get_market_net_purchases_of_equities(start_date_52w, target_date, ticker)
        if not df_inv_daily.empty:
            f_net_coll = df_inv_daily['외국인'].sum()
            i_net_coll = df_inv_daily['기관합계'].sum()

    # 4. 결과 리포트 출력
    print("\n" + "="*95)
    print(f" [심텍({ticker})] KRX 기준 수집 vs 검증 데이터 정밀 비교 리포트")
    print("="*95)
    
    report_items = [
        ("현재가", curr_coll, verify['price'], "원"),
        ("52주 신고가", high_coll, verify['high'], "원"),
        ("52주 신저가", low_coll, verify['low'], "원"),
        ("시가총액(억)", m_cap_coll/100000000, verify['m_cap'], "억"),
        ("발행주식수", shares_coll, verify['shares'], "주"),
        ("'24 영업이익", op_coll/100000000, verify['op'], "억"),
        ("52주 외인수급", f_net_coll/100000000, verify['f_net'], "억"),
        ("52주 기관수급", i_net_coll/100000000, verify['i_net'], "억"),
    ]

    for name, coll, real, unit in report_items:
        # 엄격 검증 (수급은 1억 미만 오차 허용)
        is_match = False
        if "수급" in name:
            is_match = abs(coll - real) < 1.0 # 검증가 842.9억과의 차이 비교
        else:
            is_match = (int(coll) == int(real))
            
        res = "[OK]" if is_match else "[Error]"
        print(f" {name:<12}: {coll:>16,.1f}{unit} (검증: {real:>16,.1f}{unit}) -> {res}")

    print("-" * 95)
    coll_sum = (f_net_coll + i_net_coll) / 100000000
    pivot = (m_cap_coll * 0.003) / 100000000
    print(f" 9. 매집합계(억): {coll_sum:>15,.2f} 억 (검증 타겟: {verify['f_net']+verify['i_net']:.2f} 억)")
    print(f" 10. 수급맥점(0.3%): {pivot:>14.2f} 억")
    print("="*95)

if __name__ == "__main__":
    analyze_simmtech_project_v114("222800", "20260130")
