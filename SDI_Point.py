import pandas as pd
from pykrx import stock
from datetime import datetime
import os
import time
import re

# [Version 정보]
VERSION = "1.6.5"
UPDATE_DATE = "2026-01-31"
# 특징: 외인/기관 개별 수급(보정 vs 검증) 병렬 출력 및 pykrx 안정화
# 검토: 1. 외인/기관 수급 컬럼 분리 [OK] 2. Typical Price vs 종가 비교 [OK] 3. 20일 루프 및 예외처리 [OK]

def find_excel_file():
    """현재 디렉토리에서 '매매현황.xlsx' 파일을 탐색합니다."""
    target = '매매현황.xlsx'
    if os.path.exists(target): return target
    for file in os.listdir('.'):
        # 임시 파일(~$...) 제외하고 매매현황으로 시작하는 엑셀 파일 검색
        if file.startswith('매매현황') and file.endswith('.xlsx') and not file.startswith('~$'):
            return file
    return None

def analyze_stock_20days(df_all, ticker, name, pivot_value):
    """
    주체별(외인/기관) 수급을 Typical Price로 보정한 값과 
    증권사(종가기준) 확정값을 비교 분석합니다.
    """
    print(f"\n>>> [{ticker}] {name} 20일 주체별 수급 정밀 비교 (v{VERSION})")
    print(f"설정 맥점: {pivot_value}억 (Typical Price 합산 보정액 기준)")
    print("-" * 175)
    # 헤더: 보정(시스템 알고리즘), 검증(엑셀 종가 기준)
    header = f" {'거래일자':<10} | {'보정단가':>8} | {'외인보정':>10} | {'외인검증':>10} | {'기관보정':>10} | {'기관검증':>10} | {'합산보정':>10} | {'상태'}"
    print(header)
    print("-" * 175)

    try:
        # 종목 섹션 탐색 (공백 무시 및 정규식 적용)
        pattern = re.compile(re.escape(name.replace(" ", "")), re.IGNORECASE)
        start_idx = None
        for i, val in enumerate(df_all.iloc[:, 0].astype(str)):
            if pattern.search(val.replace(" ", "")):
                start_idx = i
                break
        
        if start_idx is None:
            print(f"데이터에서 {name} 섹션을 찾을 수 없습니다.")
            return
        
        # 해당 종목 데이터 시작점부터 추출
        df_stock = df_all.iloc[start_idx + 1:].copy()
    except Exception as e:
        print(f"섹션 파싱 오류: {e}")
        return

    count = 0
    for _, row in df_stock.iterrows():
        if count >= 20: break # 최근 20거래일 분석
        try:
            date_val = row[0]
            if pd.isna(date_val): continue
            
            # 날짜 형식 변환
            if isinstance(date_val, datetime): 
                date_str = date_val.strftime('%Y-%m-%d')
            else:
                date_str = str(date_val).strip()
                if not re.match(r'\d{4}-\d{2}-\d{2}', date_str): break
            
            close_p = float(row[1]) # 엑셀 종가
            f_vol = float(row[6])   # 엑셀 외국인 순매수량
            i_vol = float(row[7])   # 엑셀 기관계 순매수량
            
            # [Typical Price 보정 루틴]
            # pykrx를 통해 KRX 공식 고가/저가 수집
            date_clean = date_str.replace("-", "")
            typical_p = close_p # 기본값은 종가
            try:
                ohlcv = stock.get_market_ohlcv_by_date(date_clean, date_clean, ticker)
                if not ohlcv.empty:
                    # (고가 + 저가 + 종가) / 3 공식 적용
                    typical_p = (ohlcv.iloc[0]['고가'] + ohlcv.iloc[0]['저가'] + ohlcv.iloc[0]['종가']) / 3
                    time.sleep(0.05) # API 과부하 방지
            except:
                pass # API 호출 실패 시 종가로 유지

            # 금액 계산 (억 단위)
            f_amt_sys = (f_vol * typical_p) / 1e8  # 외인 보정액
            f_amt_ver = (f_vol * close_p) / 1e8    # 외인 검증액(미래에셋 방식)
            i_amt_sys = (i_vol * typical_p) / 1e8  # 기관 보정액
            i_amt_ver = (i_vol * close_p) / 1e8    # 기관 검증액(미래에셋 방식)
            
            total_sys = f_amt_sys + i_amt_sys
            mark = "★ BREAK!" if total_sys >= pivot_value else ""
            
            # 결과 출력
            print(f" {date_str:<10} | {typical_p:>8,.0f} | {f_amt_sys:>9.1f}억 | {f_amt_ver:>9.1f}억 | {i_amt_sys:>9.1f}억 | {i_amt_ver:>9.1f}억 | {total_sys:>9.1f}억 | {mark}")
            count += 1
        except:
            continue
            
    print("-" * 175)

if __name__ == "__main__":
    file_path = find_excel_file()
    if not file_path:
        print("에러: '매매현황.xlsx' 파일을 찾을 수 없습니다.")
    else:
        try:
            # 엑셀 로드 (engine='openpyxl' 사용)
            df_all = pd.read_excel(file_path, header=None, engine='openpyxl')
            
            # 분석 타겟 및 맥점 설정 (억 단위)
            targets = [
                {"ticker": "000660", "name": "SK하이닉스", "pivot": 500.0},
                {"ticker": "006800", "name": "미래에셋증권", "pivot": 44.9},
                {"ticker": "005380", "name": "현대차", "pivot": 300.0}
            ]

            print(f"Supply Demand Inflection Point Analyzer v{VERSION}")
            print("분석 관점: 추세추종 스윙 (외인/기관 개별 보정 수급 추적)")
            
            for t in targets:
                analyze_stock_20days(df_all, t['ticker'], t['name'], t['pivot'])
                time.sleep(0.5) # 종목 간 분석 지연
        except Exception as e:
            print(f"실행 중 오류 발생: {e}")
