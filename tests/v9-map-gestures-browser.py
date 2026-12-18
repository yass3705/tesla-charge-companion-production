"""Exercise the production map with Chromium mouse and multitouch input."""
from pathlib import Path
from playwright.sync_api import sync_playwright

bridge = Path(__file__).resolve().parents[1] / 'v9-production-shell/bridge.js'
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox'])
    for width in [1280, 390]:
        page = browser.new_page(viewport={'width': width, 'height': 840}, has_touch=True)
        page.route('https://**', lambda route: route.abort())
        page.set_content('<main><div id="results"></div></main>')
        page.evaluate('window.__TCC_V9_SHELL__={ready:true}')
        page.add_script_tag(path=str(bridge))
        page.evaluate("""() => {
          window.TCCV9MapPriceEngine={summarizeZones:()=>[]};
          TCCV9ProductionShell.renderMapSummary(window,{query:{origin:{lat:49.49,lon:0.11}}},[]);
        }""")
        page.locator('.v9-view-map').click()
        canvas = page.locator('.v9-real-map')
        box = canvas.bounding_box()
        x, y = int(box['x']+box['width']/2), int(box['y']+box['height']/2)
        def zoom():
            return page.locator('#v9MapSummary').evaluate('el=>el._v9MapView.zoom')
        initial = zoom()
        page.mouse.dblclick(x, y)
        assert zoom() == initial+1
        page.get_by_role('button', name='Dézoomer', exact=True).click()
        assert zoom() == initial
        client = page.context.new_cdp_session(page)
        def touch(kind, distance=None):
            points = [] if distance is None else [
                {'x': x+sign*distance, 'y': y, 'id': i}
                for i, sign in enumerate([-1, 1], 1)]
            client.send('Input.dispatchTouchEvent', {'type': kind, 'touchPoints': points})
        touch('touchStart', 20)
        touch('touchMove', 44)
        assert zoom() == initial+1
        touch('touchMove', 10)
        page.wait_for_function('z=>document.querySelector("#v9MapSummary")._v9MapView.zoom===z', arg=initial-1, timeout=3000)
        touch('touchEnd')
        page.get_by_role('button', name='Zoomer', exact=True).click()
        assert zoom() == initial
        print(width, 'double-click, pinch in/out and zoom controls OK')
        page.close()
    browser.close()
