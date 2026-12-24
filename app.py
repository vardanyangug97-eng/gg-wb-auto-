import os
import re
import hmac
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed
from flask import Flask, request, render_template_string

app = Flask(__name__)
app.json.ensure_ascii = False
app.config['MAX_CONTENT_LENGTH'] = 65536
PAGE = '''<!doctype html><html lang="hy"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>GG Group WB</title><style>body{font:17px system-ui;background:#f4f2f7;color:#222}main{max-width:720px;margin:auto;padding:20px;background:white;border-radius:16px}textarea,select,input,button{box-sizing:border-box;width:100%;padding:12px;margin:8px 0;font:inherit}button{background:#7935ae;color:white;border:0;border-radius:8px}article{border:1px solid #ddd;padding:16px;margin:16px 0;border-radius:12px}img{width:120px;max-width:100%;border-radius:8px}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><main><h1>GG Group</h1><form method="post"><label>Վաճառող</label><select name="seller"><option value="GURGEN" {% if seller=='GURGEN' %}selected{% endif %}>Գուրգեն</option><option value="NONA" {% if seller=='NONA' %}selected{% endif %}>Նոնա</option></select><label>Արտիկուլ — շտրիխկոդեր</label><textarea name="items" rows="8" required>{{items}}</textarea><label>Գնի ավելացում (%)</label><input name="markup" type="number" min="0" max="1000" value="{{markup}}"><button name="action" value="preview">Ապրանքների նախադիտում</button><button name="action" value="check">Ստուգել ցուցակը</button><button name="action" value="api">Ստուգել նաև WB API կապը</button></form>{% for msg in messages %}<p>{{msg}}</p>{% endfor %}{% for p in products %}<article><h2>{{p.nm}} — {{p.title}}</h2><p>Շտրիխկոդեր՝ {{p.codes|join(', ')}}</p>{% if p.error %}<p>{{p.error}}</p>{% else %}<img src="{{p.image}}" alt="Ապրանքի նկար" loading="lazy"><p>Բրենդ՝ դատարկ (նախադիտում)</p><p>Կատեգորիա՝ {{p.subject}}</p><p>{{p.description}}</p><p>{{p.contents}}</p><pre>{{p.options}}</pre><p>Գին՝ դեռ չի ստացվել։ Ավելացում՝ {{markup}}%</p><p>Քաշը և չափերը ստուգել ըստ բնութագրերի։</p><a href="{{p.url}}">Աղբյուրի տվյալներ</a>{% endif %}</article>{% endfor %}<p>Այս տարբերակը քարտեր չի հրապարակում։</p></main></html>'''

@app.before_request
def auth():
    password = os.getenv('APP_PASSWORD')
    if not password:
        return 'Set APP_PASSWORD before running', 503
    a = request.authorization
    if not a or not hmac.compare_digest((a.username or '').encode(), b'gg') or not hmac.compare_digest((a.password or '').encode(), password.encode()):
        return 'Login required', 401, {'WWW-Authenticate': 'Basic realm="GG Group"'}

def parse(items):
    rows, errors, seen = [], [], set()
    for i, line in enumerate(items.splitlines(), 1):
        if not line.strip():
            continue
        m = re.fullmatch(r'\s*(\d{1,12})\s*[-–—]+\s*(\d+(?:\s*,\s*\d+)*)\s*', line)
        if not m:
            errors.append(f'Տող {i}: սխալ ձևաչափ')
            continue
        codes = [x.strip() for x in m[2].split(',')]
        if any(not 8 <= len(c) <= 14 for c in codes) or len(set(codes)) != len(codes) or seen.intersection(codes):
            errors.append(f'Տող {i}: սխալ կամ կրկնվող շտրիխկոդ')
            continue
        seen.update(codes)
        rows.append((m[1], codes))
    return rows, errors

def fetch_product(nm):
    nm = int(nm)
    def check(i):
        base = f'https://basket-{i:02d}.wbbasket.ru/vol{nm//100000}/part{nm//1000}/{nm}'
        url = base + '/info/ru/card.json'
        try:
            r = requests.get(url, timeout=(2, 3))
            if r.ok:
                data = r.json()
                if isinstance(data, dict) and data.get('imt_name'):
                    return {'url': url, 'base': base, 'data': data}
        except (requests.RequestException, ValueError):
            pass
        return None
    pool = ThreadPoolExecutor(max_workers=12)
    futures = [pool.submit(check, i) for i in range(1, 51)]
    try:
        for future in as_completed(futures, timeout=15):
            result = future.result()
            if result:
                return result
    except TimeoutError:
        pass
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return None

def preview(row):
    nm, codes = row
    result = fetch_product(nm)
    if not result:
        return dict(nm=nm, codes=codes, title='', error='Ապրանքի տվյալները չգտնվեցին։')
    d = result['data']
    return dict(nm=nm, codes=codes, title=d.get('imt_name', ''), description=d.get('description', ''), contents=d.get('contents', ''), subject=(d.get('data') or {}).get('subject_id', ''), options=app.json.dumps(d.get('options', []), indent=2), image=result['base']+'/images/big/1.webp', url=result['url'])

@app.route('/', methods=['GET', 'POST'])
def home():
    items = request.form.get('items', '')
    seller = request.form.get('seller', 'GURGEN')
    markup = request.form.get('markup', '10')
    messages, products = [], []
    if request.method == 'POST':
        if seller not in ('GURGEN', 'NONA'):
            return 'Invalid seller', 400
        if not markup.isdigit() or not 0 <= int(markup) <= 1000:
            return 'Invalid markup', 400
        rows, errors = parse(items)
        messages = errors + [f'Ստուգված տողեր՝ {len(rows)}']
        action = request.form.get('action')
        if action == 'preview':
            if len(rows) > 3:
                messages.append('Փորձնական տարբերակում միաժամանակ առավելագույնը 3 ապրանք։')
            elif not errors:
                with ThreadPoolExecutor(max_workers=3) as pool:
                    products = list(pool.map(preview, rows))
        else:
            messages += [f'{a}: {", ".join(b)}' for a, b in rows]
        if action == 'api':
            token = os.getenv('WB_TOKEN_' + seller)
            if not token:
                messages.append('API Token-ը դեռ կարգավորված չէ։')
            else:
                try:
                    r = requests.get('https://content-api.wildberries.ru/ping', headers={'Authorization': token}, timeout=15)
                    messages.append(f'WB API HTTP {r.status_code}')
                except requests.RequestException:
                    messages.append('WB API կապի սխալ')
    return render_template_string(PAGE, items=items, seller=seller, markup=markup, messages=messages, products=products)

@app.route('/test-product/<int:nm>')
def test_product(nm):
    result = fetch_product(nm)
    if result:
        return render_template_string('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><h2>Ապրանքի տվյալներ</h2><p>{{url}}</p><pre style="white-space:pre-wrap;overflow-wrap:anywhere">{{data}}</pre>', url=result['url'], data=app.json.dumps(result['data'], indent=2))
    return {'error': 'Product data not found'}, 404

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.getenv('PORT', '8000')))
