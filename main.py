
import os
import re
import json
import hashlib
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlencode

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TELEGRAM_API = f"https://api.telegram.org/bot{BOT_TOKEN}"

SOURCES = {
    "NHS Scotland": "https://apply.jobs.scot.nhs.uk/Home/Job",
    "HealthJobsUK": "https://www.healthjobsuk.com/job_search/s2/Medical_Dental",
    "NHS Jobs": "https://www.jobs.nhs.uk/candidate/search/results",
}

# عنوان‌های شغلی موردنظر
KEYWORDS = [
    "clinical fellow",
    "junior clinical fellow",
    "trust grade doctor",
    "trust doctor",
    "sho",
    "fy2 standalone",
    "specialty doctor",
    "ct1",
    "ct2",
    "st1",
    "st2",
    "st3",
    "medical education fellow",
    "teaching fellow",
    "clinical teaching fellow",
    "las doctor",
    "locally employed doctor",
    "locally employed doctor led",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; NHSJobAlertBot/1.0)"
}

def clean(text):
    return re.sub(r"\s+", " ", text or "").strip()

def matches_role(title):
    t = clean(title).lower()
    for word in KEYWORDS:
        if word in t:
            return True
    return False

def get_page(url):
    response = requests.get(url, headers=HEADERS, timeout=25)
    response.raise_for_status()
    return BeautifulSoup(response.text, "html.parser")

def extract_jobs(source, url, link_pattern=None):
    jobs = []
    try:
        soup = get_page(url)

        for a in soup.find_all("a", href=True):
            title = clean(a.get_text(" ", strip=True))
            href = a["href"]

            if not title or len(title) < 5:
                continue

            full_url = urljoin(url, href)

            if link_pattern and link_pattern not in full_url:
                continue

            if matches_role(title):
                jobs.append({
                    "source": source,
                    "title": title,
                    "url": full_url
                })

    except Exception as e:
        print(f"Error reading {source}: {e}")

    return jobs

def collect_jobs():
    jobs = []

    # NHS Scotland: صفحه آگهی‌های سراسری
    jobs += extract_jobs(
        "NHS Scotland",
        SOURCES["NHS Scotland"]
    )

    # HealthJobsUK: بخش Medical and Dental
    jobs += extract_jobs(
        "HealthJobsUK",
        SOURCES["HealthJobsUK"],
        "/job/"
    )

    # NHS Jobs: جست‌وجوی عمومی برای آگهی‌های پزشکی
    for term in ["doctor", "clinical", "medical education"]:
        url = SOURCES["NHS Jobs"] + "?" + urlencode({
            "keyword": term,
            "sort": "publicationDateDesc",
            "language": "en"
        })

        jobs += extract_jobs(
            "NHS Jobs",
            url,
            "/candidate/jobadvert/"
        )

    # حذف آگهی‌های تکراری در همین اجرا
    unique = {}
    for job in jobs:
        unique[job["url"]] = job

    return list(unique.values())

def get_chat_ids():
    try:
        response = requests.get(
            f"{TELEGRAM_API}/getUpdates",
            timeout=20
        )
        data = response.json()

        chat_ids = set()
        if data.get("ok"):
            for update in data.get("result", []):
                message = update.get("message", {})
                if message.get("text", "").startswith("/start"):
                    chat_id = message.get("chat", {}).get("id")
                    if chat_id:
                        chat_ids.add(chat_id)

        return list(chat_ids)

    except Exception as e:
        print("Telegram update error:", e)
        return []

def send_message(chat_id, text):
    requests.post(
        f"{TELEGRAM_API}/sendMessage",
        json={
            "chat_id": chat_id,
            "text": text,
            "disable_web_page_preview": True
        },
        timeout=20
    ).raise_for_status()

def load_seen():
    try:
        with open("seen_jobs.json", "r", encoding="utf-8") as f:
            return set(json.load(f))
    except Exception:
        return set()

def save_seen(seen):
    with open("seen_jobs.json", "w", encoding="utf-8") as f:
        json.dump(sorted(seen), f, ensure_ascii=False, indent=2)

def main():
    seen = load_seen()
    jobs = collect_jobs()
    new_jobs = []

    for job in jobs:
        job_id = hashlib.sha256(
            job["url"].encode("utf-8")
        ).hexdigest()

        if job_id not in seen:
            new_jobs.append(job)
            seen.add(job_id)

    chat_ids = get_chat_ids()

    if not chat_ids:
        print("No Telegram chat found. Open your bot and press Start.")
        save_seen(seen)
        return

    if not new_jobs:
        print("No new matching jobs found.")
        save_seen(seen)
        return

    for job in new_jobs:
        message = (
            f"New NHS job vacancy\n\n"
            f"Position: {job['title']}\n"
            f"Source: {job['source']}\n\n"
            f"Apply / View:\n{job['url']}"
        )

        for chat_id in chat_ids:
            try:
                send_message(chat_id, message)
            except Exception as e:
                print("Telegram send error:", e)

    save_seen(seen)
    print(f"Sent {len(new_jobs)} new vacancies.")

if __name__ == "__main__":
    main()
