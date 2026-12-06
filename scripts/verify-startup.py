"""Compare cold starts and exercise save compatibility before publishing Pages."""
import asyncio
import functools
import gzip
import io
import re
import shutil
import statistics
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.async_api import async_playwright


class StaticHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_head(self):
        path = Path(self.translate_path(self.path))
        if path.is_dir():
            path = path / "index.html"
        if path.is_file() and path.suffix in {".html", ".css", ".js"}:
            data = gzip.compress(path.read_bytes(), compresslevel=4)
            self.send_response(200)
            self.send_header("Content-Type", self.guess_type(str(path)))
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            return io.BytesIO(data)
        return super().send_head()


async def measure(browser, url, width, height):
    context = await browser.new_context(viewport=dict(width=width, height=height),
                                        is_mobile=width < 500, has_touch=width < 500)
    page = await context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    cdp = await context.new_cdp_session(page)
    await cdp.send("Network.enable")
    await cdp.send("Network.emulateNetworkConditions", dict(
        offline=False, latency=65, downloadThroughput=1_600_000, uploadThroughput=1_000_000))
    await page.goto(url, wait_until="domcontentloaded")
    await page.get_by_role("button", name=re.compile("確認小隊")).wait_for()
    result = await page.evaluate("""() => [
      performance.getEntriesByType('navigation')[0].domContentLoadedEventEnd,
      performance.getEntriesByType('resource').filter(r => r.initiatorType === 'script').length
    ]""")
    await context.close()
    assert not errors, errors
    return result


async def battle(browser, origin, width, height):
    ctx = await browser.new_context(viewport=dict(width=width, height=height),
                                    is_mobile=width < 500, has_touch=width < 500)
    page = await ctx.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    await page.goto(origin + "/baseline/", wait_until="domcontentloaded")
    await page.get_by_role("button", name=re.compile("確認小隊")).click()
    await page.evaluate("save()")
    expected = await page.evaluate("JSON.stringify([s.phase,s.floor,s.party,s.hand,s.deck])")
    await page.goto(origin + "/public/", wait_until="domcontentloaded")
    assert expected == await page.evaluate("JSON.stringify([s.phase,s.floor,s.party,s.hand,s.deck])")
    await page.get_by_role("button", name="進入第一場遭遇").click()
    await page.wait_for_function("s.phase==='battle' && s.auto.clock>0")
    await page.wait_for_function("s.party.some(p=>p.hp<p.max)", timeout=40000)
    await page.wait_for_function("!sceneMotion && document.querySelector('.field-enemy .hunt-enemy[data-state=idle]')", timeout=15000)
    await page.evaluate("()=>{s.auto.paused=true;clearFX();render();save()}")
    state = "JSON.stringify([s.phase,s.floor,s.party.map(p=>p.hp),s.hand,s.targetEnemyId])"
    expected = await page.evaluate(state)
    await page.reload(wait_until="domcontentloaded")
    assert expected == await page.evaluate(state)
    assert await page.locator(".field-enemy .hunt-enemy img").first.evaluate("i=>i.decode().then(()=>i.naturalWidth>0)")
    for key in ['trainingSword', 'oathSword', 'crownSword', 'bastionLance', 'dragonLance', 'judgmentCrown']:
        await page.evaluate("key => showGearCodex({query: GEAR[key].name, selected: key})", key)
        img = page.locator(".gear-codex-detail .gear-art img").first
        assert await img.get_attribute("src") == f"assets/gear-painted/{key}-v3.webp"
        assert await img.evaluate("img => img.decode().then(() => img.naturalWidth === 512 && img.naturalHeight === 512)")
    print(f"PASS {width} six unique knight item icons in equipment codex", flush=True)
    assert not errors, errors
    await ctx.close()


async def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(StaticHandler, directory="."))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(executable_path=shutil.which("google-chrome"), args=["--no-sandbox"])
        for w,h in [(390,844), (1280,800)]:
            samples = {"baseline": [], "public": []}
            for _ in range(3):
                for variant, values in samples.items():
                    values.append(await measure(browser, f"{origin}/{variant}/", w, h))
            for variant, values in samples.items():
                print(f"METRIC {w} {variant}: {statistics.median(v[0] for v in values):.0f} ms, {values[0][1]} JS requests", flush=True)
            assert statistics.median(v[0] for v in samples["public"]) < statistics.median(v[0] for v in samples["baseline"])
            await battle(browser, origin, w, h)
            print(f"PASS {w} old save, encounter, hit, recovery, sprite and reload", flush=True)
        await browser.close()
    server.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
