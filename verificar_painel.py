from playwright.sync_api import sync_playwright
import central as c
with sync_playwright() as w:
    nav=w.chromium.launch()
    pg=nav.new_page()
    errors=[]
    pg.on('pageerror',lambda err:errors.append(str(err)))
    pg.goto(c.BASE+'/#'+c.KEY.read_text())
    pg.wait_for_selector('#jobs article',timeout=6000)
    print(pg.locator('#total').inner_text(),pg.locator('#jobs article').count())
    pg.locator('#filter').select_option('preparada')
    print(pg.locator('#jobs article').first.inner_text()[:220])
    pg.set_viewport_size({'width':390,'height':844})
    print('Largura',pg.evaluate('document.body.scrollWidth'))
    pg.get_by_text('Pausar',exact=True).click()
    pg.wait_for_function("document.getElementById('health').textContent.includes('Pausado')",timeout=4000)
    pg.get_by_text('Iniciar / retomar',exact=True).click()
    pg.wait_for_function("document.getElementById('health').textContent.includes('Em execução')",timeout=4000)
    print('Erros',errors)
    assert not errors
    nav.close()

