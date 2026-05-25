import re
import os
import sys
import json
import time
import random
import requests
from urllib.parse import urlparse

# ================= CONFIGURATION (НАСТРОЙКА) =================
# Добавьте ваши прокси в этот список. Каждая прокси должна быть в кавычках и разделена запятой.
# Поддерживаемые форматы:
#  - IPv4: "ip:port" или "ip:port:user:pass"
#  - IPv6: "[2001:db8::1]:port" или "[2001:db8::1]:port:user:pass"
#  - Полная ссылка: "http://user:pass@ip:port"
PROXIES = [
    # Примеры (раскомментируйте или добавьте свои):
    # "185.162.140.29:8000",
    # "185.162.140.29:8000:username:password",
    # "[2001:db8:85a3::8a2e:370:7334]:8080",
    # "[2001:db8:85a3::8a2e:370:7334]:8080:username:password",
]
# =============================================================

# ANSI terminal colors for beautiful output
class Colors:
    GREEN = '\033[92m'
    RED = '\033[91m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    MAGENTA = '\033[95m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'
    END = '\033[0m'

REASONS = {
    "1": ("violence", "Violence (Насилие)"),
    "2": ("childabuse", "Child Abuse (Детское насилие)"),
    "3": ("copyright", "Copyright (Нарушение авторских прав)"),
    "4": ("illegal_drugs", "Illegal Drugs (Наркотики)"),
    "5": ("personal_details", "Personal Details (Слив личных данных / Doxxing)"),
    "6": ("other", "Other (Другое)")
}

def generate_random_user_agent():
    """Generates a realistic, randomized modern browser User-Agent string."""
    os_profiles = [
        "Windows NT 10.0; Win64; x64",
        "Windows NT 11.0; Win64; x64",
        "Macintosh; Intel Mac OS X 10_15_7",
        "X11; Linux x86_64"
    ]
    selected_os = random.choice(os_profiles)
    
    chrome_major = random.randint(115, 125)
    chrome_build = random.randint(5000, 6400)
    chrome_patch = random.randint(100, 199)
    chrome_version = f"{chrome_major}.0.{chrome_build}.{chrome_patch}"
    
    webkit_version = "537.36"
    browser_type = random.choice(["chrome", "firefox", "edge"])
    
    if browser_type == "chrome":
        return f"Mozilla/5.0 ({selected_os}) AppleWebKit/{webkit_version} (KHTML, like Gecko) Chrome/{chrome_version} Safari/{webkit_version}"
    elif browser_type == "firefox":
        ff_version = f"{random.randint(115, 125)}.0"
        return f"Mozilla/5.0 ({selected_os.replace('Win64; x64', '')}; rv:{ff_version}) Gecko/20100101 Firefox/{ff_version}"
    else:  # Edge
        edge_version = f"{chrome_major}.0.{random.randint(2000, 2500)}.{random.randint(40, 90)}"
        return f"Mozilla/5.0 ({selected_os}) AppleWebKit/{webkit_version} (KHTML, like Gecko) Chrome/{chrome_version} Safari/{webkit_version} Edg/{edge_version}"

def parse_proxy_line(line):
    """Parses standard proxy formats (including IPv6 and credentials) to a requests-compatible URL string."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
        
    protocol = "http"
    if "://" in line:
        protocol, line = line.split("://", 1)
        
    # Check for user:pass@ip:port (handles both IPv4 and IPv6)
    if "@" in line:
        creds, host_port = line.rsplit("@", 1)
        return f"{protocol}://{creds}@{host_port}"
        
    # Handle IPv6 with square brackets [2001:db8::1]
    if line.startswith("["):
        parts = line.split("]")
        ip = parts[0] + "]"
        rest = parts[1]  # could be ":port" or ":port:user:pass"
        rest_parts = rest.strip(":").split(":")
        
        if len(rest_parts) == 1:  # [ipv6]:port
            port = rest_parts[0]
            return f"{protocol}://{ip}:{port}"
        elif len(rest_parts) == 3:  # [ipv6]:port:user:pass
            port, user, password = rest_parts
            return f"{protocol}://{user}:{password}@{ip}:{port}"
            
    # Handle standard IPv4 or hostnames
    else:
        parts = line.split(":")
        if len(parts) == 2:  # ip:port
            return f"{protocol}://{line}"
        elif len(parts) == 4:  # ip:port:user:pass
            ip, port, user, password = parts
            return f"{protocol}://{user}:{password}@{ip}:{port}"
            
    if line.startswith("http") or line.startswith("socks"):
        return line
    return f"{protocol}://{line}"

def report_page(article_url, reason, comment, proxy_url=None):
    """Sends a report to Telegraph using the specified proxy (if any)."""
    article_url = article_url.strip()
    if not article_url.startswith("http"):
        article_url = "https://" + article_url
        
    session = requests.Session()
    user_agent = generate_random_user_agent()
    
    if proxy_url:
        session.proxies = {
            "http": proxy_url,
            "https": proxy_url
        }

    headers = {
        "User-Agent": user_agent,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
        "Referer": "https://telegra.ph/"
    }

    proxy_str_display = proxy_url if proxy_url else "Direct connection (No Proxy)"
    print(f"[{Colors.CYAN}*{Colors.END}] Proxy: {proxy_str_display}")

    # 1. GET Page HTML
    try:
        response = session.get(article_url, headers=headers, timeout=12)
        response.raise_for_status()
    except Exception as e:
        return False, f"GET page failed: {str(e)}"

    html = response.text

    # 2. Extract Config
    t_match = re.search(r'var T\s*=\s*({[^}]+});', html)
    if not t_match:
        return False, "Could not find Telegraph config (var T) in page HTML"
        
    try:
        t_data = json.loads(t_match.group(1))
    except Exception as e:
        return False, f"Failed to parse config JSON: {str(e)}"

    api_url = t_data.get("apiUrl", "https://edit.telegra.ph").rstrip('/')
    page_id = t_data.get("pageId")
    
    if not page_id:
        return False, "pageId not found in config"

    # 3. GET report_hash from /check
    check_url = f"{api_url}/check"
    check_data = {"page_id": page_id}
    check_headers = {
        "User-Agent": user_agent,
        "Referer": article_url,
        "Origin": "https://telegra.ph",
        "X-Requested-With": "XMLHttpRequest"
    }

    try:
        check_response = session.post(check_url, data=check_data, headers=check_headers, timeout=10)
        check_response.raise_for_status()
        check_res_json = check_response.json()
    except Exception as e:
        return False, f"POST /check failed: {str(e)}"

    report_hash = check_res_json.get("report_hash")
    if not report_hash:
        return False, "API did not return a report_hash"

    # 4. POST /report
    report_url = f"{api_url}/report"
    report_payload = {
        "page_id": page_id,
        "report_hash": report_hash,
        "reason": reason,
        "reason_text": comment
    }
    
    report_headers = {
        "User-Agent": user_agent,
        "Referer": article_url,
        "Origin": "https://telegra.ph",
        "X-Requested-With": "XMLHttpRequest"
    }

    try:
        report_response = session.post(report_url, data=report_payload, headers=report_headers, timeout=12)
        report_response.raise_for_status()
        report_result = report_response.json()
    except Exception as e:
        return False, f"POST /report failed: {str(e)}"

    if report_result is True or (isinstance(report_result, dict) and "error" not in report_result):
        return True, "Successfully reported"
    else:
        err_msg = report_result.get("error", "Unknown error response") if isinstance(report_result, dict) else str(report_result)
        return False, f"Server rejected: {err_msg}"

def print_banner():
    os.system('color')  # Enable ANSI escape characters in Windows command prompt
    banner = f"""
{Colors.BOLD}{Colors.MAGENTA}============================================================
           TELEGRA.PH MULTI-PROXY ABUSE REPORTER
============================================================{Colors.END}
"""
    print(banner)

def main():
    print_banner()
    
    # 1. Ask user for article URL
    article_url = input(f"{Colors.BOLD}Введите ссылку на статью Telegraph:{Colors.END} ").strip()
    if not article_url:
        print(f"{Colors.RED}[-] Ошибка: URL статьи не может быть пустым.{Colors.END}")
        sys.exit(1)
        
    # 2. Select reason
    print(f"\n{Colors.BOLD}Выберите причину жалобы:{Colors.END}")
    for num, (val, label) in REASONS.items():
        print(f"  {Colors.YELLOW}{num}.{Colors.END} {label}")
        
    choice = input(f"{Colors.BOLD}Введите цифру (1-6):{Colors.END} ").strip()
    if choice not in REASONS:
        print(f"{Colors.RED}[-] Неверный выбор.{Colors.END}")
        sys.exit(1)
        
    reason_value, reason_label = REASONS[choice]
    
    # 3. Comment
    comment = input(f"\n{Colors.BOLD}Добавьте комментарий (опционально, нажмите Enter для пропуска):{Colors.END} ").strip()
    
    # 4. Load proxies from CONFIGURATION list
    raw_proxies = PROXIES
    parsed_proxies = []
    
    for p in raw_proxies:
        parsed = parse_proxy_line(p)
        if parsed:
            parsed_proxies.append(parsed)
            
    print(f"\n{Colors.CYAN}[*] Загружено прокси из конфигурации кода: {len(parsed_proxies)}{Colors.END}")
    
    if not parsed_proxies:
        print(f"{Colors.YELLOW}[!] В списке PROXIES в коде нет прокси. Запрос будет отправлен напрямую.{Colors.END}")
        proceed = input("Продолжить без прокси? (y/n): ").strip().lower()
        if proceed != 'y':
            print("Отменено пользователем.")
            sys.exit(0)
        parsed_proxies = [None]
        
    # 5. Run reporting loop
    success_count = 0
    error_count = 0
    run_log = []
    
    print(f"\n{Colors.BOLD}{Colors.BLUE}[*] Начинаем рассылку жалоб...{Colors.END}")
    print("=" * 60)
    
    for idx, proxy in enumerate(parsed_proxies):
        proxy_display = proxy if proxy else "Direct (Без прокси)"
        print(f"\n{Colors.BOLD}[Жалоба {idx + 1}/{len(parsed_proxies)}]{Colors.END}")
        
        success, details = report_page(article_url, reason_value, comment, proxy)
        
        if success:
            success_count += 1
            print(f"{Colors.GREEN}[✔] УСПЕШНО: Жалоба отправлена{Colors.END}")
            run_log.append((proxy_display, True, details))
        else:
            error_count += 1
            print(f"{Colors.RED}[❌] ОШИБКА: {details}{Colors.END}")
            run_log.append((proxy_display, False, details))
            
        if idx < len(parsed_proxies) - 1:
            delay = random.randint(3, 20)
            print(f"{Colors.YELLOW}[~] Ожидание {delay} сек перед следующей отправкой...{Colors.END}")
            time.sleep(delay)

    # 6. Print summary
    print("\n" + "=" * 60)
    print(f"               {Colors.BOLD}{Colors.MAGENTA}ОТЧЕТ О РЕЗУЛЬТАТАХ РАБОТЫ{Colors.END}")
    print("=" * 60)
    print(f"{Colors.BOLD}Целевая ссылка:{Colors.END} {Colors.UNDERLINE}{article_url}{Colors.END}")
    print(f"{Colors.BOLD}Выбранная причина:{Colors.END} {reason_label}")
    print(f"{Colors.BOLD}Комментарий:{Colors.END} {comment if comment else '<без комментария>'}")
    print("-" * 60)
    print(f"{Colors.BOLD}Успешно отправлено:{Colors.END} {Colors.GREEN}{success_count}{Colors.END}")
    print(f"{Colors.BOLD}Ошибок:{Colors.END} {Colors.RED}{error_count}{Colors.END}")
    print(f"{Colors.BOLD}Всего попыток:{Colors.END} {len(parsed_proxies)}")
    print("-" * 60)
    
    print(f"{Colors.BOLD}Детализация по IP / Прокси:{Colors.END}")
    for proxy_display, is_success, details in run_log:
        status_color = Colors.GREEN if is_success else Colors.RED
        status_symbol = "✔" if is_success else "❌"
        status_text = "Success" if is_success else "Error"
        
        print(f"  [{status_color}{status_symbol}{Colors.END}] {proxy_display:<45} | {status_color}{status_text}{Colors.END} ({details})")
        
    print("=" * 60)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(f"\n{Colors.RED}[!] Работа скрипта прервана пользователем.{Colors.END}")
