import os
from playwright.sync_api import sync_playwright


list_path = r'/Users/vito/Workspace/projects/sherlock/燕京啤酒一期项目需求.txt'
save_path = r'/Users/vito/Downloads/燕京啤酒/'


def get_list():
    result = []
    with open(list_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()

    for line in lines[1:]:
        line = line.strip()

        if not line:
            continue

        parts = line.split(',')

        if len(parts) < 2:
            continue

        item_id = parts[0]
        name = parts[1]
        path = f'{save_path}/燕京啤酒-{item_id}-{name}.pdf'
        url = f'https://dms.360scm.com/dms/dev/dev_view_rq.html?menuid=119&reqid={item_id}'

        result.append({'id': item_id, 'name': name, 'path': path, 'url': url})
    return result

request_list = get_list()

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)

    page = browser.new_page()
    page.goto('https://dms.360scm.com/dms/login.aspx')
    page.wait_for_load_state('networkidle')

    page.fill('input[id="name"]', 'vitosu')
    page.fill('input[id="password"]', '000000')
    page.click('button')

    page.wait_for_load_state('networkidle')

    for item in request_list:
        page.goto(item['url'], wait_until='networkidle')
        page.wait_for_load_state('networkidle')
        page.evaluate('''() => {
            document.querySelectorAll('fieldset').forEach((el, i) => {
                if (i >= 2) el.remove();
            });
            const firstFitem2 = document.querySelector('.fitem2');
            if (firstFitem2 && firstFitem2.parentElement) {
                Array.from(firstFitem2.parentElement.children).forEach(child => {
                    if (child !== firstFitem2) child.remove();
                });
            }
            document.querySelector('#plogo')?.remove();
            document.querySelector('.tabs')?.remove();
            
        }''')
        page.pdf(path=item['path'], format='A2')

    page.close()
    browser.close()
