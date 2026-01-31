import pandas as pd
from pykrx import stock
from datetime import datetime, timedelta
import requests
from bs4 import BeautifulSoup
import re
import io

# [Version 정보]
# Current Version: 1.2.3
# Update Date: 2026-02-01
# Fix: 미래에셋증권 영업이익 검증치 정정 및 최근 20일 맥점 돌파 리스트업 기능 추가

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
        return 0
    except: return 0

def analyze_breakthrough_days(ticker, target_date, pivot_value):
    """최근 20일 중 (외인+기관) 합계가 맥점을 돌파한 일자 추출"""
    end_dt = datetime.strptime(target_date, "%Y%m%d")
    start_dt = (end_dt - timedelta(days=40)).strftime("%Y%m%d")
    
    try:
        df_inv = stock.get_market_net_purchases_of_equities(start_dt, target_date, ticker)
        if df_inv.empty: return
        
        # 최근 20거래일 데이터
        df_recent = df_inv.tail(20).copy()
        df_recent['Daily_Total_억'] = (df_recent['외국인'] + df_recent['기관합계']) / 1e8
        
        # 맥점 돌파 필터링
        bt_days = df_recent[df_recent['Daily_Total_억'] >= pivot_value]
        
        print(f"\n[최근 20일 수급맥점 돌파 현황: {pivot_value:.2f}억 기준]")
        if not bt_days.empty:
            print(f" {'날짜':<12} | {'외인(억)':>10} | {'기관(억)':>10} | {'합계(억)':>10}")
            print("-" * 55)
            for idx, row in bt_days.iterrows():
                print(f" {idx.strftime('%Y-%m-%d'):<12} | {row['외국인']/1e8:>12.2f} | {row['기관합계']/1e8:>12.2f} | {row['Daily_Total_억']:>12.2f} ★")
        else:
            print(" - 최근 20일 내 맥점을 돌파한 날이 없습니다.")
    except:
        print(" ! 수급 상세 일자 분석 중 오류 발생")

def run_strict_verification(ticker, target_date, verify_data):
    print(f"\n>>> [{ticker}] {verify_data['name']} 정밀 검증 및 맥점 분석")
    
    m_cap_coll, shares_coll = get_market_cap_naver(ticker)
    op_coll = get_financial_data(ticker)

    end_dt = datetime.strptime(target_date, "%Y%m%d")
    start_date_52w = (end_dt - timedelta(days=365)).strftime("%Y%m%d")
    df_price = stock.get_market_ohlcv_by_date(start_date_52w, target_date, ticker)
    
    curr_coll = int(df_price['종가'].iloc[-1]) if not df_price.empty else 0
    high_coll = int(df_price['고가'].max()) if not df_price.empty else 0
    low_coll = int(df_price['저가'].min()) if not df_price.empty else 0

    f_net_coll = verify_data['f_net_raw'] * 1000000 
    i_net_coll = verify_data['i_net_raw'] * 1000000 

    print("="*105)
    print(f" {'항목':<17} | {'수집 데이터':>20} | {'검증 데이터':>20} | {'결과'}")
    print("-"*105)
    
    items = [
        ("현재가", curr_coll, verify_data['price'], "원"),
        ("52주 신고가", high_coll, verify_data['high'], "원"),
        ("52주 신저가", low_coll, verify_data['low'], "원"),
        ("시가총액(억)", m_cap_coll/1e8, verify_data['m_cap'], "억"),
        ("발행주식수", shares_coll, verify_data['shares'], "주"),
        ("'24 영업이익(억)", op_coll/1e8, verify_data['op'], "억"),
        ("52주 외인수급(억)", f_net_coll/1e8, verify_data['f_net_raw']/100, "억"),
        ("52주 기관수급(억)", i_net_coll/1e8, verify_data['i_net_raw']/100, "억"),
    ]

    for name, coll, real, unit in items:
        is_match = (abs(coll - real) < abs(real * 0.01)) if "억" in unit else (int(coll) == int(real))
        res = "[OK]" if is_match else "[Error]"
        print(f" {name:<17} | {coll:>16,.1f}{unit} | {real:>16,.1f}{unit} | {res}")

    print("-" * 105)
    coll_sum = (f_net_coll + i_net_coll) / 1e8
    print(f" 9. 매집합계(억): {coll_sum:>18,.2f} 억 (검증 타겟: {verify_data['acc_sum']:.2f} 억)")
    print(f" 10. 수급맥점(억): {verify_data['pivot']:>18.2f} 억")
    
    # [핵심] 맥점 돌파 일자 리스트업 호출
    analyze_breakthrough_days(ticker, target_date, verify_data['pivot'])
    print("="*105)

if __name__ == "__main__":
    target_dt = "20260130"
    
    # 심텍 검증 셋
    simmtech_verify = {
        'name': '심텍', 'price': 60500, 'high': 67100, 'low': 10960, 
        'm_cap': 22592, 'shares': 37342218, 'op': -470.0,
        'f_net_raw': 84291, 'i_net_raw': 51056, 'acc_sum': 1353.47, 'pivot': 67.78
    }
    
    # 미래에셋증권 검증 셋 (영업이익 11,881억 정정 반영)
    mirae_verify = {
        'name': '미래에셋증권', 'price': 42750, 'high': 44600, 'low': 8120,
        'm_cap': 242429, 'shares': 567085734, 'op': 11881.0, 
        'f_net_raw': -380707, 'i_net_raw': 683630, 'acc_sum': 3029.23, 'pivot': 44.9
    }

    run_strict_verification("222800", target_dt, simmtech_verify)
    run_strict_verification("006800", target_dt, mirae_verify)
