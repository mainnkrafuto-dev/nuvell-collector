"""Owner-triggered, bounded delta collection from BWIKI & GameWith.
No image downloads, guessed IDs, writes to the published catalog or auto-retry.
"""
import argparse
import json
import re
import time
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

from source_access import BWIKI, GAMEWITH, Network, PolicyStop, scope_url
from source_html_extract import (parse_document, icon_labels, extract_bwiki,
                                 extract_gamewith, corroborate_maximums, text)
from source_discovery_plan import plan
from source_normalize import adapt_batch
from source_merge import merge, norm_name
from source_review_bridge import read, review
from source_detail_projection import project_batch

BW_INDEX = 'https://' + BWIKI + '/gwdz/弹珠全图鉴'
GW_INDEX = 'https://' + GAMEWITH + '/article/show/284'
MAX_BW = 4
MAX_GW = 3


def canonical_gamewith(url):
    u=urlsplit(url)
    if u.netloc == 'モンスターストライク.gamewith.jp':
        return url.replace('://モンスターストライク.gamewith.jp/', '://'+GAMEWITH+'/', 1)
    return url


def page_url(raw, base, host):
    try:
        h, u = scope_url(canonical_gamewith(urljoin(base, raw)))
        if h != host:
            return None
        if h == BWIKI and (':' in unquote(urlsplit(u).path).split('/')[-1]
                           or u == scope_url(BW_INDEX)[1]):
            return None
        if h == GAMEWITH and u == GW_INDEX:
            return None
        return u
    except (PolicyStop, TypeError, ValueError):
        return None


def bw_index(body):
    """Accept only a single Q-number image explicitly inside a detail link.
    Absence of server-rendered links is an unknown index, never 'no updates'.
    """
    doc = parse_document(body, BW_INDEX, BWIKI)
    rows = []
    for a in doc.xpath('//a[@href][.//img]'):
        url = page_url(a.get('href'), BW_INDEX, BWIKI)
        if not url:
            continue
        nos = {int(m[1]) for img in a.xpath('.//img') for label in icon_labels(img)
               if (m := re.fullmatch(r'Q([1-9][0-9]*)', label, re.I))}
        if len(nos) == 1:
            rows.append({'dexNo': next(iter(nos)), 'source_url': url})
    return rows


def gw_index(body):
    doc = parse_document(body, GW_INDEX, GAMEWITH)
    root = doc.xpath('//*[@id="article-body"]')
    if len(root) != 1:
        return {}
    links = {}
    for a in root[0].xpath('.//a[@href]'):
        url = page_url(a.get('href'), GW_INDEX, GAMEWITH)
        name = text(a)
        if url and name and len(name) <= 100:
            try:
                links.setdefault(norm_name(name), set()).add(url)
            except ValueError:
                pass
    return links


def explicit_urls(values, host, maximum):
    result = []
    for raw in values.split():
        # No relative URLs in user input; do not convert unapproved hosts.
        h, url = scope_url(canonical_gamewith(raw))
        if h != host or not page_url(url, url, host):
            raise ValueError('unexpected detail-page URL: ' + raw)
        if url not in result:
            result.append(url)
    if len(result) > maximum:
        raise ValueError('too many explicit detail pages')
    return result


