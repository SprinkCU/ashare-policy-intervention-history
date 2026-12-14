"""Validate the canonical event database; exit nonzero on any error."""
import argparse
import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = {'A_direct_funds', 'B_liquidity', 'C_trading_rules', 'D_long_term_funds', 'E_tax_fee', 'F_buyback_increase', 'G_confidence_regulation', 'H_macro_indirect'}
STATUSES = {'confirmed_executed', 'confirmed_issued', 'plan_only', 'media_only', 'disputed', 'unverifiable'}
REQUIRED = 'event_id announce_date announce_timing effective_date era short_title full_title one_line_summary issuer issuer_type category importance background measures official_text_summary execution_evidence explicit_stabilize_goal verification_status official_source news_sources conflicts analyst_note last_checked'.split()

def date_ok(value):
    try:
        return isinstance(value, str) and bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}', value)) and dt.date.fromisoformat(value) is not None
    except ValueError:
        return False

def url_ok(value):
    return isinstance(value, str) and urlparse(value).scheme in ('http', 'https') and bool(urlparse(value).netloc)

def validate(events):
    errors, ids, measure_ids = [], set(), set()
    if not isinstance(events, list):
        return ['根对象必须是数组']
    for i, e in enumerate(events):
        label = f'第{i+1}条'
        def check(ok, message):
            if not ok:
                errors.append(f'{label}: {message}')
        if not isinstance(e, dict):
            check(False, '事件必须为对象')
            continue
        check(all(k in e for k in REQUIRED), '缺少必填字段')
        eid = e.get('event_id')
        check(isinstance(eid, str) and bool(re.fullmatch(r'E\d{8}-\d{2,}', eid)), 'event_id格式错误')
        if isinstance(eid, str):
            check(eid not in ids, 'event_id重复')
            ids.add(eid)
        for key in ('announce_date', 'last_checked'):
            check(date_ok(e.get(key)), f'{key}日期无效')
        if date_ok(e.get('announce_date')):
            check('1997-01-01' <= e['announce_date'] <= '2026-11-04', '公告日期超出研究范围')
            if isinstance(eid, str):
                check(eid[1:9] == e['announce_date'].replace('-', ''), 'ID与公告日期不一致')
        check(e.get('effective_date') is None or date_ok(e.get('effective_date')), '实施日期无效')
        for key in ('era', 'short_title', 'full_title', 'one_line_summary', 'background', 'official_text_summary', 'execution_evidence'):
            check(isinstance(e.get(key), str) and bool(e[key].strip()), f'{key}不能为空')
        check(isinstance(e.get('short_title'), str) and len(e['short_title']) <= 15, '短标题超过15字')
        check(isinstance(e.get('one_line_summary'), str) and len(e['one_line_summary']) <= 40, '摘要超过40字')
        check(e.get('announce_timing') in ('pre_market', 'intraday', 'post_market', 'unknown'), '公布时点枚举错误')
        check(e.get('issuer_type') in ('政府机关', '监管机构', '交易所', '自律组织', '国有金融企业', '国有资本运营公司', '市场化机构', '新闻媒体', '党内机构', '国家权力机关'), '主体类型错误')
        check(type(e.get('importance')) is int and e['importance'] in (1, 2, 3), '重要性必须为1/2/3')
        check(isinstance(e.get('verification_status'), str) and e['verification_status'] in STATUSES, '核验状态错误')
        check(e.get('explicit_stabilize_goal') in ('yes', 'no', 'disputed'), '稳定目标枚举错误')
        check(isinstance(e.get('issuer'), list) and bool(e['issuer']) and all(isinstance(x, str) and x.strip() for x in e['issuer']), '发布主体数组无效')
        cats = e.get('category')
        check(isinstance(cats, list) and bool(cats) and all(isinstance(x, str) and x in CATEGORIES for x in cats), '分类数组无效')
        source = e.get('official_source')
        official = isinstance(source, dict) and bool(source.get('title')) and url_ok(source.get('url')) and date_ok(source.get('accessed_at'))
        if e.get('verification_status') in ('confirmed_executed', 'confirmed_issued'):
            check(official, '已官方核验必须有标题、有效URL和访问日期')
            if official:
                host=urlparse(source['url']).hostname or ''
                institution=host.endswith('.gov.cn') or any(host==d or host.endswith('.'+d) for d in ('sse.com.cn','szse.cn','cffex.com.cn','bankofchina.com','boc.cn','huijin-inv.cn','china-inv.cn','csf.com.cn','sac.net.cn','crhc.cn','cctgroup.com.cn'))
                reprint='转载' in source.get('access_basis','') and any(host==d or host.endswith('.'+d) for d in ('cnr.cn','xinhuanet.com','people.com.cn','yicai.com'))
                transcript=source.get('source_kind')=='official_statement_transcript' and (host=='xinhuanet.com' or host.endswith('.xinhuanet.com')) and '采访全文' in source.get('access_basis','')
                check(institution or reprint or transcript, '确认状态须有机构官网或明确标注的认可权威转载/官方表态采访全文来源')
        if e.get('verification_status') == 'confirmed_executed':
            check(e.get('execution_evidence') not in (None, '', '未找到执行证据'), '确认执行必须有执行证据')
        for key in ('conflicts', 'analyst_note'):
            check(e.get(key) is None or isinstance(e.get(key), str), f'{key}必须为字符串或null')
        if e.get('analyst_note'):
            check('推断' in e['analyst_note'], '分析备注必须标注推断')
        measures = e.get('measures')
        check(isinstance(measures, list) and bool(measures), '措施不能为空')
        for m in measures if isinstance(measures, list) else []:
            if not isinstance(m, dict):
                check(False, '措施必须为对象')
                continue
            mid = m.get('measure_id')
            check(isinstance(mid, str) and mid.startswith(str(eid)+'-M') and mid not in measure_ids, '措施ID无效或重复')
            if isinstance(mid, str):
                measure_ids.add(mid)
            check(isinstance(m.get('description'), str) and bool(m['description'].strip()), '措施描述缺失')
            check('amount' in m and (m['amount'] is None or isinstance(m['amount'], str)), '金额必须为字符串或null')
            check(m.get('amount_nature') in ('plan', 'quota', 'actual', 'unknown'), '金额性质错误')
            check(m.get('direct_buy_stock_or_etf') in ('yes', 'no', 'unknown'), '直接买入枚举错误')
        news = e.get('news_sources')
        check(isinstance(news, list), '新闻来源必须为数组')
        if e.get('verification_status') == 'media_only':check(isinstance(news,list) and bool(news), '仅媒体状态必须有新闻来源')
        if e.get('verification_status') == 'disputed':check(bool(e.get('conflicts')), '争议状态必须说明冲突')
        for n in news if isinstance(news, list) else []:
            if not isinstance(n, dict):
                check(False, '新闻来源必须为对象')
                continue
            check(all(k in n for k in ('title', 'outlet', 'published_at', 'url', 'archive_url', 'excerpt', 'is_contemporaneous', 'is_original_report')), '新闻字段缺失')
            check(url_ok(n.get('url')), '新闻URL无效')
            check(date_ok(n.get('published_at')), '新闻日期须为YYYY-MM-DD')
            check(isinstance(n.get('excerpt'), str) and len(n['excerpt']) <= 30, '摘录超过30字或缺失')
            check(type(n.get('is_contemporaneous')) is bool and type(n.get('is_original_report')) is bool, '新闻布尔标记无效')
            if date_ok(n.get('published_at')) and date_ok(e.get('announce_date')):
                delta = (dt.date.fromisoformat(n['published_at'])-dt.date.fromisoformat(e['announce_date'])).days
                check(n.get('is_contemporaneous') == (0 <= delta <= 7), '同期标记与7天规则不符')
    return errors

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', nargs='?', type=Path, default=ROOT/'data/events.json')
    args = parser.parse_args()
    try:
        events = json.loads(args.path.read_text(encoding='utf-8-sig'))
        errors = validate(events)
    except (OSError, ValueError) as exc:
        errors = [str(exc)]
    for error in errors:
        print(error)
    if errors:
        return 1
    print(f'校验通过：{len(events)}条事件。结构校验不替代来源真实性核验。')
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
