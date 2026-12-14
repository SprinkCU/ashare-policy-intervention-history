"""Fetch real index OHLCV via AKShare/Sina, preserve raw snapshots, append new dates only."""
import argparse,csv,datetime as dt,hashlib,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'work/packages'))
FIELDS=['date','open','high','low','close','volume']

def read_rows(path):
    if not path.exists(): return []
    with path.open(encoding='utf-8-sig',newline='') as f:
        return [dict(date=r['date'],**{k:float(r[k]) for k in FIELDS[1:]}) for r in csv.DictReader(f)]

def quality(rows):
    errors=[]; gaps=[]
    dates=[r['date'] for r in rows]
    if not rows:errors.append('无行情')
    if dates!=sorted(set(dates)):errors.append('日期未升序或重复')
    for r in rows:
        dt.date.fromisoformat(r['date'])
        if any(not math.isfinite(r[k]) or r[k]<0 for k in FIELDS[1:]):errors.append('无效/负数:'+r['date'])
        if r['low']>min(r['open'],r['close']) or r['high']<max(r['open'],r['close']) or r['low']>r['high']:errors.append('OHLC关系错误:'+r['date'])
    for a,b in zip(dates,dates[1:]):
        gap=(dt.date.fromisoformat(b)-dt.date.fromisoformat(a)).days
        if gap>10:gaps.append(dict(previous=a,next=b,natural_days=gap,classification='待与交易所休市公告核对；不自动当缺失'))
    return errors,gaps

def fetch(symbol,name,cutoff):
    import akshare as ak
    rawdir=ROOT/'data/raw';rawdir.mkdir(exist_ok=True)
    path=rawdir/(name+'_daily_raw.csv');old=read_rows(path)
    frame=ak.stock_zh_index_daily(symbol=symbol)
    # The Sina historical endpoint returns full history, so incremental means append-only storage.
    rows=[]
    for record in frame.to_dict('records'):
        day=str(record['date'])[:10]
        if day>'2026-11-04' or day>cutoff:continue
        rows.append(dict(date=day,**{k:float(record[k]) for k in FIELDS[1:]}))
    errors,gaps=quality(rows)
    if errors:raise ValueError(errors[:10])
    stamp=dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    snapshot=rawdir/(name+'_'+stamp+'.csv')
    with snapshot.open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows(rows)
    oldmap={r['date']:r for r in old}
    revisions=[r['date'] for r in rows if r['date'] in oldmap and any(abs(r[k]-oldmap[r['date']][k])>1e-8 for k in FIELDS[1:])]
    if revisions:raise ValueError(f'源数据历史修订，保留快照但不静默合并：{revisions[:10]}')
    new=[r for r in rows if not old or r['date']>old[-1]['date']]
    with path.open('a' if old else 'x',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS)
        if not old:w.writeheader()
        w.writerows(new)
    combined=old+new
    payload=[[r['date'],r['open'],r['close'],r['low'],r['high'],r['volume']] for r in combined if r['date']>='1997-01-01']
    label='sse' if symbol=='sh000001' else 'csi300'
    (ROOT/f'data/kline_{label}.json').write_text(json.dumps(payload,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    result=dict(symbol=symbol,source=f'AKShare {ak.__version__} stock_zh_index_daily / Sina',fetched_at=stamp,start=combined[0]['date'],end=combined[-1]['date'],rows=len(combined),web_rows=len(payload),added=len(new),snapshot=str(snapshot.relative_to(ROOT)),sha256=hashlib.sha256(snapshot.read_bytes()).hexdigest(),errors=errors,long_gaps=gaps,volume_unit='Sina指数接口原始成交量单位，未换算；网页按原始量显示')
    with (rawdir/'FETCH_LOG.md').open('a',encoding='utf-8') as f:f.write('\n```json\n'+json.dumps(result,ensure_ascii=False,indent=2)+'\n```\n')
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--cutoff',default='2026-11-04');args=p.parse_args()
    reports=[]
    for sym,name in [('sh000001','sse_composite'),('sh000300','csi300')]:
        reports.append(fetch(sym,name,args.cutoff))
    (ROOT/'data/quality_report.json').write_text(json.dumps(reports,ensure_ascii=False,indent=2),encoding='utf-8')
    (ROOT/'data/quality_report.md').write_text('# 行情质量检查\n\n点位为指数价格，不复权，不含股息。原始数据只追加，完整抓取快照另外保留。Sina接口不支持起日参数，网络返回全历史，存储仅追加最新日期。\n\n'+ '\n\n'.join(f"## {r['symbol']}\n\n{r['start']}至{r['end']}，{r['rows']}行；网页{r['web_rows']}行。质量错误{len(r['errors'])}项；超过10自然日间隔{len(r['long_gaps'])}项，详见JSON。\n\n来源：{r['source']}。成交量单位未自行推定。" for r in reports),encoding='utf-8')
    print(json.dumps([{k:r[k] for k in ['symbol','start','end','rows','added']} for r in reports],ensure_ascii=False))
if __name__=='__main__':main()
