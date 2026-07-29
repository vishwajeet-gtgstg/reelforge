from playwright.sync_api import sync_playwright
import sys
from pathlib import Path

SESSION_DIR = Path("data/whatsapp_session")

with sync_playwright() as p:
    context = p.chromium.launch_persistent_context(
        user_data_dir=str(SESSION_DIR),
        headless=False,
        viewport={"width": 1280, "height": 800}
    )
    page = context.new_page()
    print("Navigating to WhatsApp Web...")
    page.goto("https://web.whatsapp.com/")
    print("Waiting 15 seconds for page to settle...")
    page.wait_for_timeout(15000)
    
    qr_visible = page.locator("canvas").first.is_visible()
    chat_input_visible = page.locator("div[contenteditable='true']").first.is_visible()
    
    # Check landing page elements
    landing_visible = page.locator("div[class*='landing']").first.is_visible()
    
    print(f"\n================ WhatsApp Status ================")
    print(f"QR Code Visible (Canvas): {qr_visible}")
    print(f"Chat Input Area Visible: {chat_input_visible}")
    print(f"Landing/Login Page Visible: {landing_visible}")
    print(f"Current URL: {page.url}")
    print(f"=================================================")
    
    screenshot_path = "data/whatsapp_status.png"
    page.screenshot(path=screenshot_path)
    print(f"Saved screenshot to: {screenshot_path}")
    
    context.close()
