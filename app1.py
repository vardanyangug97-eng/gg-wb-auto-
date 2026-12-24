import os
import re
import hmac
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed
from flask import Flask, request, render_template_string

app = Flask(__name__)
app.json.ensure_ascii = False
PAGE = '''<!doctype html><html lang="hy"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>GG Group WB</title><style>body{font:17px system-ui;background:#f4f2f7;color:#222}main{max-width:720px;margin:auto;padding:20px;background:white;border-radius:16px}textarea,select,input,button{box-sizing:border-box;width:100%;padding:12px;margin:8px 0;font:inherit}button{background:#7935ae;color:white;border:0;border-radius:8px}pre{white-space:pre-wrap;overflow-wrap:anywhere}article{border-top:1px solid #ddd;padding:16px 0}img{width:30%;vertical-align:top;margin:1%}small{color:#555}</style><main><h1>GG Group</h1><form method="post"><label>Վաճառող</label><select name="seller"><option value="GURGEN" {% if seller=='GURGEN' %}selected{% endif %}>Գուրգեն</option><option value="NONA" {% if seller=='NONA' %}selected{% endif %}>Նոնա</option></select><label>Արտիկուլ — շտրիխկոդեր</label><textarea name="items" rows="8" required>{{items}}</textarea><label>Գնի ավելացում (%)</label><input name="markup" type="number" min="0" max="1000" value="{{markup}}"><button>Ստուգել ցուցակը</button><button name="action" value="api">Ստուգել նաև WB API կապը</button><button name="action" value="import">Ներմուծել ապրանքները</button></form>{% for msg in messages %}<p>{{msg}}</p>{% endfor %}{% for p in products %}<article><h2>{{p.title}}</h2><p>Արտիկուլ՝ {{p.nm}} | {{p.codes}}</p>{% if p.error %}<p>{{p.error}}</p>{% else %}<p>Категория: {{p.subject}}</p><p>{{p.description}}</p><p>Комплектация: {{p.contents}}</p>{% for o in p.options %}<p>{{o.name}}: {{o.value}}</p>{% endfor %}{% for url in p.images %}<img src="{{url}}" loading="lazy" onerror="this.hidden=true">{% endfor %}<p><small>Գինը, քաշը և փաթեթի չափերը դեռ չեն հաստատվել։</small></p><details><summary>Ամբողջական տվյալներ</summary><pre>{{p.raw}}</pre></details>{% endif %}</article>{% endfor %}<p>Այս տարբերակը քարտեր չի հրապարակում։</p></main></html>'''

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
        try:
            r = requests.get(base + '/info/ru/card.json', timeout=3)
            if r.ok:
                data = r.json()
                if isinstance(data, dict) and data.get('imt_name'):
                    return base, data
        except (requests.RequestException, ValueError):
            pass
        return None
    with ThreadPoolExecutor(max_workers=16) as pool:
        futures = [pool.submit(check, i) for i in range(1, 51)]
        for f in as_completed(futures):
            result = f.result()
            if result:
                for pending in futures:
                    pending.cancel()
                return result
    return None

def preview(row):
    nm, codes = row
    p = dict(nm=nm, codes=', '.join(codes), title=nm)
    result = fetch_product(nm)
    if not result:
        return dict(p, error='Ապրանքի տվյալները չեն գտնվել։')
    base, d = result
    media = d.get('media') or {}
    try:
        count = min(30, max(0, int(media.get('photo_count', 0))))
    except (ValueError, TypeError, AttributeError):
        count = 0
    return dict(p, title=d.get('imt_name'), subject=(d.get('data') or {}).get('subject_id'), description=d.get('description', ''), contents=d.get('contents', ''), options=[o for o in (d.get('options') or []) if isinstance(o, dict)], images=[f'{base}/images/big/{i}.webp' for i in range(1, count+1)], raw=app.json.dumps(d, indent=2))

@app.route('/', methods=['GET', 'POST'])
def home():
    items = request.form.get('items', '')
    seller = request.form.get('seller', 'GURGEN')
    markup = request.form.get('markup', '10')
    messages, products = [], []
    if request.method == 'POST':
        if seller not in ('GURGEN', 'NONA'):
            return 'Invalid seller', 400
        rows, errors = parse(items)
        messages = errors + [f'Ստուգված տողեր՝ {len(rows)}'] + [f'{a}: {", ".join(b)}' for a, b in rows]
        if request.form.get('action') == 'api':
            token = os.getenv('WB_TOKEN_' + seller)
            if not token:
                messages.append('API Token-ը դեռ կարգավորված չէ։')
            else:
                try:
                    r = requests.get('https://content-api.wildberries.ru/ping', headers={'Authorization': token}, timeout=15)
                    messages.append(f'WB API HTTP {r.status_code}')
                except requests.RequestException:
                    messages.append('WB API կապի սխալ')
        elif request.form.get('action') == 'import':
            if len(rows) > 3:
                messages.append('Փորձնական տարբերակ՝ առավելագույնը 3 ապրանք միաժամանակ։')
            elif not errors:
                with ThreadPoolExecutor(max_workers=3) as pool:
                    products = list(pool.map(preview, rows))
    return render_template_string(PAGE, items=items, seller=seller, markup=markup, messages=messages, products=products)

@app.route('/test-product/<int:nm>')
def test_product(nm):
    result = fetch_product(nm)
    if result:
        base, data = result
        return render_template_string('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><h2>Ապրանքի տվյալներ</h2><p>{{url}}</p><pre style="white-space:pre-wrap;overflow-wrap:anywhere">{{data}}</pre>', url=base+'/info/ru/card.json', data=app.json.dumps(data, indent=2))
    return {'error': 'Product data not found'}, 404

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.getenv('PORT', '8000')))
