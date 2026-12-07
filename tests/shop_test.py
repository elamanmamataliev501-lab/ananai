import asyncio
import json
import shutil
from urllib.parse import urlsplit, parse_qs
from playwright.async_api import async_playwright, expect

SITES = ['https://ananai.vercel.app/', 'https://elamanmamataliev501-lab.github.io/ananai/']

async def check(browser, url):
    ctx = await browser.new_context(viewport={'width': 390, 'height': 844})
    page = await ctx.new_page()
    page.set_default_timeout(40000)
    errors = []
    page.on('pageerror', lambda err: errors.append(str(err)))
    await page.goto(url, wait_until='domcontentloaded')
    await page.locator('#catalogSearch').fill('Майка Супрем с принтом')
    await page.locator('[data-open="p0"]').click()
    qty = page.locator('#qi')
    await expect(qty).to_have_value('5')
    await expect(qty).to_have_attribute('min', '5')
    await page.locator('[data-q="-1"]').click()
    await expect(qty).to_have_value('5')
    await page.locator('[data-si]').first.click()
    await qty.fill('4')
    await page.locator('[data-add]').click()
    await expect(page.locator('#note')).to_contain_text('от 5')
    await qty.fill('5')
    await page.locator('[data-q="1"]').click()
    await expect(qty).to_have_value('6')
    await page.locator('[data-add]').click()
    await page.locator('#dm [data-close]').click()
    await page.locator('[data-cart]').click()
    minus=page.locator('[data-cq][data-d="-1"]')
    await minus.click()
    await expect(minus).to_be_disabled()
    await expect(page.locator('#ct')).to_contain_text('5 шт.')
    await expect(page.locator('#ct')).to_contain_text('425')
    # This browser's saved cart represents an order made before package minimums existed.
    await page.evaluate("""() => {
      const k='ananai_catalog_cart_v2',lines=JSON.parse(localStorage.getItem(k));
      lines[0].q=1;localStorage.setItem(k,JSON.stringify(lines));
    }""")
    await page.reload(wait_until='domcontentloaded')
    await page.locator('[data-cart]').click()
    await expect(page.locator('#cl .note')).to_contain_text('Минимум 5')
    await page.locator('#cn').fill('Проверка магазина')
    await page.locator('#phone').fill('+996000000000')
    await page.locator('#city').fill('Бишкек')
    await page.locator('#method').select_option('Самовывоз')
    messages=[]
    async def whatsapp(route):
        messages.append(parse_qs(urlsplit(route.request.url).query)['text'][0])
        await route.fulfill(status=200, body='Captured without sending')
    await page.route('https://wa.me/**',whatsapp)
    await page.locator('#deliveryForm button[type=submit]').click()
    await expect(page.locator('#orderNote')).to_contain_text('минимальный заказ — 5 шт.')
    assert not messages
    await page.locator('[data-cq][data-d="1"]').click()
    await expect(page.locator('#ct')).to_contain_text('5 шт.')
    await page.locator('#deliveryForm button[type=submit]').click()
    await page.wait_for_url('https://wa.me/**')
    assert len(messages)==1 and '5 шт.' in messages[0] and '425' in messages[0]
    for product,minimum in [('q0401',6),('q1911',2),('p37',3),('p82504b30-7aba-458a-bb39-d1ddd7e11a0d',4),('p686af346-80ae-42ba-8e9d-108e34aa1110',10),('pmwux3mml',1),('q3010',1),('p36',1),('p13',1)]:
        await page.goto(url+'#model='+product,wait_until='domcontentloaded')
        await expect(page.locator('#dm[open]')).to_be_visible()
        await expect(qty).to_have_attribute('min',str(minimum))
        await expect(qty).to_have_value(str(minimum))
        await page.locator('#dm [data-close]').click()
    assert not errors, errors
    print('PASS',url,'package defaults 2/3/4/5/6/10, unmarked and unspecified products, manual quantity, single-unit increments, cart, checkout and WhatsApp handoff',flush=True)
    await ctx.close()


async def check_window(browser, url, width, motion):
    ctx = await browser.new_context(viewport={'width': width, 'height': 844},
                                    reduced_motion=motion, is_mobile=width < 680)
    page = await ctx.new_page()
    try:
        await page.goto(url, wait_until='domcontentloaded')
        garment = page.locator('.window-garment')
        toggle = page.locator('.window-motion')
        await expect(garment).to_be_visible()
        await page.wait_for_function("""Array.from(document.querySelectorAll('.cover img'))
            .every(image => image.complete && image.naturalWidth > 0)""")
        assert await page.evaluate("document.querySelector('.cover').scrollWidth <= innerWidth + 1")
        if motion == 'reduce':
            await expect(toggle).to_be_hidden()
            await expect(garment).to_have_css('animation-name', 'none')
        else:
            await expect(garment).to_have_css('animation-play-state', 'running')
            await page.wait_for_function("document.querySelector('.window-garment').getAnimations()[0]?.currentTime > 180")
            await toggle.click()
            await expect(toggle).to_have_attribute('aria-pressed', 'true')
            await expect(garment).to_have_css('animation-play-state', 'paused')
            await toggle.click()
            await expect(garment).to_have_css('animation-play-state', 'running')
        await page.get_by_role('link', name='Открыть каталог', exact=True).click()
        await page.wait_for_url('**/#toc')
        await expect(page.locator('#toc a').first).to_be_visible()
        if motion != 'reduce':
            await expect(garment).to_have_css('animation-play-state', 'paused')
        await page.locator('.pc').first.click()
        await expect(page.locator('#dm')).to_be_visible()
        print(f'PASS shop window, catalog and product {width}px {motion}: {url}', flush=True)
    finally:
        await ctx.close()

async def main():
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(executable_path=shutil.which('google-chrome'),args=['--no-sandbox'])
        for width, motion in [(390, 'no-preference'), (320, 'reduce'), (1366, 'no-preference')]:
            await asyncio.gather(*(check_window(browser, url, width, motion) for url in SITES))
        await asyncio.gather(*(check(browser, url) for url in SITES))
        await browser.close()

asyncio.run(main())
