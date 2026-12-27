"""Smoke test with a local Vite server and intercepted API. See README.md."""
import json
import os
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from playwright.sync_api import sync_playwright

fixture = Path(__file__).with_name("CNPM-mau.json")
quiz = json.loads(fixture.read_text(encoding="utf8"))
url = os.getenv("QUIZGEN_URL", "http://127.0.0.1:5173")
output = os.getenv("QUIZGEN_SCREENSHOTS")

def snapshot(page, name):
    page.evaluate("document.fonts.ready")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
    if output:
        page.screenshot(path=Path(output)/f'{page.viewport_size["width"]}-{name}.png',full_page=True)

def run(browser, width):
    page = browser.new_page(viewport={"width":width,"height":900})
    page.set_default_timeout(5000)
    errors = []
    page.on("pageerror",lambda err:errors.append(str(err)))
    calls = []
    def api(route):
        req = route.request
        parsed = urlparse(req.url)
        calls.append(parsed.path)
        if parsed.path.endswith("/upload"):
            assert req.method=="POST"
            route.fulfill(json={"document_id":"abc"})
        elif parsed.path.endswith("/jobs"):
            params=parse_qs(parsed.query)
            assert params["provider"]==["deepseek"] and params["question_count"]==["5"]
            route.fulfill(status=202,json={"job_id":"mocked"})
        elif parsed.path.endswith("/jobs/mocked"):
            route.fulfill(json={"status":"completed","quiz_id":"demo"})
        elif parsed.path.endswith("/quizzes/demo"):
            route.fulfill(json=quiz)
        else:
            route.abort()
    page.route("**/api/v1/**",api)
    page.goto(url)
    page.wait_for_selector(".advanced")
    loc=page.locator
    def click(selector): loc(selector).first.click()
    snapshot(page,"empty")
    page.set_input_files('input[type=file]',{"name":"CNPM_OnThi_LyThuyet_TrongTam.pdf","mimeType":"application/pdf","buffer":b"%PDF-mock"})
    page.select_option(".more select","deepseek")
    snapshot(page,"create")
    click(".builder .wide")
    page.get_by_role('button',name='Vào làm bài').click()
    click(".flag-toggle")
    assert loc(".number").first.get_attribute("aria-label")=="Câu 1, chưa trả lời, đã đánh dấu"
    click(".actions .primary")
    assert loc(".quiz .alert").is_visible()
    click(".flag-toggle")
    assert not loc(".corner-flag").count()
    for i,q in enumerate(quiz['questions']):
        if i in (1,3):
            click(".flag-toggle")
        answer={3:'B',7:'A'}.get(i,q["correct_answer"])
        loc(".choice").nth(ord(answer)-65).click()
        if i==3:
            click(".tabs .tab:first-child")
            click(".tabs .tab:nth-child(2)")
            assert loc(".corner-flag").count()==2
            assert loc(".selected").count()==1
            assert loc(".kicker").inner_text().startswith("Câu 4")
            snapshot(page,"flag")
            click(".jump-flags")
            assert loc(".kicker").inner_text().startswith("Câu 2")
            click(".jump-flags")
            click(".flag-toggle")
            click(".flag-toggle")
        if i!=9: page.keyboard.press('ArrowRight')
    click(".actions .primary")
    assert loc(".flag-list button").count()==2
    snapshot(page,"confirm")
    click(".flag-list button:nth-child(2)")
    assert loc(".kicker").inner_text().startswith("Câu 4")
    click(".actions .primary")
    click("dialog .primary")
    assert loc(".donut").inner_text()=="80%"
    assert loc(".corner-flag").count()==2 and not loc(".flag-toggle").count()
    assert loc(".choice").first.is_disabled()
    snapshot(page,'result')
    click(".reviewnav .btn")
    assert loc(".kicker").inner_text().startswith("Câu 8")
    page.evaluate("window.print=()=>{window.printed=true}")
    for mode in ["first-child","last-child"]:
        page.get_by_role("button", name="Xuất PDF", exact=True).click()
        page.evaluate('window.printed=false')
        click("dialog .dialog-actions button:"+mode)
        page.wait_for_function("window.printed")
        page.emulate_media(media="print")
        assert loc(".print-sheet").is_visible() and not loc(".quiz").is_visible()
        assert loc(".print-explanation").count()==(0 if mode=="first-child" else 10)
        page.emulate_media(media="screen")
    click(".actions .primary")
    click("dialog .primary")
    assert not loc(".corner-flag").count() and not loc(".selected").count()
    click(".flag-toggle")
    click(".tab")
    page.select_option(".more select","saved-demo")
    page.set_input_files('input[type=file]',fixture)
    click(".builder .wide")
    click("dialog .primary")
    page.get_by_role('button',name='Vào làm bài').click()
    assert not loc(".corner-flag").count() and loc(".number").count()==10
    assert len(calls)==4 and not errors,(calls,errors)
    page.close()
    print(width,"OK")

if __name__=="__main__":
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH'))
        for w in (1440,390,320,1920):
            run(browser,w)
        browser.close()
