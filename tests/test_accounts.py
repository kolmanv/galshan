"""Offline test of the websites and accounts behind a keeper: galshan-api with a fake keeper (/ask) and a fake browser.
Run: python3 tests/test_accounts.py (no Docker, no network, no Chromium)."""
import json, os, shutil, socket, subprocess, sys, tempfile, threading, time, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
D, answers, asked, offers, offer_codes = tempfile.mkdtemp(), [], [], [], []
os.makedirs(f"{D}/state")
with open(f"{D}/fakebrowse", "w") as f:
    f.write("#!/usr/bin/env python3\nimport json,sys; r=json.loads(sys.stdin.read()); L=r.get('login') or {}\n"  # signed in: a sid cookie or a password
            "me=L.get('password') or any(c['name']=='sid' for c in L.get('cookies',[]))\n"
            "sso={'//own.example':'https://auth.own.example/realms/x/protocol/openid-connect/auth','//sso.example':'https://login.example/auth/realms/main/protocol/openid-connect/auth?client_id=x&prompt=none',"
            "'//oidc.example':'https://idp.example/authorize?client_id=x&prompt=none','//app.corp.example':'https://login.corp.example/authorize?prompt=none','//shop.co.il':'https://login.other.co.il/authorize?prompt=none','//trick.example':'https://trick.example@evil.example/realms/x/protocol/openid-connect/auth'}\n"
            "sso={'signin':v for k,v in sso.items() if k in r['url']}\n"
            "print(json.dumps({'url':r['url'],'status':200,'title':'t','text':'ok'+' as you'*bool(me),'links':[],'blocked':{},'got_site':r['site'],'got_login':bool(L),**({'logged_in':True} if L else {}),**sso}))\n")
os.chmod(f"{D}/fakebrowse", 0o755)
API = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin", "galshan-api")
calls_ = []
class Ask(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/offer":
            offers.append((b, self.headers.get("Authorization"))); self.send_response(offer_codes.pop(0) if offer_codes else 200); self.end_headers(); self.wfile.write(b"{}"); return
        asked.append((b, self.headers.get("Authorization")))
        a = answers.pop(0) if answers else None
        calls_.append(self.headers.get("X-Call"))
        if a == 429 or isinstance(a, dict) and "refused" in a: self.send_response(429); self.end_headers(); self.wfile.write(b"" if a == 429 else json.dumps(a).encode()); return
        self.send_response(200); self.end_headers(); self.wfile.write(json.dumps(a if isinstance(a, dict) else {"choice": a}).encode())
A = ThreadingHTTPServer(("127.0.0.1", 0), Ask); threading.Thread(target=A.serve_forever, daemon=True).start()
with socket.socket() as k:
    k.bind(("127.0.0.1", 0))
    PORT = k.getsockname()[1]
env = {**os.environ, "LISTEN": f"127.0.0.1:{PORT}", "STATE": f"{D}/state", "LOG": f"{D}/req.log", "BROWSE": f"{D}/fakebrowse", "BROWSE_AS": "-",
       "CALLER_KEY": "AST", "OWNER_KEY": "OWN", "ASK": f"http://127.0.0.1:{A.server_port}/ask", "GUARD_MINUTES": "0", "HOME": f"{D}/state", "TELEGRAM_ENV": "/nonexistent"}
def start(**more):
    p = subprocess.Popen([sys.executable, API, "serve"], env={**env, **more})
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=1)
            return p
        except OSError:
            time.sleep(0.1)
    p.terminate()
    sys.exit("galshan-api didn't start")
P = start()
def call(key, method, path, body=None):
    r = urllib.request.Request(f"http://127.0.0.1:{PORT}" + path, None if body is None else json.dumps(body).encode(), method=method, headers={"Authorization": f"Bearer {key}", "X-Call": "c7"})
    try:
        with urllib.request.urlopen(r, timeout=20) as x: return x.status, json.load(x)
    except urllib.error.HTTPError as e: return e.code, json.load(e)
