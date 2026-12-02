import fcntl
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, as_completed, wait
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

BASE_URL = 'http://www.yuetingba.cn'
SAVE_DIR = '/Users/vito/Downloads/Music'
MUSIC_LIST_NAME = 'music list.txt'
REQUEST_INTERVAL = 2
WORKERS = 10
BOOK_WORKERS = 2
MANIFEST_NAME = 'manifest.json'
MANIFEST_VERSION = 2
LOCK_NAME = '.download.lock'
MANIFEST_LOCK = threading.RLock()
MUSIC_LIST_LOCK = threading.Lock()

USER_AGENT = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36'
HEADERS = {'User-Agent': USER_AGENT, 'Referer': BASE_URL + '/'}


def wait_with_countdown(seconds, title=None):
    prefix = f"《{title}》" if title else ''
    for remaining in range(seconds, -1, -1):
        message = f"{prefix}接口限流，等待 {remaining} 秒后重试..."
        print(f"\r{message}    ", end='', flush=True)
        if remaining:
            time.sleep(1)
    print()


def fetch_page(url, attempts=10):
    for attempt in range(attempts):
        try:
            response = requests.get(url, headers=HEADERS, timeout=60)
        except requests.RequestException as error:
            if attempt == attempts - 1:
                raise
            print(f'页面加载失败，重试: {error}')
            time.sleep(min(3 * (attempt + 1), 30))
            continue
        if response.status_code == 429:
            wait_with_countdown(int(float(response.headers.get('retry-after') or 60)) + 2)
            continue
        response.raise_for_status()
        return response.content.decode('utf-8', errors='replace')
    raise RuntimeError(f'请求被限流: {url}')


def parse_book_title(html):
    soup = BeautifulSoup(html, 'html.parser')
    element = soup.select_one('.books-detail-detail h2') or soup.select_one('h1.book-detail-title')
    return element.get_text(strip=True) if element else ''


def parse_pagination(html):
    soup = BeautifulSoup(html, 'html.parser')
    return [a.get('href') for a in soup.select('.ting-list .nav-tabs a') if a.get('href')]


def parse_playlist(html):
    soup = BeautifulSoup(html, 'html.parser')
    chapters = []
    for item in soup.select('.ting-list-content-item'):
        number = item.select_one('a[title]')
        link = item.select_one('a[href*="/book/ting/"]')
        chapter_id = (item.get('id') or '').removeprefix('item_')
        if not chapter_id and link:
            chapter_id = link['href'].rstrip('/').rsplit('/', 1)[-1]
        if chapter_id:
            chapters.append({
                'number': number.get_text(strip=True) if number else None,
                'id': chapter_id,
            })
    return chapters


def parse_book_id(book_url):
    match = re.search(r'/book/detail/([0-9a-fA-F-]{36})', book_url)
    if not match:
        raise RuntimeError(f'无法从链接解析书籍ID: {book_url}')
    return match.group(1)


def safe_name(name):
    return re.sub(r'[\\/:*?"<>|]', '_', name).strip()


def manifest_path(folder):
    return os.path.join(folder, MANIFEST_NAME)


def load_manifest(folder):
    path = manifest_path(folder)
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as file:
        return json.load(file)


def save_manifest(manifest, folder):
    with MANIFEST_LOCK:
        path = manifest_path(folder)
        temp_path = path + '.tmp'
        with open(temp_path, 'w', encoding='utf-8') as file:
            json.dump(manifest, file, ensure_ascii=False, indent=2)
        os.replace(temp_path, path)


def normalize_manifest(manifest):
    if manifest.get('version') == MANIFEST_VERSION:
        return manifest
    chapters = []
    for chapter in manifest['chapters']:
        item = {
            'number': chapter['number'],
            'id': chapter['id'],
            'done': bool(chapter.get('done')),
        }
        if chapter.get('filename'):
            item['filename'] = chapter['filename']
        chapters.append(item)
    return {
        'version': MANIFEST_VERSION,
        'title': manifest['title'],
        'book_id': manifest['book_id'],
        'chapters': chapters,
    }


def build_manifest(book_url, book_title, chapters):
    return {
        'version': MANIFEST_VERSION,
        'title': book_title,
        'book_id': parse_book_id(book_url),
        'chapters': [
            {'number': chapter['number'], 'id': chapter['id'], 'done': False}
            for chapter in chapters
        ],
    }


