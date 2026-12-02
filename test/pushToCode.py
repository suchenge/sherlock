import requests
import os
import time


def push_shipping_order(whgid: str, shipping_order_id: str) -> dict:
    url = "https://wms.yanjing.com.cn/yjpj.WMS7.OpenApi/v2/ShippingOrderSvc/ShippingOrderPushCodePlatform"

    headers = {
        "accept": "application/json, text/plain, */*",
        "accept-language": "zh-CN,zh;q=0.9",
        "authorization": "Token",
        "content-type": "application/json",
        "origin": "https://wms.yanjing.com.cn",
        "priority": "u=1, i",
        "qt-rq-tk": "6bddf34daef94ddbba11c8461e0423ed",
        "referer": "https://wms.yanjing.com.cn/yjpj.wms.ui/",
        "sec-ch-ua": '"Not=A?Brand";v="99", "Google Chrome";v="151", "Chromium";v="151"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
        "sec-fetch-dest": "empty",
        "sec-fetch-mode": "cors",
        "sec-fetch-site": "same-origin",
        "token": "6bddf34daef94ddbba11c8461e0423ed",
        "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36",
        "whgid": whgid,
    }

    payload = {
        "whId": whgid,
        "shippingOrderId": shipping_order_id,
    }

    response = requests.post(url, headers=headers, json=payload, timeout=60)
    return response.json()


def batch_push_shipping_order(file_path: str) -> tuple[list[dict], int, int]:
    whgid = os.path.basename(file_path).replace(".txt", "")
    stats_file = file_path.replace(".txt", ".success.txt")
    failed_file = file_path.replace(".txt", ".failed.txt")

    with open(file_path, "r", encoding="utf-8") as f:
        shipping_order_ids = [line.strip() for line in f if line.strip()]

    success_count = 0
    failed_count = 0
    results = []

    total = len(shipping_order_ids)
    total_len = len(str(total))
    run_count = 0

    for shipping_order_id in shipping_order_ids:
        error_message = None

        try:
            run_count += 1
            result = push_shipping_order(whgid, shipping_order_id)
            results.append(result)

            if result.get("flag"):
                success_count += 1
                print(f"[{shipping_order_id}] {result}")

                with open(stats_file, "a", encoding="utf-8") as f:
                    f.write(f"{shipping_order_id}\n")
            else:
                error_content = result.get("errorMessage")

                if error_content is not None and '：' in error_content:
                    error_message = error_content.split("：")[0]
                else:
                    error_message = error_content

        except Exception as e:
            error_message = e.args[0].args[0]

        if error_message:
            failed_count += 1

            run_count_info = str(run_count).zfill(total_len)
            print(f"[{total} - {run_count_info}] [{shipping_order_id}] {error_message}")

            error_title = error_message[:50]
            failed_file_path = failed_file.replace('failed', f'failed.{error_title}')

            with open(f'{failed_file_path}', "a", encoding="utf-8") as f:
                f.write(f"[{shipping_order_id}]: {error_message}\n")

        # 每处理一条就从原文件移除
        remaining = [sid for sid in shipping_order_ids if sid != shipping_order_id]

        with open(file_path, "w", encoding="utf-8") as f:
            for sid in remaining:
                f.write(sid + "\n")
        shipping_order_ids = remaining

    return results, success_count, failed_count


if __name__ == "__main__":
    wh_shipping_order_id_path = r'/Users/vito/Downloads/yjpj.wh4.txt'
    batch_push_shipping_order(wh_shipping_order_id_path)