def collect(net, manifest, bw_urls=(), gw_urls=()):
    pages = []
    blocked = set()
    raw = {'bwiki': [], 'gamewith': []}
    known = set(manifest['activeDexNos']) | set(manifest['historicalDexNos'])
    frontier = None
    todo = {}

    def get(url, parser, kind, expected=None):
        host, url = scope_url(url)
        if host in blocked:
            pages.append({'url': url, 'kind': kind, 'status': 'host_stopped'})
            return None
        try:
            body = net.fetch(url)
        except PolicyStop as exc:
            blocked.add(host)
            pages.append({'url': url, 'kind': kind, 'status': 'stopped', 'reason': str(exc)})
            return None
        try:
            data = parser(body)
            if kind == 'detail':
                rows = data['characters']
                found = {r.get('dexNo') for r in rows}
                if data['errors'] or not rows or (expected and not expected <= found):
                    pages.append({'url': url, 'kind': kind, 'status': 'needs_review',
                                  'errors': data['errors'], 'expectedDexNos': sorted(expected or []),
                                  'foundDexNos': sorted(n for n in found if n is not None)})
                    return None
            elif not data:
                pages.append({'url': url, 'kind': kind, 'status': 'index_unverified'})
                return None
            pages.append({'url': url, 'kind': kind, 'status': 'parsed'})
            return data
        except (ValueError, UnicodeError) as exc:
            pages.append({'url': url, 'kind': kind, 'status': 'parse_error', 'reason': str(exc)[:160]})
            return None

    if bw_urls:
        todo = {url: set() for url in bw_urls}
    else:
        rows = get(BW_INDEX, bw_index, 'index')
        if rows:
            frontier = plan(manifest, rows)
            for row in frontier['detailPageCandidates']:
                if row['priority'] == 'new':
                    todo[row['source_url']] = {n for n in row['observedDexNos'] if n not in known}
    selected = list(todo)[:MAX_BW]
    deferred = list(todo)[MAX_BW:]
    for url in selected:
        data = get(url, lambda body: extract_bwiki(body, url), 'detail', todo[url])
        if data:
            raw['bwiki'].extend(data['characters'])

    # GameWith article numbers are not dex numbers. Use exact independently
    # observed Japanese label only to select an article, then match full
    # name + form + attribute in the existing merge.
    unmatched = []
    if gw_urls:
        chosen = list(gw_urls)
    elif any(r['dexNo'] not in known for r in raw['bwiki']):
        links = get(GW_INDEX, gw_index, 'index') or {}
        chosen = []
        for row in raw['bwiki']:
            try:
                matches = links.get(norm_name(row['name_ja']), set())
            except ValueError:
                matches = set()
            if len(matches) == 1:
                url = next(iter(matches))
                if url not in chosen:
                    chosen.append(url)
            elif row['dexNo'] not in known:
                unmatched.append({'dexNo': row['dexNo'], 'name': row['name_ja'],
                                  'reason': 'no unique exact GameWith index label'})
    else:
        chosen = []
    deferred += chosen[MAX_GW:]
    for url in chosen[:MAX_GW]:
        data = get(url, lambda body: extract_gamewith(body, url), 'detail')
        if data:
            raw['gamewith'].extend(data['characters'])
    return {'mode': 'manual_delta_review', 'publishable': False,
            'indexCoverageComplete': False, 'pages': pages,
            'deferredPages': deferred, 'unmatchedGameWithLabels': unmatched,
            'frontier': frontier, 'extracted': raw, 'assetsFetched': False,
            'requests': net.requests, 'contentRequests': net.content_requests}


def stage(report, manifest, published):
    raw = report['extracted']
    corroborate_maximums(raw['bwiki'], raw['gamewith'])
    b = adapt_batch('bwiki', {'characters': raw['bwiki']})
    g = adapt_batch('gamewith', {'characters': raw['gamewith']})
    combined = merge(b['characters']+b['rejectedIdentityRows'],
                     g['characters']+g['rejectedIdentityRows'])
    combined['normalizationErrors'] = {'bwiki': b['normalizationErrors'], 'gamewith': g['normalizationErrors']}
    bridge = review(manifest, published, combined, [])
    return combined, bridge


def save(path, value):
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    temp.replace(path)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--state', type=Path, required=True)
    p.add_argument('--catalog', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--bwiki', default='')
    p.add_argument('--gamewith', default='')
    args = p.parse_args()
    if not args.state.is_file():
        raise SystemExit('persisted access checkpoint required')
    bw = explicit_urls(args.bwiki, BWIKI, MAX_BW)
    gw = explicit_urls(args.gamewith, GAMEWITH, MAX_GW)
    manifest = read(args.catalog/'manifest.json')
    published = [row for path in sorted((args.catalog/'details').glob('*.json'))
                 for row in read(path)['characters']]
    review(manifest, published, {'mode':'offline_source_review','publishable':False,'characters':[]}, [])
    args.output.mkdir(parents=True, exist_ok=False)
    net = Network(('bwiki', 'gamewith'), args.state, deadline=time.time()+660)
    report = collect(net, manifest, bw, gw)
    save(args.output/'extraction.json', report)
    merged, bridge = stage(report, manifest, published)
    save(args.output/'merged.json', merged)
    save(args.output/'bridge.json', bridge)
    save(args.output/'detail-projection.json', project_batch(merged))
    known = set(manifest['activeDexNos']) | set(manifest['historicalDexNos'])
    observed = sorted({r['dexNo'] for r in report['extracted']['bwiki']} - known)
    candidates = sorted({r['dexNo'] for r in merged['characters']} - known)
    summary = {k:v for k,v in report.items() if k not in ('extracted','frontier')}
    summary.update(observedNewDexNos=observed, stagedNewDexNos=candidates,
                   preservedActiveCount=len(bridge['preservedActiveDexNos']),
                   preservedHistoricalCount=len(bridge['preservedHistoricalDexNos']),
                   normalizationErrors=merged['normalizationErrors'],
                   review=bridge['candidateReview'], upstreamReview=merged['review'],
                   status='review' if observed or candidates else 'index_or_update_unconfirmed',
                   updatedAt=time.time())
    save(args.output/'summary.json', summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
