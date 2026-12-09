"""Checks free reserved seats on seatreservation.railway.gov.lk and notifies via Telegram.
Only checks availability. It never books or buys anything.
"""
import os
import sys
import urllib.parse
import urllib.request

from playwright.sync_api import sync_playwright

BASE = "https://seatreservation.railway.gov.lk/mtktwebslr/"
FROM_ST = os.getenv("FROM_ST", "105")          # Ohiya
TO_ST = os.getenv("TO_ST", "56")               # Haputhale
DATE = os.getenv("TRAVEL_DATE", "2027-01-08")
TRAIN = os.getenv("TRAIN_NO", "1005")
WANT = [c.strip().lower() for c in os.getenv("WANT_CLASSES", "third class reserved").split(",") if c.strip()]
ALWAYS = os.getenv("ALWAYS_REPORT") == "1"     # manual test run: always send a status message

PARSE_JS = """() => Array.from(document.querySelectorAll('#example_1 tbody tr')).map(tr => {
    const td = tr.querySelectorAll('td');
    if (td.length < 5) return null;
    const classes = Array.from(td[3].querySelectorAll(':scope > span')).map(s => s.childNodes[0].textContent.trim());
    const avail = Array.from(td[4].querySelectorAll('span')).map(s => parseInt(s.textContent.trim(), 10) || 0);
    return {train: td[0].innerText.replace(/\\s+/g, ' ').trim(), dep: td[1].innerText.trim(), classes, avail};
}).filter(Boolean)"""

SUBMIT_JS = """([f, t, d, c]) => {
    const fm = document.createElement('form');
    fm.method = 'POST';
    fm.action = '/mtktwebslr/dashboard';
    const add = (n, v) => { const i = document.createElement('input'); i.type = 'hidden'; i.name = n; i.value = v; fm.appendChild(i); };
    add('fromSt', f); add('toSt', t); add('depDate', d); add('noOfUsers', '1'); add('retDate', ''); add('_csrf', c);
    document.body.appendChild(fm);
    fm.submit();
}"""


def tg(text, silent=False):
    token = os.environ["TG_TOKEN"]
    chat = os.environ["TG_CHAT_ID"]
    params = {"chat_id": chat, "text": text}
    if silent:
        params["disable_notification"] = "true"
    data = urllib.parse.urlencode(params).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data, timeout=20)


def fetch_rows():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            locale="en-US",
        )
        page = ctx.new_page()
        page.goto(BASE + "index", wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(3000)
        csrf = page.evaluate(
            "() => { const m = document.querySelector('meta[name=_csrf]'); if (m) return m.content;"
            " const i = document.querySelector('input[name=_csrf]'); return i ? i.value : null; }"
        )
        if not csrf:
            raise RuntimeError("search page did not load (title: %r)" % page.title())
        with page.expect_navigation(wait_until="domcontentloaded", timeout=60000):
            page.evaluate(SUBMIT_JS, [FROM_ST, TO_ST, DATE, csrf])
        page.wait_for_selector("#example_1", state="attached", timeout=60000)
        rows = page.evaluate(PARSE_JS)
        browser.close()
        return rows


def find_hits(rows):
    hits = []
    for r in rows:
        if TRAIN not in r["train"]:
            continue
        for cls, n in zip(r["classes"], r["avail"]):
            if n > 0 and any(w in cls.lower() for w in WANT):
                hits.append(f"{r['train']} ({r['dep']}): {cls} - {n}")
    return hits


def main():
    try:
        rows = fetch_rows()
    except Exception as e:  # blocked, timeout, site down
        print("ERROR:", e)
        if ALWAYS:
            tg(f"Проверка не сработала: {e}", silent=True)
        return 0
    hits = find_hits(rows)
    print("rows:", rows)
    print("hits:", hits)
    if hits:
        tg("Есть места!\n" + "\n".join(hits) + f"\nДата {DATE}. Покупай: {BASE}")
    elif ALWAYS:
        summary = "\n".join(f"{r['train']}: " + ", ".join(f"{c} {n}" for c, n in zip(r['classes'], r['avail'])) for r in rows)
        tg(f"Проверка работает. Нужных мест на {TRAIN} пока нет.\n" + (summary or "Поездов с местами не найдено."), silent=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
