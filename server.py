#!/usr/bin/env python3
"""«Тайный Санта» для сотрудников Профис.

Офлайн-сайт на чистой стандартной библиотеке Python: анкета участника,
личные ссылки, жеребьёвка без самоподарков, админка организатора.

Запуск:
    python3 server.py                 # 127.0.0.1:8080
    python3 server.py --host 0.0.0.0  # доступ из локальной сети
Ключ организатора печатается при старте и лежит в data/admin_key.txt.
"""

import argparse
import csv
import html
import io
import json
import os
import secrets
import sys
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "santa.json")
KEY_PATH = os.path.join(DATA_DIR, "admin_key.txt")
LOCK = threading.Lock()

COMPANY = "Профис"
EVENT = "Тайный Санта · Новый год 2027"


# ---------------------------------------------------------------- данные

def now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def load_db() -> dict:
    if not os.path.exists(DB_PATH):
        return {"participants": [], "draw": None}
    try:
        with open(DB_PATH, "r", encoding="utf-8") as f:
            db = json.load(f)
    except (OSError, ValueError):
        return {"participants": [], "draw": None}
    db.setdefault("participants", [])
    db.setdefault("draw", None)
    return db


def save_db(db: dict) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = DB_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)
    os.replace(tmp, DB_PATH)


def admin_key() -> str:
    os.makedirs(DATA_DIR, exist_ok=True)
    if os.path.exists(KEY_PATH):
        with open(KEY_PATH, "r", encoding="utf-8") as f:
            key = f.read().strip()
        if key:
            return key
    key = secrets.token_urlsafe(12)
    with open(KEY_PATH, "w", encoding="utf-8") as f:
        f.write(key + "\n")
    os.chmod(KEY_PATH, 0o600)
    return key


def esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def norm_name(name: str) -> str:
    return " ".join(name.lower().split())


def by_token(db: dict, token: str):
    for p in db["participants"]:
        if secrets.compare_digest(p["token"], token):
            return p
    return None


def by_id(db: dict, pid: str):
    for p in db["participants"]:
        if p["id"] == pid:
            return p
    return None


def clean_fields(data: dict) -> dict:
    def clean(value, limit):
        return " ".join(str(value or "").split())[:limit]

    return {
        "name": clean(data.get("name"), 120),
        "size": clean(data.get("size"), 200),
        "interests": clean(data.get("interests"), 600),
        "joy": clean(data.get("joy"), 600),
        "no": clean(data.get("no"), 600),
        "jokes": "fun" if data.get("jokes") == "fun" else "neutral",
    }


def sattolo(ids: list) -> list:
    """Перестановка одним циклом: никто не дарит сам себе (n >= 2)."""
    a = list(ids)
    for i in range(len(a) - 1, 0, -1):
        j = secrets.randbelow(i)
        a[i], a[j] = a[j], a[i]
    return a


# ---------------------------------------------------------------- вёрстка

