# galshan

*galshan* (גלשן) is Hebrew for surfer.

A web browser for AI assistants, with no AI inside. An assistant asks galshan for a page; galshan opens it in a
fresh headless Chromium, returns what the page shows (text, links, and optionally the JSON the page loaded), and
closes the browser again. The assistant does the thinking; galshan only browses, under rules the assistant can't
change.

## Why a separate browser

- **No AI on the browsing side.** Page text is untrusted: it may carry instructions aimed at the assistant. galshan
  never acts on page text; it only fetches.
- **Opens, never acts.** galshan opens the address it is given and never clicks or sends a form (but its own login
  step), whatever the assistant was talked into. The page's own requests (scripts, beacons, sign-in steps) go as in
  any browser, to any public site, and redirects are followed; `moved_to` says where the page ended.
- **Away from home.** The browser users can reach the public internet only: never the machine itself, the local
  network, or any private address (network rules for every request, redirects included, plus a check of the address asked for).
- **One Linux user per site.** Public pages run as `galshan-public`, which has no logins at all. Logins (the
  container's API) share its one browser user; each login keeps its session in its own file.
- **Leak guard.** For `GUARD_MINUTES` after an assistant read a protected site, its public pages need the owner's
  Allow on Telegram. Otherwise an assistant fooled by what it read could carry it off in a web address
  (`https://example.com/?q=<what it read>`), which read-only rules alone don't stop.
- **Memory only while browsing.** Each page gets a new browser that exits when the page is read; between requests
  only the small API process runs (tens of MB). Images, video and fonts aren't loaded.

## API

Every call except `/health` needs `Authorization: Bearer <key>`.

```
POST /browse   {"url": "https://...", "site": "public", "json": false}
GET  /features -> what this caller may do, and how (see "Features" below)
POST /shorten  {"url": "https://...", "name", "expires", "max_clicks", "password", "note"}
POST /stats    {"short": "https://zip1.io/abc", "password"}
GET  /health   -> {"ok": true, "stopped": false}
```

`/browse` answers `url` (after redirects), `status`, `title`, `text` (the page's visible text, up to 60,000
characters; `text_cut` says if more was cut), `links` (`text` and `url`, up to 150) and `blocked` (how many write and
private-address requests the page tried). With `"json": true` it adds `json`: up to 10 JSON answers the page fetched
for itself, which often hold the data more cleanly than the text.

Errors: 400 bad request, 401 unknown key, 403 site not allowed for this caller or the owner denied it, 422 the page
couldn't be opened (`error` says why), 503 stopped by the owner or busy, 504 too slow.

## Features

`GET /features` tells a caller what it may do and how, for people and programs alike: for each feature its `name`,
`method` and `path`, a `summary`, `how` to use it, the `input` as a JSON Schema (each field explained), what it
`returns`, what can be done with the result (`after`), what needs the owner's Allow (`asks_owner`), and its `limits`. A client can build its
tools from it, so new features reach every client without changes there: nudnik's MCP server
([galshan-mcp](https://github.com/kolmanv/nudnik/blob/main/bin/galshan-mcp)) does exactly that.

## Short links

`/shorten` makes a short link on [zip1.io](https://zip1.io): free, no key, no account. Extras, all optional:

| Field | What it does |
|---|---|
| `name` | The ending, `zip1.io/<name>`: 1-12 letters, digits, `-` or `_`; case matters; must be free |
| `expires` | When the link stops working: `30m`, `12h`, `7d`, `4w`, or a time like `2026-12-31T18:00+02:00`; at least 5 minutes ahead |
| `max_clicks` | The link stops working after this many clicks |
| `password` | Visitors must type it to open the link; it also guards the stats. `true` makes one; or your own: 8+ characters with a letter, a digit and `@` or `.` |
| `note` | A short note kept with the link at zip1.io (up to 100 characters) |

The answer holds `short`, `url`, `created` and the extras that were set, including the password. `/stats` gives a
link's clicks (total, unique, last, top countries) and limits; anyone holding a link without a password can see them
too. **A zip1.io link can't be renamed, edited or deleted later**: set `expires` or `max_clicks` to limit its life.

Only callers whose sites list includes the word `shorten` may use them (`galshan-api token nudnik public,shorten`).
Any address can be shortened, Google Drive and Docs links included: Google still blocks anyone without access to the
file, whatever link they came from. A short link is public, though, so when the address is itself a key the owner
must tap Allow on Telegram first: a user name or password in it, parameters such as keys, tokens, codes and
signatures, share links of services that don't check access (Dropbox, OneDrive, iCloud, WeTransfer, Zoom and others),
or a private network address. No answer in 2 minutes means no. The leak guard applies as for public pages, and the owner's bot reports every link made (host, ending and which extras; never
the password). zip1.io allows 10 links a minute and 1,000 a day from one address; galshan keeps to the first.

## The owner's Telegram bot

galshan has its own bot (no AI), separate from the assistants' bots. It sends Allow/Deny buttons for the leak guard,
a daily summary, and answers `/status`, `/log` (the last 10 pages), `/stop` (open nothing until `/start`) and
`/start`. It names callers, sites and hosts only, inside code formatting so nothing is a tappable link; it never
shows page text or full addresses. It listens only to the owner's chat.

## Install

On Debian 12, in its own container or VM with no access to the local network (inbound only from the assistants'
machines on port 8790), as root, from a clone of this repo:

```
./install.sh
galshan-api token nudnik          # prints the caller's key once; only its hash is kept in /etc/galshan/callers
```

Then put the bot's token and the owner's chat id in `/etc/galshan/telegram.env` (root:galshan, 640):

```
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...
```

and `systemctl restart galshan`. Settings: `/etc/galshan/galshan.env` (see `galshan.env.example` and the top of
`bin/galshan-api`). Requests are logged (time, caller, site, host, result) to `/var/log/galshan/requests.log`.

Keep the key away from the assistant itself where you can: e.g. a root-only proxy on the assistant's machine that
adds the `Authorization` header, so the assistant reaches galshan only through it.

## Behind a keeper (container)

The `Dockerfile` runs galshan for one assistant behind a keeper (tachles v2): `CALLER_KEY` is the assistant's key,
`OWNER_KEY` the owner's actions, `ASK` the keeper's `/ask` address. The owner's websites and accounts live in
`/var/lib/galshan/accounts.json` (keep that directory on a volume): a new website asks the owner through the keeper
(Allow / For 10 minutes / Deny); an account (a password or cookies from the owner's browser) is used only on its own site,
by itself when it is the only one there. An allowed site without an account whose page quietly checks a login service (Keycloak
and the like; not a plain login form) gets the owner a Sign in button (the keeper's `/offer`), at most once a day per site (or after a restart). Approval covers the address asked for (and any address written inside
it); the page's own redirects and requests go on as in any browser. The assistant's tools are `browse` (with `account`) and `accounts` (names and
sites, never secrets). The owner's actions are listed in `/features` with their inputs, and the keeper
shows them as buttons: Status, Websites (a button per website, 8 a page) and Add website; a website's menu has its sign-ins
(password or cookies), its accounts (each with Add cookies, Rename, Remove) and Remove website. When not to ask again (Deny, no answer) is the keeper's to decide: nothing is kept here. Test: `python3 tests/test_accounts.py`.

## Planned

Sites with a login: credentials read through the LastPass CLI by a short-lived login process that hands only the
cookies to the site's browser user; one-time codes through Telegram. Not built yet.

## Files

- `bin/galshan-api`: the API, the leak guard, short links and the Telegram bot
- `bin/galshan-browse`: opens one page and exits (run as a site user)
- `setup/galshan.nft`: keeps the browser users off local and private addresses
- `setup/galshan.service`, `install.sh`, `galshan.env.example`