def acquire_run_lock(folder):
    lock_file = open(os.path.join(folder, LOCK_NAME), 'w')
    try:
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock_file.close()
        return None
    return lock_file


def remove_download_state(folder):
    for name in (MANIFEST_NAME, LOCK_NAME):
        try:
            os.remove(os.path.join(folder, name))
        except FileNotFoundError:
            pass


def music_list_path():
    return os.path.join(SAVE_DIR, MUSIC_LIST_NAME)


def load_book_urls():
    path = music_list_path()
    if not os.path.exists(path):
        raise SystemExit(f'未找到音乐清单文件: {path}')
    with MUSIC_LIST_LOCK:
        with open(path, encoding='utf-8') as file:
            return [line.strip() for line in file if line.strip()]


def remove_book_url(url):
    path = music_list_path()
    with MUSIC_LIST_LOCK:
        if not os.path.exists(path):
            return
        with open(path, encoding='utf-8') as file:
            lines = file.readlines()
        remaining = [line for line in lines if line.strip() != url]
        if len(remaining) == len(lines):
            return
        temp_path = path + '.tmp'
        with open(temp_path, 'w', encoding='utf-8') as file:
            file.writelines(remaining)
        os.replace(temp_path, path)


def fetch_audio_url(ting_id, title=None, attempts=10):
    url = f"{BASE_URL}/api/app/docs-listen/{ting_id}/audio-url"
    for attempt in range(attempts):
        try:
            response = requests.get(url, headers=HEADERS, timeout=60)
        except requests.RequestException as error:
            if attempt == attempts - 1:
                raise
            print(f"《{title}》获取音频地址失败，重试: {error}")
            time.sleep(min(3 * (attempt + 1), 30))
            continue
        if response.status_code == 429:
            wait_with_countdown(int(float(response.headers.get('retry-after') or 60)) + 2, title)
            continue
        response.raise_for_status()
        audio_url = response.text.strip()
        if not audio_url.startswith('http'):
            raise RuntimeError(f'接口未返回音频地址: {audio_url[:100]}')
        return audio_url
    raise RuntimeError(f'请求被限流: {ting_id}')


def audio_filename(title, number, audio_url):
    suffix = os.path.splitext(urlparse(audio_url).path.split('/')[-1])[1] or '.mp3'
    return f"{safe_name(title)}.{safe_name(number)}{suffix}"


def download_audio(audio_url, path, title):
    for attempt in range(3):
        try:
            with requests.get(audio_url, headers=HEADERS, stream=True, timeout=120) as response:
                response.raise_for_status()
                temp_path = path + '.part'
                with open(temp_path, 'wb') as file:
                    for chunk in response.iter_content(chunk_size=64 * 1024):
                        if chunk:
                            file.write(chunk)
                os.replace(temp_path, path)
            return path
        except Exception as error:
            if attempt == 2:
                raise
            print(f"《{title}》重试 {os.path.basename(path)}: {error}")
            time.sleep(3 * (attempt + 1))


def collect_book(book_url):
    first_html = fetch_page(book_url)
    book_title = parse_book_title(first_html)
    if not book_title:
        raise RuntimeError(f'无法解析书名: {book_url}')

    pages = parse_pagination(first_html)
    urls = [urljoin(book_url, href) for href in pages] or [book_url]
    chapters = {}
    for index, url in enumerate(urls):
        if index:
            time.sleep(REQUEST_INTERVAL)
            html = fetch_page(url)
        else:
            html = first_html
        for chapter in parse_playlist(html):
            chapters.setdefault(chapter['id'], chapter)
        print(f"《{book_title}》读取章节列表 {len(chapters)} 集")
    return book_title, list(chapters.values())


def pending_chapters(manifest, folder):
    with MANIFEST_LOCK:
        for chapter in manifest['chapters']:
            if chapter['done']:
                continue
            if chapter.get('filename') and os.path.exists(os.path.join(folder, chapter['filename'])):
                chapter['done'] = True
        save_manifest(manifest, folder)
        return [chapter for chapter in manifest['chapters'] if not chapter['done']]


def submit_download(pool, manifest, folder, chapter, futures, queued):
    if chapter['id'] in queued or chapter['done']:
        return
    queued.add(chapter['id'])
    futures[pool.submit(download_one, manifest, folder, chapter)] = chapter


