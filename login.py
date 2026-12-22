from pathlib import Path
from playwright.sync_api import sync_playwright

perfil = Path("dados/navegador").resolve()

sites = {
    "LinkedIn": "https://www.linkedin.com/login",
    "Indeed": "https://br.indeed.com/",
    "InfoJobs": "https://www.infojobs.com.br/",
    "Catho": "https://www.catho.com.br/",
    "Gupy": "https://portal.gupy.io/"
}

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        user_data_dir=str(perfil),
        headless=False,
        no_viewport=True,
        args=["--start-maximized"]
    )

    try:
        for nome, url in sites.items():
            page = ctx.new_page()

            try:
                page.goto(url, wait_until="commit", timeout=30000)
                print(f"{nome}: aberto", flush=True)
            except Exception as e:
                print(f"{nome}: {e}", flush=True)

        print("\nFaca login nos cinco sites.")
        input("\nPressione ENTER somente depois de concluir os logins: ")

    finally:
        ctx.close()

    print("Sessoes salvas.")








