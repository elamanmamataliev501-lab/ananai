import asyncio
import json
import os
import re

import shutil
from urllib.parse import urlsplit, parse_qs
from playwright.async_api import async_playwright, expect

SITES = ['https://ananai.vercel.app/', 'https://elamanmamataliev501-lab.github.io/ananai/']

async def check_stock_controls(owner, browser, url):
    # Two independent storefront sessions share a disposable item. Production orders
    # and the owner's real inventory are never modified by this browser test.
    guest_context = await browser.new_context(viewport={'width': 390, 'height': 844})
    guest = await guest_context.new_page()
    item = {}
    async def save(route):
        body = route.request.post_data_json
        assert route.request.headers['authorization'] == 'Bearer test-local-only'
        assert body['expected_version'] == item.get('version')
        version = item.get('version', 0) + 1
        item.update(body['item'], version=version)
        await route.fulfill(json=item)
    async def listed(route):
        await route.fulfill(json=[item] if item else [])
    async def revision(route):
        await route.fulfill(json=[{'revision': item.get('version', 0)}])
    listing = '**/rpc/ananai_page'
    saving = '**/rpc/ananai_save_item'
    await owner.route(listing, listed)
    await owner.route(saving, save)
    await guest.route(listing, listed)
    await guest.route('**/ananai_revision?*', revision)
    await guest.route('**/ananai_items?*', listed)
    try:
        await owner.get_by_role('button', name='+ Новый товар', exact=True).click()
        await expect(owner.get_by_role('dialog', name='Товар', exact=True)).to_be_visible()
        status = owner.locator('#de select[data-f="in_stock"]')
        await expect(status.locator('..')).to_contain_text('Наличие товара')
        await expect(status).to_have_value('true')
        await owner.locator('#de [data-f="name"]').fill('QA модель')
        await status.select_option(label='Нет в наличии')
        await owner.get_by_role('button', name='Сохранить товар').click()
        await expect(owner.locator('#de')).not_to_be_visible()
        assert item['in_stock'] is False
        await guest.goto(url, wait_until='domcontentloaded')
        card = guest.get_by_role('button', name='QA модель, нет в наличии', exact=True)
        await expect(card).to_contain_text('Нет в наличии')
        await card.click()
        await expect(guest.locator('#dm .stock-out')).to_have_text('Нет в наличии')
        await expect(guest.get_by_role('button',name='Добавить в заказ')).to_be_disabled()
        await owner.locator('[data-edit="' + item['id'] + '"]').click()
        await expect(status).to_have_value('false')
        await status.select_option(label='В наличии')
        await owner.get_by_role('button', name='Сохранить товар').click()
        await expect(owner.locator('#de')).not_to_be_visible()
        assert item['in_stock'] is True
        # Leave the guest's open product intact through the normal revision poll.
        add = guest.locator('#dm [data-add]')
        await expect(add).to_be_enabled(timeout=35000)
        await add.click()
        await expect(guest.locator('#note')).to_contain_text('Добавлено в заказ')
        print('PASS new item defaults, owner unavailability, customer order block, restock in open guest catalog:',url,flush=True)
    finally:
        await guest_context.close()
        await owner.unroute(listing, listed)
        await owner.unroute(saving, save)