CSS = """
:root{
  --paper:#fbf6ec; --ink:#1d2b26; --muted:#6b7a72;
  --green:#14503c; --green-2:#1d6b4f; --red:#a83a32;
  --gold:#c8a24a; --line:#e3d7c2; --card:#fffdf8;
}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{
  margin:0; background:var(--paper); color:var(--ink);
  font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;
  background-image:
    radial-gradient(circle at 12% -10%, rgba(200,162,74,.16), transparent 45%),
    radial-gradient(circle at 88% -6%, rgba(20,80,60,.13), transparent 40%);
  background-repeat:no-repeat;
}
a{color:var(--green-2)}
.wrap{max-width:760px;margin:0 auto;padding:0 18px 64px}
.top{display:flex;align-items:center;gap:12px;padding:22px 0 6px}
.logo{
  width:44px;height:44px;border-radius:12px;flex:0 0 auto;
  background:var(--green);color:#fff;display:flex;align-items:center;justify-content:center;
  font:700 22px/1 Georgia,serif;box-shadow:0 3px 10px rgba(20,80,60,.25)
}
.brand b{display:block;font:600 17px/1.2 -apple-system,"Segoe UI",Arial,sans-serif}
.brand span{font-size:13px;color:var(--muted)}
.hero{padding:18px 0 6px;border-bottom:1px dashed var(--line);margin-bottom:22px}
h1{font:600 30px/1.2 Georgia,"Times New Roman",serif;margin:0 0 6px;color:var(--green)}
.hero p{margin:0;color:var(--muted);font-style:italic}
.note{
  background:#fff8e8;border:1px solid #efe0bf;border-radius:12px;
  padding:12px 14px;font-size:14px;color:#6a5320;margin:18px 0
}
.card{
  background:var(--card);border:1px solid var(--line);border-radius:16px;
  padding:22px;box-shadow:0 1px 2px rgba(29,43,38,.05);margin:0 0 18px
}
.card h2{font:600 20px/1.3 Georgia,serif;margin:0 0 4px;color:var(--green)}
.card .sub{margin:0 0 16px;color:var(--muted);font-size:14px}
label.field{display:block;margin:0 0 16px}
label.field .lbl{
  display:block;font-weight:700;color:var(--green);font-size:15px;margin-bottom:5px
}
label.field .hint{font-weight:400;color:var(--muted);font-size:13px}
input[type=text],input[type=password],textarea{
  width:100%;padding:11px 13px;border:1px solid var(--line);border-radius:10px;
  background:#fff;font:inherit;color:var(--ink);outline:none
}
input[type=text]:focus,input[type=password]:focus,textarea:focus{
  border-color:var(--green-2);box-shadow:0 0 0 3px rgba(29,107,79,.13)
}
textarea{min-height:74px;resize:vertical}
.picks{display:grid;gap:10px;margin:2px 0 4px}
.pick{
  display:flex;gap:10px;align-items:flex-start;border:1px solid var(--line);
  border-radius:12px;padding:12px 14px;background:#fff;cursor:pointer;font-size:15px
}
.pick:has(input:checked){border-color:var(--green-2);background:#f2f8f4}
.pick input{margin-top:3px;accent-color:var(--green-2)}
.btn{
  display:inline-flex;align-items:center;justify-content:center;gap:8px;
  border:0;border-radius:11px;padding:13px 22px;font:600 16px/1 inherit;
  background:var(--green);color:#fff;cursor:pointer;text-decoration:none
}
.btn:hover{background:var(--green-2)}
.btn.small{padding:9px 14px;font-size:14px;border-radius:9px}
.btn.ghost{background:transparent;color:var(--green);border:1px solid var(--line)}
.btn.danger{background:var(--red)}
.btn[disabled]{opacity:.45;cursor:not-allowed}
.err{color:var(--red);font-size:14px;margin:10px 0 0;font-weight:600}
.ok{color:var(--green-2);font-size:14px;margin:10px 0 0;font-weight:600}
.mono{
  font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:14px;
  background:#f4efe4;border:1px dashed var(--line);border-radius:10px;
  padding:10px 12px;word-break:break-all
}
.answer{font-size:15px;margin:0 0 12px}
.answer b{display:block;color:var(--green);font-size:13px;text-transform:uppercase;letter-spacing:.04em;margin-bottom:2px}
.answer.no b{color:var(--red)}
.big{font:600 26px/1.25 Georgia,serif;color:var(--green);margin:2px 0 14px}
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{text-align:left;padding:9px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--muted);font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.04em}
td.name{font-weight:600}
.actions{display:flex;flex-wrap:wrap;gap:10px;margin-top:6px}
details{border-top:1px dashed var(--line);padding-top:10px;margin-top:10px;font-size:14px}
summary{cursor:pointer;color:var(--green-2);font-weight:600}
footer{margin-top:26px;color:var(--muted);font-size:13px;text-align:center}
.secret{background:#fff4e5;border:1px solid #f0d9b5;border-radius:12px;padding:12px 14px;font-size:14px}
@media (max-width:520px){
  h1{font-size:25px}
  .card{padding:18px;border-radius:14px}
  .wrap{padding:0 14px 48px}
}
"""

