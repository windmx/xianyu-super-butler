"""验证人工验证会话的端到端流程（不依赖闲鱼真实风控）。

用本地 mock 滑块页验证修复后的 open_manual_session 链路：

1. 导航到惩罚页（mock）而不是首页 —— 滑块才会出现
2. _wait_for_captcha_present 检测到滑块，而不是把“没滑块”误判成“已完成”
3. 用户通过远程控制通道拖动滑块，滑块消失后取回 Cookie

真实场景里惩罚 URL 由 _fetch_live_verification_url / get_verification_url 提供；
这里直接用本地文件 URL 模拟，验证流程本身正确。
"""

import asyncio
import unittest
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "mock_captcha.html"
FIXTURE_URL = FIXTURE.resolve().as_uri()

try:
    from playwright.async_api import async_playwright
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False


async def _ensure_chromium():
    """浏览器未安装时跳过，避免 CI 因缺 chromium 失败。"""
    if not PLAYWRIGHT_AVAILABLE:
        raise unittest.SkipTest("需要 playwright")
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"],
            )
            await browser.close()
    except Exception as exc:
        raise unittest.SkipTest(f"Playwright 浏览器不可用: {exc}") from exc


async def _run_flow():
    """在 mock 页上跑完整人工验证流程。"""
    from utils.captcha_remote_control import captcha_controller
    from utils.manual_captcha import (
        CAPTCHA_PRESENT_TIMEOUT,
        _wait_for_captcha_present,
    )

    playwright = await async_playwright().start()
    browser = await playwright.chromium.launch(
        headless=True,
        args=["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"],
    )
    try:
        context = await browser.new_context(viewport={"width": 800, "height": 600})
        page = await context.new_page()
        await page.goto(FIXTURE_URL, wait_until="domcontentloaded")
        await asyncio.sleep(0.5)

        appeared = await _wait_for_captcha_present(page, timeout=CAPTCHA_PRESENT_TIMEOUT)
        if not appeared:
            return {"ok": False, "stage": "captcha_not_present"}

        await captcha_controller.create_session("mock-account", page)

        box_handle = await page.query_selector("#nc_scale")
        box_bbox = await box_handle.bounding_box()
        start_x = box_bbox["x"] + 20
        y = box_bbox["y"] + 20
        await page.mouse.move(start_x, y)
        await page.mouse.down()
        for step in range(1, 9):
            await page.mouse.move(start_x + step * 55, y + 2, steps=3)
            await asyncio.sleep(0.05)
        await page.mouse.up()

        await asyncio.sleep(1)
        completed = await captcha_controller.check_completion("mock-account")
        return {"ok": completed, "stage": "done" if completed else "not_completed"}
    finally:
        await browser.close()
        await playwright.stop()


@unittest.skipUnless(PLAYWRIGHT_AVAILABLE, "需要 playwright")
class ManualCaptchaFlowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await _ensure_chromium()

    async def test_flow_detects_slider_and_completes_after_drag(self):
        result = await _run_flow()
        self.assertTrue(result["ok"], f"流程失败于阶段: {result['stage']}")

    async def test_wait_for_captcha_present_detects_slider(self):
        from utils.manual_captcha import _wait_for_captcha_present

        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"],
            )
            try:
                page = await browser.new_page()
                await page.goto(FIXTURE_URL, wait_until="domcontentloaded")
                await asyncio.sleep(0.3)
                self.assertTrue(await _wait_for_captcha_present(page, timeout=10))
            finally:
                await browser.close()

    async def test_wait_for_captcha_present_returns_false_on_blank_page(self):
        """无滑块页面（如闲鱼首页）必须返回 False，不能误判为已出现。"""
        from utils.manual_captcha import _wait_for_captcha_present

        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"],
            )
            try:
                page = await browser.new_page()
                await page.set_content("<html><body><p>hello</p></body></html>")
                self.assertFalse(await _wait_for_captcha_present(page, timeout=3))
            finally:
                await browser.close()


if __name__ == "__main__":
    unittest.main()