async def check(browser, url):
    ctx = await browser.new_context(viewport={'width': 390, 'height': 844})
    page = await ctx.new_page()
    page.set_default_timeout(40000)
    errors = []
    page.on('pageerror', lambda err: errors.append(str(err)))
    await page.goto(url, wait_until='domcontentloaded')
    await page.locator('#catalogSearch').fill('Майка Супрем с принтом')
    card=page.locator('[data-open="p0"]')
    await expect(card.locator('img')).to_have_attribute('src', re.compile('/shop/5bca4842'))
    await card.click()
    await page.locator('[data-view-photo]').click()
    await expect(page.locator('#productPhoto')).to_be_visible()
    await page.locator('[data-photo-size]').click()
    await expect(page.locator('[data-photo-size]')).to_have_attribute('aria-pressed','true')
    await page.locator('#productPhoto [data-close]').click()
    await expect(page.locator('#dm')).to_be_visible()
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
    await page.evaluate("sessionStorage.setItem('qaLegacyCart','1')")
    await page.add_init_script("""if (sessionStorage.getItem('qaLegacyCart')) {
      sessionStorage.removeItem('qaLegacyCart');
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
    event_path = os.getenv('GITHUB_EVENT_PATH')
    event = json.load(open(event_path)) if event_path else {}
    live = url == SITES[0] and '[live-checkout]' in (event.get('head_commit') or {}).get('message','')
    await page.locator('#cc').fill('ANANAI storefront checkout QA ' + os.getenv('GITHUB_RUN_ID','local'))
    submissions, messages = [], []
    number = [707]
    async def submit(route):
        body = route.request.post_data_json
        assert body['p_lines'][0]['id']=='p0' and body['p_lines'][0]['quantity']==5
        submissions.append(body['p_key'])
        if live:
            response = await route.fetch()
            assert response.ok, await response.text()
            number[0] = await response.json()
            print('QA receipt', number[0], flush=True)
        await route.abort()  # Simulate a lost acknowledgement.
    async def lookup(route):
        assert route.request.post_data_json['p_key']==submissions[0]
        if live: await route.continue_()
        else: await route.fulfill(status=200,json=number[0])
    async def whatsapp(route):
        messages.append(True)
        await route.abort()
    await page.route('**/rpc/ananai_order_submit',submit)
    await page.route('**/rpc/ananai_order_receipt',lookup)
    await page.route('https://wa.me/**',whatsapp)
    await page.locator('#deliveryForm button[type=submit]').click()
    await expect(page.locator('#orderNote')).to_contain_text('минимальный заказ — 5 шт.')
    assert not submissions
    await page.locator('[data-cq][data-d="1"]').click()
    await expect(page.locator('#ct')).to_contain_text('5 шт.')
    await page.locator('#deliveryForm button[type=submit]').click()
    await expect(page.locator('#orderNote')).to_contain_text('Не удалось получить подтверждение')
    await expect(page.locator('#ct')).to_contain_text('425')
    await page.locator('#deliveryForm button[type=submit]').click()
    await expect(page.locator('#orderDone')).to_be_visible()
    await expect(page.locator('#doneNumber')).to_have_text('Ваш заказ № ' + str(number[0]))
    assert not messages and len(submissions)==1 and page.url.startswith(url)
    await page.get_by_text('Продолжить покупки',exact=True).click()
    await expect(page.locator('#bar')).not_to_have_class('on')
    # Exercise the inbox UI with an isolated browser session. Database owner/guest access
    # is tested separately under the actual database roles, without exposing owner credentials to CI.
    await page.route('**/auth/v1/token?grant_type=password', lambda route: route.fulfill(json={
        'user':{'id':'qa-user'},'access_token':'test-local-only','expires_at':4102444800}))
    await page.route('**/rest/v1/admins?*',lambda route:route.fulfill(json=[{'user_id':'qa-user'}]))
    async def inbox(route):
        assert route.request.headers.get('authorization') == 'Bearer test-local-only'
        await route.fulfill(json=[{'id':number[0],'created_at':'2026-12-07T00:00:00Z','units':5,'total':425,'unpriced_units':0,
            'customer':{'name':'Проверка магазина','phone':'+996000000000','city':'Бишкек','method':'Самовывоз'},
            'items':[{'name':'Майка Супрем с принтом','art':'АРТ-007','color':'Как на фото','size':'62','quantity':5,'price':85,
                      'image':'shop/5bca484260052a1ae3392c4264b61297d3bede8d5e7d278e5b09a8afcaf95448.jpg'}]}])
    await page.route('**/rest/v1/ananai_orders?*',inbox)
    await page.route('**/auth/v1/logout?*',lambda route:route.fulfill(status=204))
    await page.get_by_text('Для владельца',exact=True).click()
    await page.locator('#email').fill('qa@example.invalid')
    await page.locator('#pass').fill('browser-fixture')
    await page.locator('#loginForm button').click()
    await page.locator('#ownerOrders').click()
    entry = page.locator('#ownerOrdersList details[data-order="' + str(number[0]) + '"]')
    await entry.locator('summary').click()
    await expect(entry).to_contain_text('Проверка магазина')
    await expect(entry).to_contain_text('425')
    await expect(entry).to_contain_text('Майка Супрем с принтом')
    assert await entry.locator('img').count()==1
    await page.locator('#ordersDialog [data-close]').click()
    await check_stock_controls(page, browser, url)
    await page.locator('[data-exit]').click()
    print('PASS checkout, retry and owner inbox display',flush=True)
    for product,minimum in [('q0401',6),('q1911',2),('p37',3),('p82504b30-7aba-458a-bb39-d1ddd7e11a0d',4),('p686af346-80ae-42ba-8e9d-108e34aa1110',10),('pmwux3mml',1),('q3010',1),('p36',1),('p13',6)]:
        await page.goto(url+'#model='+product,wait_until='domcontentloaded')
        await expect(page.locator('#dm[open]')).to_be_visible()
        await expect(qty).to_have_attribute('min',str(minimum))
        await expect(qty).to_have_value(str(minimum))
        await page.locator('#dm [data-close]').click()
    assert not errors, errors
    print('PASS',url,'package defaults 2/3/4/5/6/10, unmarked and unspecified products, manual quantity, single-unit increments, cart, in-catalog checkout and photo viewer',flush=True)
    await ctx.close()


async def check_window(browser, url, width, motion):
    ctx = await browser.new_context(viewport={'width': width, 'height': 844},
                                    reduced_motion=motion, is_mobile=width < 680, has_touch=width < 680)
    page = await ctx.new_page()
    try:
        media_requests = []
        page.on('request', lambda req: media_requests.append(req.url) if 'teddy-' in req.url else None)
        await page.goto(url, wait_until='domcontentloaded')
        scene = page.locator('.shop-window')
        garment = page.locator('.window-garment')
        toggle = page.locator('.window-motion')
        poster = page.locator('.window-bear')
        canvas = page.locator('.window-performance')
        pixels = lambda: canvas.evaluate("c => c.toDataURL()")
        pose = lambda: garment.evaluate("el => getComputedStyle(el).transform")
        await expect(garment).to_be_visible()
        await expect(garment).to_have_attribute('src', './assets/window-bodysuit.webp')
        await expect(poster).to_have_attribute('src', './assets/teddy-hf-poster.webp')
        await expect(scene.locator('.window-credit')).to_have_count(0)
        await page.wait_for_function("document.querySelector('.window-garment').naturalWidth > 0")
        assert await page.evaluate("document.querySelector('.cover').scrollWidth <= innerWidth + 1")
        await page.wait_for_function("document.querySelector('.window-bear').naturalWidth > 0")
        if motion == 'reduce':
            await expect(toggle).to_be_hidden()
            await expect(garment).to_have_css('animation-name','none')
            await expect(poster).to_be_visible()
            assert not any('entrance.webp' in u or 'idle.webp' in u for u in media_requests)
        else:
            await expect(scene).to_have_attribute('data-scene', 'entrance', timeout=25000)
            await toggle.click()
            await expect(scene.locator('.window-traveller')).to_have_css('animation-play-state','paused')
            await garment.evaluate("async e => { await Promise.all(e.getAnimations().map(a => a.ready)); await new Promise(requestAnimationFrame); }")
            frame, angle = await pixels(), await pose()
            await page.wait_for_timeout(250)
            assert frame == await pixels(), f'Teddy continued during pause on {url} at {width}px'
            assert angle == await pose(), f'Garment continued during pause on {url} at {width}px'
            await toggle.click()
            await expect(garment).to_have_css('animation-play-state','running')
            await expect(scene).to_have_attribute('data-scene','idle',timeout=16000)
            await expect(canvas).to_be_visible()
            await expect(toggle).to_be_visible()
            assert any('teddy-hf-entrance.webp' in u for u in media_requests)
            assert any('teddy-hf-idle.webp' in u for u in media_requests)
            # The bear layer is composited over the display beside the separate garment.
            transparent, opaque = await canvas.evaluate("""c => {
              const data = c.getContext('2d').getImageData(0,0,c.width,c.height).data;
              let clear = 0, solid = 0;
              for (let i = 3; i < data.length; i += 4) {
                clear += data[i] === 0; solid += data[i] > 220;
              }
              return [clear / (data.length / 4), solid / (data.length / 4)];
            }""")
            assert transparent > .20 and opaque > .08, (transparent, opaque)
            frame, angle = await pixels(), await pose()
            await page.wait_for_timeout(550)
            assert frame != await pixels() and angle != await pose()
            await toggle.click()
            await expect(toggle).to_have_attribute('aria-pressed','true')
            await expect(garment).to_have_css('animation-play-state','paused')
            await garment.evaluate("async e => { await Promise.all(e.getAnimations().map(a => a.ready)); await new Promise(requestAnimationFrame); }")
            frame, angle = await pixels(), await pose()
            await page.wait_for_timeout(330)
            assert frame == await pixels(), f'Teddy continued during pause on {url} at {width}px'
            assert angle == await pose(), f'Garment continued during pause on {url} at {width}px'
            await toggle.click()
            await page.locator('#toc').evaluate("el=>el.scrollIntoView({behavior:'instant'})")
            await expect(garment).to_have_css('animation-play-state','paused')
            frame = await pixels()
            await page.wait_for_timeout(230)
            assert frame == await pixels()
            await scene.evaluate("el=>el.scrollIntoView({behavior:'instant'})")
            await expect(garment).to_have_css('animation-play-state','running')
            media_requests.clear()
            await page.reload(wait_until='domcontentloaded')
            await expect(scene).to_have_attribute('data-scene','idle',timeout=15000)
            assert not any('entrance.webp' in u for u in media_requests)
            await page.emulate_media(reduced_motion='reduce')
            await expect(canvas).to_be_hidden()
            await expect(poster).to_be_visible()
            await expect(toggle).to_be_hidden()
            await page.emulate_media(reduced_motion='no-preference')
            await expect(canvas).to_be_visible()
        await page.get_by_role('link', name='Открыть каталог', exact=True).click()
        await page.wait_for_url('**/#toc')
        await page.wait_for_function("Math.abs(document.getElementById('toc').getBoundingClientRect().top) < 3")
        contents = page.get_by_role('navigation', name='Содержание')
        link = contents.get_by_role('link').first
        await expect(link).to_be_visible()
        await page.locator('#secs .pc').first.wait_for()
        name = await link.locator('span').inner_text()
        background = await contents.evaluate('el => getComputedStyle(el).backgroundImage')
        assert all('contents-' + image + '.webp' in background for image in ['bodysuit','teddy','booties-rattle','linen'])
        assert await contents.evaluate('el => el.getBoundingClientRect().right <= innerWidth + 1')
        columns = await page.locator('.cards').first.evaluate('el => getComputedStyle(el).gridTemplateColumns')
        await page.evaluate("""() => document.addEventListener('click', event => {
            const link = event.target.closest('#toc a');
            if (link) window.tapFrames = link.getAnimations().map(a => ({
                frames: a.effect.getKeyframes().map(f => f.transform),
                duration: a.effect.getTiming().duration
            }));
        })""")
        if width < 680:
            await link.tap()
        else:
            await link.press('Enter')
        await page.wait_for_url('**/#s0')
        await expect(page.locator('#category')).to_have_value(name)
        await expect(page.locator('#secs .sh h2')).to_have_count(1)
        await expect(page.locator('#secs .sh h2')).to_have_text(name)
        await expect(page.locator('dialog[open]')).to_have_count(0)
        frames = await page.evaluate('window.tapFrames')
        if motion == 'reduce':
            assert frames == []
        else:
            assert len(frames) == 1 and 0 < frames[0]['duration'] <= 250
            scales = [float(re.fullmatch(r'scale\(([.0-9]+)\)', frame).group(1)) for frame in frames[0]['frames']]
            assert scales[0] == scales[-1] == 1 and 1 < max(scales) <= 1.04
        await expect(link).to_have_css('transform','none')
        await expect(page.locator('.cards').first).to_have_css('grid-template-columns',columns)
        print(f'PASS illustrated contents, section tap and unchanged product grid {width}px {motion}: {url}', flush=True)
        assert 'nursery-flight.webp' in await page.locator('#secs').evaluate("e=>getComputedStyle(e).backgroundImage")
        await page.locator('.pc').first.click()
        await expect(page.locator('#dm')).to_be_visible()
        print(f'PASS shop window, catalog and product {width}px {motion}: {url}', flush=True)
    finally:
        await ctx.close()

async def main():
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(executable_path=shutil.which('google-chrome'),args=['--no-sandbox'])
        results = await asyncio.gather(*(check(browser, url) for url in SITES), return_exceptions=True)
        for url, result in zip(SITES, results):
            if isinstance(result, Exception):
                raise RuntimeError(url) from result
        for width, motion in [(390, 'no-preference'), (320, 'reduce'), (1366, 'no-preference')]:
            await asyncio.gather(*(check_window(browser, url, width, motion) for url in SITES))
        await browser.close()

asyncio.run(main())

