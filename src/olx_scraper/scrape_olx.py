"""OLX offer scraper using Playwright."""

import re
from datetime import datetime
from typing import Optional
from urllib.parse import urlparse

from playwright.sync_api import Page, sync_playwright

from olx_scraper.models import RawOffer


def _parse_source_id(url: str) -> Optional[str]:
    """Extract OLX offer ID from URL (e.g. olx.pl/oferta/ID-123456789.html)."""
    path = urlparse(url).path
    # Pattern: /oferta/something-ID.html or /oferta/ID.html
    match = re.search(r"/oferta/(?:[^/]+-)?([a-zA-Z0-9]+)(?:\.html)?", path)
    return match.group(1) if match else None


def _normalize_phone(raw: str) -> str:
    """Normalize phone to E.164-like format (+48...)."""
    digits = re.sub(r"\D", "", raw)
    if len(digits) >= 9:
        if digits.startswith("48"):
            return "+" + digits
        if len(digits) == 9:
            return "+48" + digits
        return "+" + digits
    return raw.strip()


def _extract_phone_from_page(page: Page) -> Optional[str]:
    """Extract phone from page: tel links first, then visible text."""
    # Try tel: links
    tel_loc = page.locator('a[href^="tel:"]')
    try:
        for i in range(tel_loc.count()):
            link = tel_loc.nth(i)
            href = link.get_attribute("href")
            if href:
                phone = href.replace("tel:", "").strip()
                if phone and len(re.sub(r"\D", "", phone)) >= 9:
                    return _normalize_phone(phone)
    except Exception:
        pass

    # Try visible contact area (common OLX patterns)
    contact_selectors = [
        '[data-testid="contact-phone"]',
        '[data-cy="contact-phone"]',
        ".contact-phone",
        "a[href^='tel:']",
    ]
    for sel in contact_selectors:
        try:
            loc = page.locator(sel)
            if loc.count() > 0:
                text = loc.first.text_content()
                if text and re.search(r"\d{9,}", text):
                    return _normalize_phone(text)
        except Exception:
            pass

    return None


def _click_show_phone(page: Page) -> bool:
    """Click button to reveal phone number. Returns True if clicked."""
    # Text-based selectors (OLX Polish)
    button_texts = [
        "Pokaż numer",
        "Zadzwoń",
        "Zadzwoń / SMS",
        "Pokaż",
        "numer",
    ]

    # Try data-testid first
    for testid in ["show-phone-button", "contact-phone-button", "phone-reveal"]:
        try:
            loc = page.locator(f'[data-testid="{testid}"]')
            if loc.count() > 0:
                loc.first.click(timeout=3000)
                return True
        except Exception:
            pass

    # Try button/link with text
    for text in button_texts:
        try:
            btn = page.get_by_role("button", name=re.compile(text, re.I))
            if btn.count() > 0:
                btn.first.click(timeout=3000)
                return True
        except Exception:
            pass

        try:
            link = page.get_by_text(re.compile(text, re.I))
            if link.count() > 0:
                link.first.click(timeout=3000)
                return True
        except Exception:
            pass

    return False


def scrape_offer(
    url: str,
    headful: bool = False,
    save_html_path: Optional[str] = None,
    save_screenshot_path: Optional[str] = None,
) -> RawOffer:
    """
    Scrape OLX job offer page. Uses Playwright for dynamic content and phone reveal.
    """
    source_id = _parse_source_id(url)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not headful)
        context = browser.new_context(
            viewport={"width": 1280, "height": 720},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        )
        page = context.new_page()

        # Optional: capture phone from API response
        captured_phone: list[str] = []

        def handle_response(response):
            try:
                if "phone" in response.url.lower() or "contact" in response.url.lower():
                    body = response.text()
                    if body and re.search(r"\d{9,}", body):
                        match = re.search(r"(\+?48?\s*\d[\d\s\-]{8,})", body)
                        if match:
                            captured_phone.append(_normalize_phone(match.group(1)))
            except Exception:
                pass

        page.on("response", handle_response)

        try:
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_load_state("networkidle", timeout=10000)
        except Exception:
            page.wait_for_load_state("domcontentloaded", timeout=5000)

        # Dismiss cookie/consent if present
        try:
            accept_btn = page.get_by_role("button", name=re.compile(r"akceptuj|accept|zgadzam|ok", re.I)).first
            if accept_btn.count() > 0:
                accept_btn.click(timeout=2000)
                page.wait_for_timeout(500)
        except Exception:
            pass

        # Extract title
        title = None
        try:
            h1 = page.locator("h1")
            if h1.count() > 0:
                title = h1.first.text_content()
        except Exception:
            pass
        if not title:
            title = page.title().replace(" • OLX.pl", "").strip()

        # Extract location
        location = None
        for sel in ['[data-cy="ad-location"]', '[data-testid="location"]', ".location", '[class*="location"]']:
            try:
                loc = page.locator(sel)
                if loc.count() > 0:
                    location = loc.first.text_content()
                    if location and len(location) > 2:
                        break
            except Exception:
                pass

        # Extract description
        description = None
        for sel in [
            '[data-cy="ad_description"]',
            '[data-testid="ad-description"]',
            ".description",
            '[class*="description"]',
        ]:
            try:
                loc = page.locator(sel)
                if loc.count() > 0:
                    # Expand "read more" if present
                    more_btn = page.get_by_text(re.compile(r"rozwiń|więcej|read more", re.I))
                    if more_btn.count() > 0:
                        try:
                            more_btn.first.click(timeout=2000)
                            page.wait_for_timeout(500)
                        except Exception:
                            pass
                    description = loc.first.text_content()
                    if description and len(description) > 10:
                        break
            except Exception:
                pass

        # Extract price/salary
        salary_text = None
        for sel in ['[data-testid="ad-price"]', '[data-cy="ad-price"]', ".price", '[class*="price"]']:
            try:
                loc = page.locator(sel)
                if loc.count() > 0:
                    salary_text = loc.first.text_content()
                    if salary_text and re.search(r"\d", salary_text):
                        break
            except Exception:
                pass

        # Click to reveal phone
        _click_show_phone(page)
        page.wait_for_timeout(1500)

        # Extract phone
        phone = _extract_phone_from_page(page)
        if not phone and captured_phone:
            phone = captured_phone[0]

        # Save debug artifacts
        if save_html_path:
            with open(save_html_path, "w", encoding="utf-8") as f:
                f.write(page.content())
        if save_screenshot_path:
            page.screenshot(path=save_screenshot_path)

        browser.close()

    raw = RawOffer(
        source_url=url,
        source_id=source_id,
        title=title,
        location=location,
        description=description,
        salary_text=salary_text,
        employer=None,
        phone=phone,
        email=None,
        parameters={},
        scraped_at=datetime.utcnow().isoformat() + "Z",
    )
    return raw
