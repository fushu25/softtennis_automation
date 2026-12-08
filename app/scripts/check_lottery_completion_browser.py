"""実Chromeで受付完了判定を検証する（外部サイト・Sheetsには接続しない）。

明示実行用: python3 -B app/scripts/check_lottery_completion_browser.py --driver <chromedriverのパス>
独立した一時プロファイルを使用し、data: URLの検証ページだけを開く。
"""

import argparse
import importlib
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.service import Service

APP_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_DIR))

from core.browser import InterruptibleWait


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--driver", type=Path, required=True)
    args = parser.parse_args()
    if not args.driver.is_file():
        parser.error("ローカルのChromeDriverを指定してください（自動ダウンロードは行いません）")

    module = importlib.import_module("tools.抽選申し込み")
    fixture = (Path(__file__).parent / "fixtures/lottery_complete.html").read_text(encoding="utf-8")
    receipt = BeautifulSoup(fixture, "html.parser").body.decode_contents()
    cases = []
    with tempfile.TemporaryDirectory(prefix="codes-completion-chrome-") as profile:
        options = webdriver.ChromeOptions()
        for option in [
            "--headless=new", "--disable-background-networking", "--disable-component-update",
            "--disable-sync", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
            "--host-resolver-rules=MAP * ~NOTFOUND", f"--user-data-dir={profile}",
        ]:
            options.add_argument(option)
        driver = webdriver.Chrome(service=Service(str(args.driver.resolve())), options=options)
        try:
            assert driver.capabilities["unhandledPromptBehavior"] == "dismiss and notify"
            browser = object.__new__(module.LotteryBrowser)
            browser.driver = driver
            browser.check_stopped = lambda: None
            browser.config = SimpleNamespace(apply_step_wait_sec=1, recaptcha_wait_sec=25, recaptcha_poll_sec=5)
            browser.wait = InterruptibleWait(driver, 3, browser.check_stopped)

            def page(body, script=""):
                html = (
                    '<!doctype html><meta charset="utf-8">'
                    '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
                    'script-src \'unsafe-inline\'; style-src \'unsafe-inline\'">'
                    + body + '<script>' + script + '</script>'
                )
                driver.get('data:text/html;charset=utf-8,' + quote(html))

            def passed(label):
                cases.append(label)
                print(f"PASS: {label}", flush=True)

            for label, body, expected in [
                ("提供HTMLの完了部分", receipt, True),
                ("カレンダーのみ", '<select id="bname"><option>光</option></select>', False),
                ("確認ページ", '<main id="confirm">申込み内容を確認してください<button id="btn-go">申込み</button></main>', False),
                ("エラーページ", '<main id="error">エラー画面</main>', False),
                ("非表示の完了記事", receipt.replace('id="fin-lottery"', 'id="fin-lottery" style="display:none"'), False),
                ("非表示の成功文言", receipt.replace('id="text-description"', 'id="text-description" style="display:none"'), False),
                ("完了見出しだけ", receipt.replace('抽選の申込みが完了しました。', ''), False),
                ("別ページの同じ文言", receipt.replace('id="plwdc1000"', 'id="other"'), False),
            ]:
                page(body)
                assert browser.is_application_complete() is expected, label
                passed(label)

            page('<main>読込み中</main>', 'setTimeout(()=>{document.body.innerHTML=' + json.dumps(receipt) + '},800)')
            assert not browser.is_application_complete()
            browser.wait.until(lambda _: browser.is_application_complete())
            passed("遅れて表示された完了ページ")

            confirm = '''<form name="form1" onsubmit="return false;">
              <select id="apply"><option value="0-0">選択</option><option value="2-1">申込み2件目</option></select>
              <button id="btn-go" type="button" onclick="sendLotApply(document.form1,gLotWInstLotApplyAction)">申込み</button>
            </form>'''
            script = '''
                window.gLotWInstLotApplyAction='submit';
                window.gWOpeTransLotInstSrchVacantAction='continue';
                window.events=[];
                window.sendLotApply=function(){
                    events.push(['send',document.getElementById('apply').value]);
                    const accepted=confirm('抽選申込処理を行います。よろしいですか？');
                    events.push(['confirmation',accepted]);
                    if(accepted){setTimeout(()=>{document.body.innerHTML=RECEIPT;events.push(['receipt'])},1200)}
                };
                window.doAction=function(){
                    events.push(['continue']);
                    document.body.innerHTML='<select id="bname"><option>光</option></select>';
                };
            '''.replace('RECEIPT', json.dumps(receipt))
            page(confirm, script)
            browser.submit_application(2)
            events = driver.execute_script('return events')
            assert events == [
                ['send', '2-1'], ['confirmation', False],
                ['send', '2-1'], ['confirmation', True], ['receipt'],
            ], events
            assert browser.is_application_complete()
            passed("通常アラートの初回スルー・次回許可後に完了確認（カレンダーへはまだ戻らない）")
            browser.continue_application()
            assert browser.is_lottery_page_ready()
            assert not browser.is_application_complete()
            assert driver.execute_script('return events[events.length-1]') == ['continue']
            passed("完了確認後のカレンダー復帰")

            page(confirm, script.replace("const accepted=confirm('抽選申込処理を行います。よろしいですか？');", 'const accepted=true;'))
            browser.submit_application(2)
            assert browser.is_application_complete()
            assert driver.execute_script("return events.filter(e=>e[0]==='send').length") == 1
            passed("直接完了した場合は再送しない")

            browser.config = SimpleNamespace(apply_step_wait_sec=0, recaptcha_wait_sec=0.3, recaptcha_poll_sec=0.05)
            page('<select id="bname"><option>光</option></select>')
            try:
                browser.wait_for_application_complete()
            except TimeoutError as exc:
                assert "申込み完了ページ" in str(exc)
            else:
                raise AssertionError("カレンダーだけで完了扱いになった")
            passed("完了文言がないままの待機はタイムアウト")
        finally:
            driver.quit()
    print(f"実Chrome検証: {len(cases)}件成功（実サイト・実シートへの操作なし）")


if __name__ == "__main__":
    main()