def page(title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="ru"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<style>{CSS}</style>
</head><body>
<div class="wrap">
  <div class="top">
    <div class="logo">П</div>
    <div class="brand"><b>{esc(COMPANY)}</b><span>{esc(EVENT)}</span></div>
  </div>
  {body}
  <footer>Локальный сайт · без облака · данные хранятся на этом сервере</footer>
</div>
</body></html>"""


def form_field(name, label, hint="", value="", required=False, multiline=False):
    star = ' <span style="color:var(--red)">*</span>' if required else ""
    req = " required" if required else ""
    hint_html = f' <span class="hint">({esc(hint)})</span>' if hint else ""
    if multiline:
        control = (f'<textarea name="{name}" id="{name}"{req}>{esc(value)}</textarea>')
    else:
        control = (f'<input type="text" name="{name}" id="{name}" value="{esc(value)}"{req}>')
    return (f'<label class="field"><span class="lbl">{esc(label)}{hint_html}{star}</span>'
            f'{control}</label>')


def index_page() -> str:
    body = f"""
  <div class="hero">
    <h1>Анкета «Тайный Санта»</h1>
    <p>Помоги Санте выбрать подарок</p>
  </div>

  <div class="note">
    Заполните анкету → получите <b>личную ссылку</b> → после жеребьёвки на ней
    появится имя коллеги, которому вы дарите. Ссылку не пересылайте: в ней тайна.
    <br><br>
    🍵 Совет: чай, какао и уютные напитки — беспроигрышный подарок, если сомневаетесь.
  </div>

  <form class="card" id="form" novalidate>
    <h2>Кто вы и что любите</h2>
    <p class="sub">Чем точнее ответы, тем удачнее подарок. Поля с <span style="color:var(--red)">*</span> обязательны.</p>
    {form_field("name", "ФИО", "как в списке сотрудников", required=True)}
    {form_field("size", "Размер", "если важно: одежда, обувь, кружка")}
    {form_field("interests", "Интересы / хобби", "2–3: книги, настолки, спорт, музыка, чай", multiline=True)}
    {form_field("joy", "Точно обрадуюсь", "кружка, чай, тапочки, уют, творчество", multiline=True)}
    {form_field("no", "Абсолютное «НЕТ»", "алкоголь, косметика, сладкое", multiline=True)}

    <label class="field">
      <span class="lbl">Сюрпризы и юмор в подарках</span>
      <span class="picks">
        <span class="pick"><input type="radio" name="jokes" value="fun" checked>
          <span>Да, конечно! Люблю неожиданное</span></span>
        <span class="pick"><input type="radio" name="jokes" value="neutral">
          <span>Лучше нейтральное и милое</span></span>
      </span>
    </label>

    <div class="actions">
      <button class="btn" type="submit" id="submit">Отправить анкету</button>
    </div>
    <p class="err" id="err" hidden></p>
  </form>

  <div class="card" id="done" hidden>
    <h2>Анкета сохранена 🎁</h2>
    <p class="sub">Это ваша личная страница. Сохраните ссылку — по ней вы увидите своего получателя после жеребьёвки.</p>
    <p class="mono" id="link"></p>
    <div class="actions">
      <a class="btn" id="open" href="#">Открыть мою страницу</a>
      <button class="btn ghost" type="button" id="copy">Скопировать ссылку</button>
    </div>
    <p class="ok" id="copied" hidden>Ссылка скопирована</p>
    <details>
      <summary>Хочу изменить ответы</summary>
      <p style="color:var(--muted)">Изменения — через организатора: он удалит анкету, после чего форму можно заполнить заново.</p>
    </details>
  </div>

<script>
const form = document.getElementById('form');
const err = document.getElementById('err');
form.addEventListener('submit', async (e) => {{
  e.preventDefault();
  err.hidden = true;
  const fd = new FormData(form);
  const data = {{}};
  for (const [k, v] of fd.entries()) data[k] = String(v).trim();
  const btn = document.getElementById('submit');
  btn.disabled = true; btn.textContent = 'Отправляем…';
  try {{
    const r = await fetch('/api/join', {{
      method: 'POST',
      headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify(data)
    }});
    const res = await r.json();
    if (!r.ok) throw new Error(res.error || 'Не получилось сохранить анкету');
    form.hidden = true;
    document.getElementById('done').hidden = false;
    const url = location.origin + res.link;
    document.getElementById('link').textContent = url;
    document.getElementById('open').href = res.link;
    document.getElementById('copy').onclick = async () => {{
      try {{ await navigator.clipboard.writeText(url); }}
      catch (e) {{ window.prompt('Скопируйте ссылку', url); }}
      document.getElementById('copied').hidden = false;
    }};
    window.scrollTo({{top: 0, behavior: 'smooth'}});
  }} catch (e) {{
    err.textContent = e.message;
    err.hidden = false;
    btn.disabled = false; btn.textContent = 'Отправить анкету';
  }}
}});
</script>"""
    return page("Анкета — Тайный Санта · Профис", body)


def edit_block(p: dict) -> str:
    jokes_fun = " checked" if p.get("jokes") == "fun" else ""
    jokes_neutral = "" if p.get("jokes") == "fun" else " checked"
    return f"""
  <div class="card">
    <details>
      <summary>Изменить мои ответы</summary>
      <form id="edit" style="margin-top:12px">
        {form_field("name", "ФИО", required=True, value=p.get("name", ""))}
        {form_field("size", "Размер", value=p.get("size", ""))}
        {form_field("interests", "Интересы / хобби", value=p.get("interests", ""), multiline=True)}
        {form_field("joy", "Точно обрадуюсь", value=p.get("joy", ""), multiline=True)}
        {form_field("no", "Абсолютное «НЕТ»", value=p.get("no", ""), multiline=True)}
        <label class="field">
          <span class="lbl">Сюрпризы и юмор в подарках</span>
          <span class="picks">
            <span class="pick"><input type="radio" name="jokes" value="fun"{jokes_fun}>
              <span>Да, конечно! Люблю неожиданное</span></span>
            <span class="pick"><input type="radio" name="jokes" value="neutral"{jokes_neutral}>
              <span>Лучше нейтральное и милое</span></span>
          </span>
        </label>
        <div class="actions"><button class="btn" type="submit">Сохранить изменения</button></div>
        <p class="err" id="edit-err" hidden></p>
        <p class="ok" id="edit-ok" hidden>Сохранено</p>
      </form>
    </details>
  </div>
<script>
document.getElementById('edit').addEventListener('submit', async (e) => {{
  e.preventDefault();
  const fd = new FormData(e.target);
  const data = {{token: {json.dumps(p['token'])}}};
  for (const [k, v] of fd.entries()) data[k] = String(v).trim();
  const err = document.getElementById('edit-err');
  const ok = document.getElementById('edit-ok');
  err.hidden = ok.hidden = true;
  try {{
    const r = await fetch('/api/update', {{
      method: 'POST', headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify(data)
    }});
    const res = await r.json();
    if (!r.ok) throw new Error(res.error || 'Не получилось сохранить');
    ok.hidden = false;
  }} catch (ex) {{ err.textContent = ex.message; err.hidden = false; }}
}});
</script>"""


def participant_page(p: dict, db: dict) -> str:
    draw = db.get("draw")
    edit = edit_block(p)
    head = f"""
  <div class="hero">
    <h1>{esc(p['name'])}</h1>
    <p>Ваша страница Санты</p>
  </div>"""

    if not draw:
        body = head + """
  <div class="card">
    <h2>Жеребьёвка ещё не проведена</h2>
    <p class="sub">Организатор запустит её, когда все заполнят анкеты. Вернитесь на эту
    страницу позже — здесь появится имя вашего получателя и его анкета.</p>
    <p class="note" style="margin-bottom:0">Анкета принята. Ссылку не пересылайте:
    в ней ваша тайна.</p>
  </div>""" + edit
        return page("Моя страница — Тайный Санта", body)

    target_id = (draw.get("pairs") or {}).get(p["id"])
    target = by_id(db, target_id) if target_id else None
    if not target:
        body = head + """
  <div class="card"><h2>Жеребьёвка будет проведена заново</h2>
  <p class="sub">Похоже, состав участников изменился после жеребьёвки.
  Организатор запустит её снова — обновите страницу позже.</p></div>""" + edit
        return page("Моя страница — Тайный Санта", body)

    jokes = "Да, конечно! Люблю неожиданное" if target.get("jokes") == "fun" else "Лучше нейтральное и милое"
    no_block = ""
    if target.get("no"):
        no_block = f'<p class="answer no"><b>Абсолютное «НЕТ»</b>{esc(target["no"])}</p>'
    body = head + f"""
  <div class="card">
    <h2>Вы — Санта для:</h2>
    <div class="big">{esc(target['name'])}</div>
    <p class="answer"><b>Размер</b>{esc(target.get('size') or '—')}</p>
    <p class="answer"><b>Интересы / хобби</b>{esc(target.get('interests') or '—')}</p>
    <p class="answer"><b>Точно обрадуется</b>{esc(target.get('joy') or '—')}</p>
    {no_block}
    <p class="answer"><b>Сюрпризы и юмор</b>{esc(jokes)}</p>
    <div class="note" style="margin-bottom:0">
      Это только для вас. Не пересылайте ссылку и не обсуждайте подарок с получателем.
    </div>
  </div>""" + edit
    return page("Моя страница — Тайный Санта", body)


def admin_page(db: dict) -> str:
    draw = db.get("draw")
    parts = db["participants"]
    pairs = (draw or {}).get("pairs") or {}

    rows = []
    for p in parts:
        giftee = by_id(db, pairs.get(p["id"], "")) if pairs else None
        pairs_cell = esc(giftee["name"]) if giftee else "—"
        jokes = ("Да, конечно!" if p.get("jokes") == "fun" else "Нейтральное и милое")
        details = (f'<details><summary>анкета</summary>'
                   f'<p class="answer"><b>Размер</b>{esc(p.get("size") or "—")}</p>'
                   f'<p class="answer"><b>Интересы</b>{esc(p.get("interests") or "—")}</p>'
                   f'<p class="answer"><b>Обрадуется</b>{esc(p.get("joy") or "—")}</p>'
                   f'<p class="answer no"><b>НЕТ</b>{esc(p.get("no") or "—")}</p>'
                   f'<p class="answer"><b>Сюрпризы</b>{esc(jokes)}</p></details>')
        rows.append(f"""<tr>
  <td class="name">{esc(p['name'])}{details}</td>
  <td>{pairs_cell}</td>
  <td><a href="/s/{esc(p['token'])}" data-link="{esc(p['token'])}" target="_blank" rel="noopener">ссылка</a></td>
  <td><button class="btn ghost small" data-del="{esc(p['id'])}">удалить</button></td>
</tr>""")
    if rows:
        table = ("<table><thead><tr><th>Участник</th><th>Дарит</th>"
                 "<th>Личная ссылка</th><th></th></tr></thead><tbody>"
                 + "".join(rows) + "</tbody></table>")
    else:
        table = '<p class="sub">Пока никто не заполнил анкету. Отправьте коллегам ссылку на главную страницу.</p>'

    counts = len(parts)
    if draw:
        state = (f'Жеребьёвка проведена: {esc(draw.get("at", ""))}. '
                 f'Пары ниже — не пережеребьёвывайте без необходимости.')
        missing = [p["name"] for p in parts if p["id"] not in pairs]
        if missing:
            state += (' <b style="color:var(--red)">Без пары: '
                      + esc(", ".join(missing)) + ' — нужна пережеребьёвка.</b>')
        draw_btn = ('<button class="btn danger" id="redraw">Пережеребьёвать</button>'
                    '<button class="btn ghost" id="reset">Сбросить жеребьёвку</button>')
    else:
        state = "Жеребьёвка ещё не проводилась."
        disabled = "" if counts >= 2 else " disabled"
        draw_btn = f'<button class="btn" id="draw"{disabled}>Провести жеребьёвку</button>'
        if counts < 2:
            state += " Нужно минимум 2 участника (лучше 3 и больше)."

    return page("Организатор — Тайный Санта", f"""
  <div class="hero">
    <h1>Организатор</h1>
    <p>Участники, жеребьёвка и личные ссылки</p>
  </div>
  <div class="card">
    <h2>Участники: {counts}</h2>
    <p class="sub">{state}</p>
    <div class="actions" style="margin-bottom:14px">
      {draw_btn}
      <button class="btn ghost" id="copyall"{" disabled" if not counts else ""}>Скопировать все ссылки</button>
      <a class="btn ghost" href="/admin/export.csv">CSV</a>
    </div>
    <p class="ok" id="msg" hidden></p>
    <p class="err" id="err" hidden></p>
    {table}
  </div>
  <div class="note">Страница организатора: не пересылайте её коллегам. Личные ссылки
  участников — это их вход без пароля.</div>
<script>
const key = new URLSearchParams(location.search).get('key');
const msg = document.getElementById('msg');
const err = document.getElementById('err');
function say(text, bad) {{
  msg.hidden = bad; err.hidden = !bad;
  (bad ? err : msg).textContent = text;
}}
async function call(url, body) {{
  const r = await fetch(url, {{
    method: 'POST',
    headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify(body || {{}})
  }});
  const res = await r.json().catch(() => ({{}}));
  if (!r.ok) throw new Error(res.error || 'Ошибка запроса');
  return res;
}}
async function act(fn, confirmText) {{
  if (confirmText && !confirm(confirmText)) return;
  try {{ await fn(); location.reload(); }}
  catch (e) {{ say(e.message, true); }}
}}
document.getElementById('draw')?.addEventListener('click', () =>
  act(() => call('/api/draw?key=' + encodeURIComponent(key), {{}})));
document.getElementById('redraw')?.addEventListener('click', () =>
  act(() => call('/api/draw?key=' + encodeURIComponent(key), {{}}),
      'Пережеребьёвка заменит текущие пары у всех. Продолжить?'));
document.getElementById('reset')?.addEventListener('click', () =>
  act(() => call('/api/reset?key=' + encodeURIComponent(key), {{}}),
      'Сбросить пары? Участники снова увидят «жеребьёвка не проведена».'));
document.querySelectorAll('[data-del]').forEach(b => b.addEventListener('click', () =>
  act(() => call('/api/delete?key=' + encodeURIComponent(key),
       {{id: b.getAttribute('data-del')}}),
       'Удалить анкету участника? Его личная ссылка перестанет работать.')));
document.getElementById('copyall')?.addEventListener('click', async () => {{
  const lines = [...document.querySelectorAll('[data-link]')].map(a =>
    (a.closest('tr').querySelector('.name').textContent.trim()) + ' — ' +
    location.origin + '/s/' + a.getAttribute('data-link'));
  try {{ await navigator.clipboard.writeText(lines.join('\\n')); say('Ссылки скопированы: ' + lines.length); }}
  catch (e) {{ window.prompt('Скопируйте вручную', lines.join('\\n')); }}
}});
</script>""")


def admin_login_page(error: str = "") -> str:
    err = f'<p class="err">{esc(error)}</p>' if error else ""
    return page("Вход организатора — Тайный Санта", f"""
  <div class="hero"><h1>Вход организатора</h1>
  <p>Ключ печатается в консоли сервера и лежит в data/admin_key.txt</p></div>
  <form class="card" method="get" action="/admin">
    <h2>Ключ доступа</h2>
    <label class="field"><span class="lbl">Ключ организатора</span>
      <input type="password" name="key" autofocus></label>
    <div class="actions"><button class="btn" type="submit">Войти</button></div>
    {err}
  </form>""")


# ---------------------------------------------------------------- сервер

def csv_export(db: dict) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["ФИО", "Размер", "Интересы", "Обрадуется", "НЕТ", "Сюрпризы", "Ссылка"])
    pairs = (db.get("draw") or {}).get("pairs") or {}
    for p in db["participants"]:
        w.writerow([
            p["name"], p.get("size", ""), p.get("interests", ""), p.get("joy", ""),
            p.get("no", ""),
            "да" if p.get("jokes") == "fun" else "нейтральное",
            "/s/" + p["token"],
        ])
    _ = pairs
    return buf.getvalue().encode("utf-8-sig")


class Handler(BaseHTTPRequestHandler):
    server_version = "ProfisSanta/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s  %s\n" % (datetime.now().strftime("%H:%M:%S"), fmt % args))

    # --- helpers
    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def html(self, code: int, text: str):
        self._send(code, text.encode("utf-8"), "text/html; charset=utf-8")

    def json(self, code: int, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def redirect(self, to: str):
        self.send_response(303)
        self.send_header("Location", to)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def body_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 100_000:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def is_admin(self, query: dict) -> bool:
        key = (query.get("key") or [""])[0]
        return bool(key) and secrets.compare_digest(key, admin_key())

    # --- routes
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urlparse(self.path)
        path = url.path
        query = parse_qs(url.query)

        if path == "/":
            return self.html(200, index_page())

        if path.startswith("/s/"):
            token = path[3:].strip("/")
            with LOCK:
                db = load_db()
            p = by_token(db, token) if token else None
            if not p:
                return self.html(
                    404,
                    page("Ссылка не найдена", """
  <div class="hero"><h1>Ссылка не найдена</h1>
  <p>Возможно, анкету удалили или ссылка скопирована не полностью</p></div>
  <div class="card"><h2>Что делать</h2>
  <p class="sub">Откройте главную страницу и заполните анкету заново —
  или попросите организатора прислать ссылку.</p>
  <a class="btn" href="/">На главную</a></div>"""))
            return self.html(200, participant_page(p, db))

        if path == "/admin":
            if not self.is_admin(query):
                if (query.get("key") or [""])[0]:
                    return self.html(403, admin_login_page("Неверный ключ"))
                return self.html(200, admin_login_page())
            with LOCK:
                db = load_db()
            return self.html(200, admin_page(db))

        if path == "/admin/export.csv":
            if not self.is_admin(query):
                return self.html(403, admin_login_page("Ключ нужен для экспорта"))
            with LOCK:
                db = load_db()
            body = csv_export(db)
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition",
                             'attachment; filename="profis-santa.csv"')
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return self.wfile.write(body)

        if path == "/health":
            return self.json(200, {"ok": True})

        return self.html(404, page("Страница не найдена", """
  <div class="hero"><h1>404</h1><p>Такой страницы нет</p></div>
  <div class="card"><a class="btn" href="/">На главную</a></div>"""))

    def do_POST(self):
        url = urlparse(self.path)
        path = url.path
        query = parse_qs(url.query)
        data = self.body_json()

        if path == "/api/join":
            return self.api_join(data)

        if path == "/api/update":
            return self.api_update(data)

        if path in ("/api/draw", "/api/reset", "/api/delete"):
            if not self.is_admin(query):
                return self.json(403, {"error": "Нужен ключ организатора"})
            if path == "/api/draw":
                return self.api_draw()
            if path == "/api/reset":
                return self.api_reset()
            return self.api_delete(data)

        return self.json(404, {"error": "Неизвестный метод"})

    # --- API
    def api_join(self, data: dict):
        fields = clean_fields(data)
        name = fields["name"]
        if len(name) < 2:
            return self.json(400, {"error": "Укажите ФИО (минимум 2 символа)"})

        with LOCK:
            db = load_db()
            if any(norm_name(p["name"]) == norm_name(name) for p in db["participants"]):
                return self.json(409, {"error": "Анкета с таким ФИО уже есть. "
                                                "Откройте свою личную ссылку или "
                                                "спросите её у организатора."})
            participant = {
                "id": secrets.token_hex(6),
                "token": secrets.token_urlsafe(12),
                "created": now_iso(),
                **fields,
            }
            db["participants"].append(participant)
            if db.get("draw"):
                db["draw"] = None
                print(f"[{now_iso()}] новая анкета после жеребьёвки → пары сброшены",
                      flush=True)
            save_db(db)
            link = "/s/" + participant["token"]
            count = len(db["participants"])
        print(f"[{now_iso()}] + участник: {name} (всего {count})", flush=True)
        return self.json(200, {"ok": True, "link": link, "token": participant["token"]})

    def api_update(self, data: dict):
        token = str(data.get("token") or "")
        fields = clean_fields(data)
        if len(fields["name"]) < 2:
            return self.json(400, {"error": "Укажите ФИО (минимум 2 символа)"})
        with LOCK:
            db = load_db()
            p = by_token(db, token) if token else None
            if not p:
                return self.json(404, {"error": "Ссылка не найдена"})
            clash = any(x["id"] != p["id"] and norm_name(x["name"]) == norm_name(fields["name"])
                        for x in db["participants"])
            if clash:
                return self.json(409, {"error": "Такое ФИО уже занято другим участником"})
            p.update(fields)
            p["updated"] = now_iso()
            save_db(db)
        return self.json(200, {"ok": True})


    def api_draw(self):
        with LOCK:
            db = load_db()
            ids = [p["id"] for p in db["participants"]]
            if len(ids) < 2:
                return self.json(400, {"error": "Нужно минимум 2 участника"})
            order = sattolo(ids)
            pairs = {order[i]: order[(i + 1) % len(order)] for i in range(len(order))}
            db["draw"] = {"at": now_iso(), "pairs": pairs}
            save_db(db)
        print(f"[{now_iso()}] жеребьёвка: {len(ids)} участников", flush=True)
        return self.json(200, {"ok": True, "pairs": len(pairs)})

    def api_reset(self):
        with LOCK:
            db = load_db()
            if not db.get("draw"):
                return self.json(200, {"ok": True, "noop": True})
            db["draw"] = None
            save_db(db)
        print(f"[{now_iso()}] жеребьёвка сброшена", flush=True)
        return self.json(200, {"ok": True})

    def api_delete(self, data: dict):
        pid = str(data.get("id") or "")
        with LOCK:
            db = load_db()
            before = len(db["participants"])
            db["participants"] = [p for p in db["participants"] if p["id"] != pid]
            if len(db["participants"]) == before:
                return self.json(404, {"error": "Участник не найден"})
            if db.get("draw"):
                db["draw"] = None
                print(f"[{now_iso()}] удалён участник → пары сброшены", flush=True)
            save_db(db)
        return self.json(200, {"ok": True})


def main() -> int:
    ap = argparse.ArgumentParser(description="Тайный Санта · Профис")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    args = ap.parse_args()

    os.makedirs(DATA_DIR, exist_ok=True)
    key = admin_key()
    db = load_db()
    count = len(db["participants"])

    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    httpd.daemon_threads = True
    shown = args.host if args.host != "0.0.0.0" else "адрес-этого-хоста"
    print("=" * 62)
    print(f"  Тайный Санта · {COMPANY}")
    print("=" * 62)
    print(f"  Сайт:    http://{shown}:{args.port}/")
    print(f"  Админ:   http://{shown}:{args.port}/admin?key={key}")
    print(f"  Ключ:    {key}   (data/admin_key.txt)")
    print(f"  Анкеты:  {count}")
    print("  Ctrl+C — остановить")
    print("=" * 62, flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nОстановлено.")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