def browse(url, **a):
    _, out = call("AST", "POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "browse", "arguments": {"url": url, **a}}})
    return json.loads(out["result"]["content"][0]["text"])
res = []
def check(n, ok): res.append(ok); print(("PASS " if ok else "FAIL ") + n)
try:
    _, f = call("OWN", "GET", "/features"); names = [x["name"] for x in f["features"]]
    check("owner actions all listed (the account ones hidden from the menu)", "websites-add" in names and "accounts-cookies" in names and "accounts-remove" in names)
    check("owner can't use the assistant's tools", call("OWN", "POST", "/browse", {"url": "https://a.example"})[0] == 403)
    _, tl = call("AST", "POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}); tools = {t["name"]: t for t in tl["result"]["tools"]}
    check("assistant tools: browse with account, accounts; no owner actions", "account" in tools["browse"]["inputSchema"]["properties"] and "accounts" in tools and "websites-add" not in tools)
    check("assistant tools: short links too (shorten, stats)", "shorten" in tools and "stats" in tools)
    def shorten(url):
        _, out = call("AST", "POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "shorten", "arguments": {"url": url}}})
        return json.loads(out["result"]["content"][0]["text"])
    n = len(asked); answers[:] = [1]; o = shorten("https://u:p@files.example/x")
    check("a short link for an address that is a key: the keeper asks, in plain words; Deny -> not made", len(asked) == n + 1 and asked[-1][0]["options"] == ["Allow", "Deny"]
          and "files.example" in asked[-1][0]["title"] and "<code>" not in asked[-1][0]["title"] and "didn't allow" in o.get("error", "") and asked[-1][1] == "Bearer OWN")
    check("assistant can't call owner actions", call("AST", "POST", "/websites/add", {"site": "x.example"})[0] == 404)
    answers[:] = [1]; o = browse("https://news.example/a"); check("new site asks (For 10 minutes) -> read", o.get("got_site") == "public" and "news.example" in asked[-1][0]["title"] and asked[-1][1] == "Bearer OWN")
    n = len(asked); o = browse("https://news.example/b"); check("within the 10 minutes: no question, and not kept as a website", o.get("status") == 200 and len(asked) == n and "news.example" not in json.dumps(call("OWN", "GET", "/websites")[1]))
    answers[:] = [None]; o = browse("https://news3.example/b"); check("no answer -> not read, and not called a no", "hasn't answered (not a no)" in o.get("error", "") and calls_[-1] == "c7" and (asked[-1][0]["deny"], asked[-1][0]["about"]) == (2, "news3.example"))
    for a, words in ((2, "tapped Deny. Don't"), ({"refused": "denied", "asked": "03:29"}, "tapped Deny at 03:29"), ({"refused": "unanswered", "asked": "03:29", "until": "03:42"}, "hasn't answered the question of 03:29 (not a no)"),
                     ({"refused": "open"}, "busy asking"), ({"choice": None, "wrote": True}, "wrote instead"), (429, "busy asking")):
        n = len(asked); answers[:] = [a]; o = browse("https://news3.example/c"); check(f"{a}: said as it is; the keeper is asked each time", len(asked) == n + 1 and words in o.get("error", ""))
    answers[:] = [0]; o = browse("https://blog.example/"); check("Allow -> read and kept", o.get("got_site") == "public")
    n = len(asked); o = browse("https://blog.example/2"); check("allowed site: no question", len(asked) == n and o.get("status") == 200)
    answers[:] = [429]; o = browse("https://other.example/"); check("keeper busy -> busy", "busy" in o.get("error", ""))
    o = browse("https://blog.example/?u=https://evil.example/x"); check("embedded address on a new site refused", "evil.example" in o.get("error", ""))
    o = browse("https://blog.example/", login={"user": "x"}); check("assistant can't pass a login", "no login field" in o.get("error", ""))
    st, o = call("OWN", "POST", "/accounts/cookies", {"site": "shop.example", "name": "t-one", "cookies": "x\tTRUE\t/\tTRUE\t0\t_ga\t1"}); check("tracker-only cookies refused", st == 400 and "tracking" in o["error"])
    st, o = call("OWN", "POST", "/accounts/cookies", {"site": "shop.example", "name": "t-one", "cookies": ".shop.example\tTRUE\t/\tTRUE\t0\tsid\tSECRET1"}); check("cookies account saved, and checked: signed in", st == 200 and "t-one saved" in o["next"]["text"] and "Looks signed in ✓" in o["next"]["text"]
          and o["next"]["actions"] == [])
    st, o = call("OWN", "POST", "/accounts/password", {"site": "shop.example", "name": "t-two", "page": "https://evil.example/login", "user": "u", "password": "p"}); check("password page off-site refused", st == 400)
    st, o = call("OWN", "POST", "/accounts/password", {"site": "shop.example", "name": "t-two", "page": "https://shop.example/login", "user": "u", "password": "p"}); check("password account saved", st == 200)
    o = browse("https://shop.example/"); check("two accounts fit: must name one", "several accounts" in o.get("error", ""))
    o = browse("https://www.shop.example/x", account="t-one"); check("named account used, no question", o.get("got_site") == "t-one" and o.get("got_login"))
    o = browse("https://news.example/", account="t-one"); check("account off its site refused", "only for shop.example" in o.get("error", ""))
    _, acc = call("AST", "POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "accounts", "arguments": {}}}); t = acc["result"]["content"][0]["text"]
    check("accounts tool: names and sites, no secrets", "t-one" in t and "shop.example" in t and "SECRET1" not in t and '"p"' not in t)
    _, f = call("OWN", "GET", "/features"); fs = {x["name"]: x for x in f["features"]}
    check("the menu: Status, Websites, Add website; the rest only under a website", [k for k, x in fs.items() if "x-menu" not in x and k in ("status", "websites", "websites-add", "website", "accounts-remove")] == ["status", "websites", "websites-add"]
          and fs["accounts-password"]["input"]["properties"]["password"].get("x-secret") and list(fs["accounts-cookies"]["input"]["properties"]) == ["site", "cookies", "name"] and fs["accounts-cookies"]["input"]["required"] == ["site", "cookies"])
    _, w = call("OWN", "GET", "/websites"); acts = {a["title"]: a for a in w["next"]["actions"]}
    check("websites: a button each, 🔑 its accounts; a denied one isn't kept", not any("news.example" in x for x in acts) and acts["shop.example ✓ 🔑2"]["args"] == {"site": "shop.example"})
    _, w = call("OWN", "GET", "/website?site=shop.example"); acts = {a["title"]: a for a in w["next"]["actions"]}
    check("a website: sign in, its accounts, remove, back", list(acts) == ["Sign in with cookies", "🔑 t-one", "🔑 t-two", "Sign in with a password", "Remove website", "‹ Websites"]
          and acts["🔑 t-one"] == {"name": "account", "title": "🔑 t-one", "args": {"name": "t-one"}} and "t-one, t-two" in w["next"]["text"])
    _, w = call("OWN", "GET", "/account?name=t-one"); check("an account: its actions, its name given", [a["title"] for a in w["next"]["actions"]] == ["Add cookies", "Rename", "Remove", "‹ shop.example"]
          and all(a["args"] == {"name": "t-one"} for a in w["next"]["actions"][:3]) and "cookies of shop.example" in w["next"]["text"] and "SECRET" not in json.dumps(w))
    check("an unknown account refused", call("OWN", "GET", "/account?name=zz")[0] == 400)
    check("an unknown website refused", call("OWN", "GET", "/website?site=zz.example")[0] == 400)
    check("remove an unknown website refused", call("OWN", "POST", "/websites/remove", {"site": "zz.example"})[0] == 400)
    open(f"{D}/state/t-one-aaaaaaaaaaaa.json", "w").write("{}")
    st, o = call("OWN", "POST", "/accounts/rename", {"name": "t-one", "new": "t-two"}); check("rename to a taken name refused", st == 400)
    st, o = call("OWN", "POST", "/accounts/rename", {"name": "t-one", "new": "work"}); check("rename -> old session gone", st == 200 and not os.path.exists(f"{D}/state/t-one-aaaaaaaaaaaa.json"))
    st, o = call("OWN", "POST", "/accounts/more", {"name": "work", "cookies": ".auth.example\tTRUE\t/\tTRUE\t0\tkc\tSECRET2"}); check("add another site's cookies", st == 200 and "auth.example" in o["next"]["text"])
    st, o = call("OWN", "POST", "/accounts/cookies", {"site": "shop.example", "name": "t-out", "cookies": ".shop.example\tTRUE\t/\tTRUE\t0\tlang\the"})
    check("cookies that don't sign in: says it still looks signed out", st == 200 and "still looks signed out" in o["next"]["text"] and o["next"]["actions"][0]["title"] == "Add cookies")
    call("OWN", "POST", "/accounts/remove", {"name": "t-out"})
    st, o = call("OWN", "POST", "/accounts/cookies", {"site": "shop.example", "name": "t-c", "cookies": ".shop.example\tTRUE\t/\tTRUE\t0\tcrisp-client%2Fsession\tv"})
    check("the chat widget's cookie alone refused", st == 400 and "tracking" in o["error"])
    call("OWN", "POST", "/websites/add", {"site": "sso.example"})
    _, o = call("OWN", "GET", "/accounts/cookies/how?site=sso.example"); acts = o["next"]["actions"]
    check("cookies: a site with a login service: copy them from its account page", "https://login.example/auth/realms/main/account" in o["next"]["text"]
          and [a["title"] for a in acts] == ["‹ Cancel"] and o["next"]["action"]["name"] == "accounts-cookies" and o["next"]["action"]["args"] == {"site": "sso.example"}
          and o["next"]["action"]["input"]["required"] == ["site", "cookies"])
    check("a site that signs in elsewhere: no password option", [a["title"] for a in call("OWN", "GET", "/website?site=sso.example")[1]["next"]["actions"]] == ["Sign in with cookies", "Remove website", "‹ Websites"])
    options = lambda h: [a["title"] for a in call("OWN", "GET", f"/website?site={h}")[1]["next"]["actions"]]
    call("OWN", "POST", "/websites/add", {"site": "own.example"}); call("OWN", "GET", "/accounts/cookies/how?site=own.example")
    check("a site that signs in on its own subdomain: a password still offered", "Sign in with a password" in options("own.example")); call("OWN", "POST", "/websites/remove", {"site": "own.example"})
    st, o = call("OWN", "POST", "/accounts/password", {"site": "sso.example", "name": "sso", "page": "https://sso.example/login", "user": "u", "password": "p"})
    check("a password account there: a new password can still be given", st == 200 and "Sign in with a password" in options("sso.example")); call("OWN", "POST", "/accounts/remove", {"name": "sso"})
    _, o = call("OWN", "GET", "/accounts/cookies/how?site=shop.example"); check("cookies: a plain site: copy them from the site", "open https://shop.example/ " in o["next"]["text"] and "also open" not in o["next"]["text"])
    check("cookies: a login service: says its cookies open other sites too", "It signs in at login.example" in call("OWN", "GET", "/accounts/cookies/how?site=sso.example")[1]["next"]["text"])
    def offered(n, t=5):  # n offers came, and no more
        end = time.time() + t
        while len(offers) < n and time.time() < end: time.sleep(0.05)
        time.sleep(0.4); return len(offers) == n
    check("asking where the cookies are offers nothing", offered(0))
    answers[:] = [1]; o = browse("https://oidc.example/"); check("a site allowed for 10 minutes: no sign-in offer", o.get("signin") and offered(0))
    offer_codes[:] = [429]; o = browse("https://sso.example/x"); check("a site with a sign-in read as a stranger: the page comes, Sign in is offered", o.get("status") == 200 and offered(1)
          and offers[0][1] == "Bearer OWN" and offers[0][0]["title"].startswith("sso.example has a sign-in") and offers[0][0]["action"] == {"name": "accounts-cookies-how", "title": "Sign in", "args": {"site": "sso.example"}})
    browse("https://sso.example/"); check("the keeper was busy: offered again at the next read", offered(2))
    browse("https://sso.example/"); check("then not again that day", offered(2))
    browse("https://blog.example/"); check("a site without a sign-in: no offer", offered(2))
    for s in ("oidc.example", "trick.example"): call("OWN", "POST", "/websites/add", {"site": s})
    call("OWN", "POST", "/accounts/cookies", {"site": "oidc.example", "name": "oidc", "cookies": ".oidc.example\tTRUE\t/\tTRUE\t0\tsid\tv"})
    o = browse("https://oidc.example/"); check("read with an account: no offer", o.get("got_site") == "oidc" and offered(2)); call("OWN", "POST", "/accounts/remove", {"name": "oidc"})
    check("cookies: an outside login service (Google, Microsoft...): the site itself", "open https://oidc.example/ " in call("OWN", "GET", "/accounts/cookies/how?site=oidc.example")[1]["next"]["text"])
    call("OWN", "POST", "/websites/add", {"site": "app.corp.example"})
    check("cookies: another login site, even of the same domain: the site itself (only Keycloak is named)", "open https://app.corp.example/ " in call("OWN", "GET", "/accounts/cookies/how?site=app.corp.example")[1]["next"]["text"])
    call("OWN", "POST", "/websites/remove", {"site": "app.corp.example"}); call("OWN", "POST", "/websites/add", {"site": "shop.co.il"})
    check("cookies: another .co.il site isn't the same domain", "open https://shop.co.il/ " in call("OWN", "GET", "/accounts/cookies/how?site=shop.co.il")[1]["next"]["text"])
    call("OWN", "POST", "/websites/remove", {"site": "shop.co.il"})
    t = call("OWN", "GET", "/accounts/cookies/how?site=trick.example")[1]["next"]["text"]; check("cookies: a user@host address: never that host, the site itself", "open https://trick.example/ " in t and "evil" not in t)
    for s in ("oidc.example", "trick.example"): call("OWN", "POST", "/websites/remove", {"site": s})
    _, o = call("OWN", "GET", "/accounts/more/how?name=work"); acts = o["next"]["actions"]
    check("add cookies: where from, then the file for that account", "https://shop.example/" in o["next"]["text"] and o["next"]["action"]["name"] == "accounts-more" and o["next"]["action"]["args"] == {"name": "work"})
    st, o = call("OWN", "POST", "/accounts/cookies", {"site": "news2.example", "cookies": ".news2.example\tTRUE\t/\tTRUE\t0\tsid\tv"}); check("no name: the site's first word", st == 200 and "Account news2 saved" in o["next"]["text"])
    st, o = call("OWN", "POST", "/accounts/cookies", {"site": "news2.example", "cookies": ".news2.example\tTRUE\t/\tTRUE\t0\tsid\tw"}); check("no name again: a new account", st == 200 and "Account news2-2 saved" in o["next"]["text"]); call("OWN", "POST", "/accounts/remove", {"name": "news2-2"})
    st, o = call("OWN", "POST", "/accounts/cookies", {"site": "news2.other", "cookies": ".news2.other\tTRUE\t/\tTRUE\t0\tsid\tv"}); check("no name, the word taken by another site: -2", st == 200 and "Account news2-2 saved" in o["next"]["text"])
    _, o = call("OWN", "GET", "/accounts/cookies/how?site=news2.example"); check("a site with an account: says which signs in again, As another account offered", [x["title"] for x in o["next"]["actions"]][0] == "As another account" and "replaces news2's sign-in." in o["next"]["text"])
    check("one account: the file goes to it; As another account asks only the file", o["next"]["action"]["args"] == {"site": "news2.example", "name": "news2"} and o["next"]["actions"][0] == {"name": "accounts-cookies", "title": "As another account", "args": {"site": "news2.example"}})
    st, o = call("OWN", "POST", "/accounts/cookies", {"site": "news2.example", "cookies": ".news2.example\tTRUE\t/\tTRUE\t0\tsid\tv"}); check("another account saved under a new name", "Account news2-3 saved" in o["next"]["text"])
    _, o = call("OWN", "GET", "/accounts/cookies/how?site=news2.example"); acts = o["next"]["actions"]
    check("two accounts: which one, a button each that asks only the file", "action" not in o["next"] and acts[0] == {"name": "accounts-cookies", "title": "🔑 news2", "args": {"site": "news2.example", "name": "news2"}} and acts[1]["title"] == "🔑 news2-3")
    st, o = call("OWN", "POST", "/accounts/cookies", {"site": "news2.example", "name": "news2-3", "cookies": ".news2.example\tTRUE\t/\tTRUE\t0\tsid\tz"}); check("a 🔑 button: that account signs in again", "Account news2-3 saved" in o["next"]["text"] and "news2-4" not in json.dumps(call("AST", "GET", "/accounts")[1]))
    call("OWN", "POST", "/accounts/remove", {"name": "news2-3"})
    for k in ("news2", "news2-2"): call("OWN", "POST", "/accounts/remove", {"name": k})
    check("where-from: unknown account or website refused", call("OWN", "GET", "/accounts/more/how?name=zz")[0] == 400 == call("OWN", "GET", "/accounts/cookies/how?site=zz.example")[0])
    st, o = call("OWN", "POST", "/websites/add", {"site": "https://www.shop.example/x"}); check("add website (www and path folded)", st == 200 and "shop.example is allowed" in o["next"]["text"])
    st, o = call("OWN", "POST", "/websites/remove", {"site": "shop.example"}); check("remove website takes its accounts", "work" in o["next"]["text"] and "t-two" in o["next"]["text"])
    _, w = call("OWN", "GET", "/websites"); w = w["next"]["text"]; acts = [x["title"] for x in call("OWN", "GET", "/websites")[1]["next"]["actions"]]; check("websites list", "2 websites" in w and acts == ["blog.example ✓", "sso.example ✓"])
    check("accounts file owner-only", oct(os.stat(f"{D}/state/accounts.json").st_mode & 0o777) == "0o600")
    answers[:] = [1]; o = browse("https://news3.example/d"); check("a denied site: read once the owner allows it", o.get("status") == 200)
    open(f"{D}/state/stopped", "w").close(); n = len(asked); o = browse("https://stopped-new.example/")
    check("stopped: refused before asking the owner", "stopped" in o.get("error", "") and len(asked) == n)
    st, o = call("OWN", "POST", "/accounts/cookies", {"site": "blog.example", "name": "stp", "cookies": ".blog.example\tTRUE\t/\tTRUE\t0\tsid\tv"})
    check("stopped: the sign-in check doesn't open pages", st == 200 and "Couldn't check the sign-in (galshan is stopped" in o["next"]["text"])
    call("OWN", "POST", "/accounts/remove", {"name": "stp"}); os.remove(f"{D}/state/stopped")
    check("status still works", call("OWN", "GET", "/status")[1]["next"]["text"].startswith("Running:"))
    for i in range(12): call("OWN", "POST", "/websites/add", {"site": f"p{i:02}.example"})
    _, w = call("OWN", "GET", "/websites"); t = [a["title"] for a in w["next"]["actions"]]
    _, w2 = call("OWN", "GET", "/websites/more?page=1"); t2 = [a["title"] for a in w2["next"]["actions"]]
    check("websites: 8 a page, More, Back", len(t) == 9 and t[-1] == "More ›" and t2[-1] == "‹ Back" and "page 2 of 2" in w2["next"]["text"] and not set(t[:8]) & set(t2))
    check("an old More past the end: the last page", "page 2 of 2" in call("OWN", "GET", "/websites/more?page=9")[1]["next"]["text"])
    o = browse("https://www.blog.example/x", site="t-one"); check("assistant's site= is ignored", o.get("got_site") == "public")
    o = browse("https:\\\\evil.example\\x"); check("backslash address refused", "full http" in o.get("error", ""))
    o = browse("https://blog.example/?u=https%253A%252F%252Fevil2.example"); check("percent-encoded embedded address refused", "evil2.example" in o.get("error", ""))
    st, o = call("OWN", "POST", "/accounts/password", {"site": "solo.example", "name": "solo", "page": "https://solo.example/in", "user": "u", "password": "p"})
    o = browse("https://solo.example/"); check("the one fitting account is used by itself", o.get("got_site") == "solo" and o.get("got_login"))
    st, o = call("OWN", "POST", "/accounts/remove", {"name": "*"}); check("remove: unknown name refused", st == 400)
    st, o = call("OWN", "POST", "/accounts/remove", {"name": "solo"}); check("remove account", st == 200 and "solo" not in call("AST", "GET", "/accounts")[1]["accounts"])
    st, o = call("OWN", "POST", "/accounts/cookies", {"site": "x.example", "name": "bad", "cookies": ".x.example\tTRUE\t/\tTRUE\tabc\tsid\tv"}); check("bad cookie expiry refused, not a crash", st == 400)
    o = browse("https://blog.example/?u=https%25253A%25252F%25252Fevil3.example"); check("3 times encoded embedded address refused", "evil3.example" in o.get("error", ""))
    o = browse("https://blog.example/?u=https:evil4.example"); check("embedded address without // refused", "evil4.example" in o.get("error", ""))
    o = browse("https://news.example%20(allowed)/"); check("odd host text refused", "full http" in o.get("error", ""))
    st, o = call("OWN", "POST", "/accounts/cookies", {"site": "pw.example", "name": "pw", "cookies": json.dumps({"cookies": [{"domain": ".pw.example", "name": "sid", "value": "v"}]})}); check("Playwright cookie export accepted", st == 200)
    o = browse("https://faß.example/"); check("IDNA ß refused, not read as fass", "full http" in o.get("error", ""))
    st, o = call("OWN", "POST", "/accounts/password", {"site": "np.example", "name": "np", "page": "https://np.example/in", "user": "u", "password": ""}); check("empty password refused", st == 400 and "password" in o["error"])
    acc = f"{D}/state/accounts.json"; good = open(acc).read(); open(acc, "w").write("{broken")
    st, o = call("OWN", "POST", "/websites/add", {"site": "z.example"}); check("broken accounts file: error, not overwritten", st == 500 and open(acc).read() == "{broken")
    open(acc, "w").write(good)
    answers[:] = [1]; browse("https://gone.example/"); call("OWN", "POST", "/websites/add", {"site": "gone.example"}); call("OWN", "POST", "/websites/remove", {"site": "gone.example"})
    n = len(asked); browse("https://gone.example/"); check("Remove website ends its 10 minutes too", len(asked) == n + 1)
    P.terminate(); P.wait(); src = open(API).read(); assert src.count("time.time() + 600") == 1
    API = f"{D}/galshan-api"; open(API, "w").write(src.replace("time.time() + 600", "time.time() + 2")); P = start()  # 10 minutes in 2 seconds
    answers[:] = [1]; browse("https://short.example/"); n = len(asked); o = browse("https://short.example/"); time.sleep(2.2); o2 = browse("https://short.example/")
    check("after the 10 minutes it asks again", o.get("status") == 200 and len(asked) == n + 1 and "hasn't answered" in o2.get("error", ""))
    P.terminate(); P.wait(); P = start(ASK="")
    o = browse("https://brand-new.example/"); check("no keeper address: says it can't ask", "can't reach the keeper" in o.get("error", ""))
finally:
    P.terminate()
    shutil.rmtree(D, ignore_errors=True)
print(f"\n{sum(res)}/{len(res)} passed"); sys.exit(not all(res))
