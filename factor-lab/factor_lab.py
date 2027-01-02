"""US equity factor exposure lab: official research returns or licensed local price CSV."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import hashlib
import json
import math
from pathlib import Path
import re
import statistics as st
import sys
from urllib.request import Request, urlopen
import zipfile

BASE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
FILES = {
    "ff3": ("F-F_Research_Data_Factors_CSV.zip","F-F_Research_Data_Factors.csv"),
    "mom": ("F-F_Momentum_Factor_CSV.zip","F-F_Momentum_Factor.csv"),
    "size_value": ("25_Portfolios_5x5_CSV.zip","25_Portfolios_5x5.csv"),
}
TERMS = ("Mkt-RF","SMB","HML","Mom")
CAP = 8 * 1024 * 1024

def month(x):
    m = re.fullmatch(r"([0-9]{4})-(0[1-9]|1[0-2])",x)
    if not m or int(m[1]) < 1900:
        raise ValueError("Use YYYY-MM from 1900 onward.")
    return x

def ordinal(x):
    return int(x[:4])*12+int(x[5:])

def fetch_zip(name, directory=None, *, hashes=None):
    archive, member = FILES[name]
    if directory is None:
        req=Request(BASE+archive,headers={"User-Agent":"FinanceClassicsFactorLab/1.0"})
        with urlopen(req,timeout=20) as r:
            # Accept only the source catalog's HTTPS origin, not arbitrary redirected data.
            if not r.geturl().startswith(BASE):
                raise ValueError("Unexpected research-data URL.")
            raw=r.read(CAP+1)
    else:
        with (directory/archive).open("rb") as f: raw=f.read(CAP+1)
    if len(raw)>CAP: raise ValueError("Research-data archive is too large.")
    if hashes is not None:
        hashes[name] = hashlib.sha256(raw).hexdigest()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if z.getinfo(member).file_size>CAP: raise ValueError("Research-data CSV is too large.")
        return z.read(member).decode("utf-8-sig",errors="replace")

def table(text, first_column, section=None):
    """Parse the first monthly block only; do not read annual or equal-weight rows."""
    started=section is None
    columns=None
    output={}
    for fields in csv.reader(io.StringIO(text)):
        fields=[v.strip() for v in fields]
        if not started:
            if fields and fields[0]==section: started=True
            continue
        if columns is None:
            if len(fields)>1 and not fields[0] and fields[1]==first_column:
                columns=fields
            continue
        if not fields or not re.fullmatch(r"[0-9]{6}",fields[0]):
            if output: break
            continue
        if len(fields)!=len(columns): raise ValueError("Monthly data row has unexpected columns.")
        key=month(fields[0][:4]+"-"+fields[0][4:])
        if key in output: raise ValueError("Duplicate month in research source.")
        values={}
        for col,val in zip(columns[1:],fields[1:],strict=True):
            if not val:
                values[col]=None
                continue
            num=float(val)
            if not math.isfinite(num): raise ValueError("Non-finite research value.")
            values[col]=None if num in (-99.99,-999.0) else num/100
        output[key]=values
    if not output: raise ValueError("Research monthly block missing or empty.")
    return output

def daily_prices(stream, unadjusted=False):
    """Validate a local CSV once, sharing the price basis with the offline lab."""
    reader = csv.DictReader(stream, strict=True)
    fields = reader.fieldnames or []
    cols = {x.strip().casefold(): x for x in fields}
    column = "close" if unadjusted else "adj close"
    if len(cols) != len(fields) or "date" not in cols or column not in cols:
        raise ValueError("CSV needs Date and Adj Close (or --price-only for Date and Close).")
    daily = {}
    for row in reader:
        if None in row or None in row.values():
            raise ValueError("Invalid price CSV row width.")
        day = row[cols["date"]]
        if dt.date.fromisoformat(day).isoformat() != day or day in daily:
            raise ValueError("Dates must be unique ISO YYYY-MM-DD values.")
        value = float(row[cols[column]])
        if not math.isfinite(value) or value <= 0:
            raise ValueError("CSV prices must be positive, finite values.")
        daily[day] = value
    return daily


def month_ends(daily):
    endpoints = {}
    for day in sorted(daily):
        endpoints[day[:7]] = day
    return list(endpoints.values())


def prices(path, unadjusted=False):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        daily = daily_prices(f, unadjusted)
    ends = month_ends(daily)
    # Conservative rule: last provided month may be partial.
    return {b[:7]: daily[b] / daily[a] - 1
            for a, b in zip(ends, ends[1:-1])
            if ordinal(b[:7]) - ordinal(a[:7]) == 1}

def dot(a,b):
    return math.fsum(x*y for x,y in zip(a,b,strict=True))

def ols(x,y):
    """Least-squares fit by QR with reorthogonalization and rank checks."""
    columns=list(zip(*x,strict=True))
    q=[]
    r=[[0.0]*len(columns) for _ in columns]
    for j,col in enumerate(columns):
        v=list(col)
        for _ in range(2):
            for i,basis in enumerate(q):
                w=dot(v,basis)
                r[i][j]+=w
                v=[z-w*b for z,b in zip(v,basis,strict=True)]
        norm=math.sqrt(dot(v,v))
        if norm<=1e-10*max(1,math.sqrt(dot(col,col))):
            raise ValueError("Factors are linearly dependent in the selected period.")
        r[j][j]=norm
        q.append([z/norm for z in v])
    rhs=[dot(v,y) for v in q]
    solution=[0.0]*len(q)
    for j in range(len(q)-1,-1,-1):
        solution[j]=(rhs[j]-dot(r[j][j+1:],solution[j+1:]))/r[j][j]
    return solution

def fit(factors,momentum,asset,start,end,split):
    for m in (start,end,split): month(m)
    if not start < split <= end:
        raise ValueError("Require start < test-start <= end.")
    rows=[]
    missing={"asset_return":0,"ff3":0,"momentum":0}
    for n in range(ordinal(start),ordinal(end)+1):
        year,m=divmod(n-1,12)
        k=f"{year:04d}-{m+1:02d}"
        f=factors.get(k,{})
        mom=momentum.get(k,{}).get("Mom")
        a=asset.get(k)
        valid_f=all(f.get(t) is not None for t in ("Mkt-RF","SMB","HML","RF"))
        missing["asset_return"]+=a is None
        missing["ff3"]+=not valid_f
        missing["momentum"]+=mom is None
        if a is None or not valid_f or mom is None: continue
        rows.append((k,[1,f["Mkt-RF"],f["SMB"],f["HML"],mom],a-f["RF"]))
    train=[r for r in rows if r[0]<split]
    test=[r for r in rows if r[0]>=split]
    if len(train)<24 or len(test)<12:
        raise ValueError("Need at least 24 fitted months and 12 separate held-out months.")
    x=[r[1] for r in train]; y=[r[2] for r in train]
    beta=ols(x,y)
    mean=st.fmean(y)
    train_sse=math.fsum((z-dot(v,beta))**2 for _,v,z in train)
    train_tss=math.fsum((z-mean)**2 for z in y)
    test_sse=math.fsum((z-dot(v,beta))**2 for _,v,z in test)
    baseline=math.fsum((z-mean)**2 for _,_,z in test)
    return {
        "training":{"months":len(train),"start":train[0][0],"end":train[-1][0],
          "r2":1-train_sse/train_tss if train_tss else None},
        "held_out":{"months":len(test),"start":test[0][0],"end":test[-1][0],
          "rmse_pct":100*math.sqrt(test_sse/len(test)),
          "training_mean_baseline_rmse_pct":100*math.sqrt(baseline/len(test)),
          "r2_vs_training_mean":1-test_sse/baseline if baseline else None},
        "coefficients":{"alpha_pct_per_month":100*beta[0],**dict(zip(TERMS,beta[1:],strict=True))},
        "missing_months_by_input":missing,
    }

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start",default="2010-01");p.add_argument("--end",default="2025-12")
    p.add_argument("--test-start",default="2020-01")
    p.add_argument("--factors-dir",type=Path,help="Optional folder containing official ZIPs")
    p.add_argument("--portfolio",default="SMALL HiBM")
    p.add_argument("--prices",type=Path,help="Authorized US USD historical prices CSV")
    p.add_argument("--price-only",action="store_true",help="Use unadjusted Close, not total returns")
    a=p.parse_args(argv)
    if a.price_only and a.prices is None:p.error("--price-only requires --prices")
    try:
        start,end,split=map(month,(a.start,a.end,a.test_start))
        if not start<split<=end: raise ValueError("Require start < test-start <= end.")
        asset=None if a.prices is None else prices(a.prices,a.price_only)
        sources=["ff3","mom"] if a.prices else ["ff3","mom","size_value"]
        payloads={s:fetch_zip(s,a.factors_dir) for s in sources}
        ff=table(payloads["ff3"],"Mkt-RF")
        mom=table(payloads["mom"],"Mom")
        if asset is None:
            port=table(payloads["size_value"],"SMALL LoBM","Average Value Weighted Returns -- Monthly")
            if a.portfolio not in next(iter(port.values())):
                raise ValueError("Unrecognized 5x5 portfolio label.")
            asset={k:v[a.portfolio] for k,v in port.items()}
        summary=fit(ff,mom,asset,start,end,split)
        out={"schema":"finance-factor-lab/v1",
             "asset_kind":"authorized_local_us_price_csv" if a.prices else "french_25_size_book_to_market_value_weighted",
             "asset_label":"Local USD series" if a.prices else a.portfolio,
             "return_basis":("price only; no corporate-action adjustment" if a.price_only else
                             "vendor adjusted prices" if a.prices else "published portfolio returns"),
             "source_urls":[BASE+FILES[s][0] for s in sources],
             "research_data_vintages":{
                 s:(m.group(0) if (m:=re.search(r"[0-9]{6} CRSP database",t[:1500])) else None)
                 for s,t in payloads.items()},
             **summary}
        print(json.dumps(out,indent=2,allow_nan=False))
    except (csv.Error,ValueError,ArithmeticError,OSError,TypeError,KeyError,zipfile.BadZipFile) as e:
        print(f"Factor lab: {e}",file=sys.stderr)
        return 1
    return 0

if __name__=="__main__":
    raise SystemExit(main())