def download_one(manifest, folder, chapter):
    audio_url = fetch_audio_url(chapter['id'], manifest['title'])
    filename = chapter.get('filename') or audio_filename(manifest['title'], chapter['number'], audio_url)
    path = download_audio(audio_url, os.path.join(folder, filename), manifest['title'])
    with MANIFEST_LOCK:
        chapter['filename'] = filename
        chapter['done'] = True
        save_manifest(manifest, folder)
    print(f"《{manifest['title']}》下载完成 {os.path.basename(path)}")
    return path


def drain_downloads(futures, title=None):
    prefix = f"《{title}》" if title else ''
    for future in as_completed(list(futures)):
        chapter = futures[future]
        try:
            future.result()
        except Exception as error:
            print(f"{prefix}下载失败 {chapter['number']}: {error}")


def download_book(book_url, workers=WORKERS):
    folder = find_book_folder(parse_book_id(book_url))
    if folder:
        return process_book(book_url, load_manifest(folder), folder, workers)

    book_title, chapters = collect_book(book_url)
    folder = os.path.join(SAVE_DIR, safe_name(book_title))
    os.makedirs(folder, exist_ok=True)
    manifest = load_manifest(folder)
    resumed = manifest is not None
    if not manifest:
        print(f"《{book_title}》未找到清单，开始下载")
        manifest = build_manifest(book_url, book_title, chapters)
    return process_book(book_url, manifest, folder, workers, resumed)


def find_book_folder(book_id):
    if not os.path.isdir(SAVE_DIR):
        return None
    for name in os.listdir(SAVE_DIR):
        folder = os.path.join(SAVE_DIR, name)
        if not os.path.isdir(folder):
            continue
        try:
            manifest = load_manifest(folder)
        except (OSError, ValueError):
            continue
        if manifest and manifest.get('book_id') == book_id:
            return folder
    return None


def process_book(book_url, manifest, folder, workers, resumed=True):
    run_lock = acquire_run_lock(folder)
    if run_lock is None:
        print(f"《{manifest['title']}》已有另一个进程在处理该目录，本次退出")
        return False
    completed = False
    try:
        manifest = normalize_manifest(manifest)
        if resumed:
            print(f"《{manifest['title']}》读取已有清单: {manifest_path(folder)}")
        save_manifest(manifest, folder)

        queued = set()
        futures = {}
        with ThreadPoolExecutor(max_workers=workers) as pool:
            ready = pending_chapters(manifest, folder)
            if ready:
                print(f"《{manifest['title']}》共 {len(ready)} 集待下载，开始下载")
            for chapter in ready:
                submit_download(pool, manifest, folder, chapter, futures, queued)
            drain_downloads(futures, manifest['title'])

        with MANIFEST_LOCK:
            total = len(manifest['chapters'])
            done = sum(1 for chapter in manifest['chapters'] if chapter['done'])
            save_manifest(manifest, folder)
        print(f"《{manifest['title']}》处理结束：完成 {done}/{total} 集")
        completed = total > 0 and done == total
    finally:
        run_lock.close()

    if completed:
        remove_download_state(folder)
        remove_book_url(book_url)
        print(f"《{manifest['title']}》下载全部完成，已删除清单和锁文件，并从 {MUSIC_LIST_NAME} 移除链接")
    return completed


if __name__ == '__main__':
    args = sys.argv[1:]
    parallel = WORKERS
    if args and args[-1].isdigit():
        parallel = int(args.pop())
    urls = [url.strip() for url in (args or load_book_urls()) if url.strip()]
    if not urls:
        raise SystemExit(f'{music_list_path()} 中没有可处理的链接')

    def run(url):
        print(f"开始处理链接: {url}")
        try:
            download_book(url, parallel)
        except Exception as error:
            print(f"处理失败 {url}: {error}")

    book_workers = min(len(urls), BOOK_WORKERS)
    print(f"共 {len(urls)} 个链接，并行处理 {book_workers} 个")

    remaining = iter(urls)
    active = {}
    with ThreadPoolExecutor(max_workers=book_workers) as pool:
        for _ in range(book_workers):
            url = next(remaining, None)
            if url is None:
                break
            active[pool.submit(run, url)] = url

        while active:
            done, _ = wait(active, return_when=FIRST_COMPLETED)
            for future in done:
                active.pop(future)
                future.result()
                url = next(remaining, None)
                if url is not None:
                    active[pool.submit(run, url)] = url
