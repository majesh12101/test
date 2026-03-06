import os, time, json, random, urllib.parse
from datetime import datetime
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager

PROXY = "192.168.1.126:3006"  # your proxy
OUTDIR = "linkedin_public_proxy_artifacts"
os.makedirs(OUTDIR, exist_ok=True)

# Curated list of LinkedIn pages that generally work without login
PUBLIC_PAGES = [
    "https://about.linkedin.com/",
    "https://about.linkedin.com/brand",
    "https://about.linkedin.com/contact",
    "https://engineering.linkedin.com/",
    "https://press.linkedin.com/",
    "https://learning.linkedin.com/",
    "https://www.linkedin.com/help/linkedin",
    "https://www.linkedin.com/legal/user-agreement",
    "https://www.linkedin.com/safety",
    "https://www.linkedin.com/accessibility",
    # Public company pages are often viewable without login (banner + some sections)
    "https://www.linkedin.com/company/microsoft/",
    "https://www.linkedin.com/company/google/",
    "https://www.linkedin.com/company/amazon/",
]

WAIT_PAGE = 30         # max per-page load seconds
SETTLE = 4             # extra time after load for late assets

def make_driver():
    opts = Options()
    opts.add_argument(f"--proxy-server=http://{PROXY}")
    opts.add_argument("--disable-quic")                  # many proxies break HTTP/3
    # If your proxy MITMs TLS, uncomment:
    # opts.add_argument("--ignore-certificate-errors")
    opts.add_argument("--start-maximized")
    opts.add_argument("--disable-extensions")
    opts.add_argument("--disable-notifications")
    opts.add_argument("--no-first-run")
    opts.add_argument("--no-default-browser-check")
    # Optional: force HTTP/1.1 if HTTP/2 is the issue
    # opts.add_argument("--disable-http2")

    # Enable console + performance logs
    caps = {
        "goog:loggingPrefs": {"browser": "ALL", "performance": "ALL"}
    }
    opts.set_capability("goog:loggingPrefs", caps["goog:loggingPrefs"])

    driver = webdriver.Chrome(
        service=Service(ChromeDriverManager().install()),
        options=opts
    )
    driver.set_page_load_timeout(WAIT_PAGE)
    return driver


def save_screenshot(driver, tag):
    path = os.path.join(OUTDIR, f"{int(time.time())}_{tag}.png")
    try:
        driver.save_screenshot(path)
        print("📸", path)
    except Exception as e:
        print("screenshot error:", e)

def parse_perf_logs(entries):
    """Extract high-signal failures from Chrome performance logs."""
    results = {
        "network_failures": [],  # from Network.loadingFailed
        "response_statuses": [], # url + status
    }
    for e in entries:
        try:
            msg = json.loads(e.get("message", "{}"))
            m = msg.get("message", {})
            method = m.get("method", "")
            params = m.get("params", {})
            if method == "Network.loadingFailed":
                results["network_failures"].append({
                    "url": params.get("request", {}).get("url") or params.get("requestId"),
                    "type": params.get("type"),
                    "errorText": params.get("errorText"),
                    "canceled": params.get("canceled"),
                })
            elif method == "Network.responseReceived":
                resp = params.get("response", {})
                url = resp.get("url")
                status = resp.get("status")
                proto = resp.get("protocol")
                results["response_statuses"].append({
                    "url": url, "status": status, "protocol": proto
                })
        except Exception:
            continue
    return results

def collect_console_errors(driver):
    out = []
    try:
        for entry in driver.get_log("browser"):
            lvl = entry.get("level")
            if lvl in ("SEVERE", "ERROR"):
                out.append(entry)
    except Exception:
        pass
    return out

def visit_and_record(driver, url, tag):
    print(f"\n➡️  Visiting: {url}")
    try:
        driver.get(url)
    except Exception as e:
        print("Load error:", e)

    time.sleep(SETTLE)  # allow lazy assets/XHRs
    save_screenshot(driver, tag)

    # Gather logs
    perf = driver.get_log("performance")
    perf_parsed = parse_perf_logs(perf)
    console_errs = collect_console_errors(driver)

    # Save JSON report
    report = {
        "url": url,
        "timestamp": datetime.now().isoformat(),
        "response_statuses": perf_parsed["response_statuses"][:200],
        "network_failures": perf_parsed["network_failures"][:200],
        "console_errors": console_errs[:200],
    }
    rpt_path = os.path.join(OUTDIR, f"report_{int(time.time())}_{tag}.json")
    with open(rpt_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print("📝", rpt_path)

def main():
    driver = make_driver()
    try:
        for i, url in enumerate(PUBLIC_PAGES, 1):
            visit_and_record(driver, url, f"page_{i}")
        print(f"\n✅ Done. Artifacts in: ./{OUTDIR}")
        print("Check JSON reports for errors like ERR_HTTP2_PROTOCOL_ERROR, TLS, DNS, or blocked CDNs.")
    finally:
        driver.quit()

if __name__ == "__main__":
    main()
