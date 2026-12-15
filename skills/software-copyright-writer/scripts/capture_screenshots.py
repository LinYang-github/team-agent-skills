# -*- coding: utf-8 -*-
"""
capture_screenshots.py — 采集系统截图（用于 07 使用手册）

要求:
    * 截图中的系统名称必须与软著名称一致（登录页/标题栏需显示软件名称）
    * 高分辨率采集（默认 2 倍缩放），保证转 PDF 后清晰

依赖: pip install playwright && playwright install chromium

配置文件（JSON）示例:
{
  "base_url": "http://localhost:8080",
  "output_dir": "screenshots",
  "viewport": {"width": 1600, "height": 900},
  "device_scale_factor": 2,
  "login": {
    "url": "/login",
    "steps": [
      {"fill": ["input[name=username]", "admin"]},
      {"fill": ["input[name=password]", "admin123"]},
      {"click": "button[type=submit]"},
      {"wait": 2000}
    ]
  },
  "pages": [
    {"name": "01-login", "url": "/login", "wait": 800},
    {"name": "02-user-list", "url": "/console/users", "wait": 1200,
     "steps": [{"click": "text=用户管理"}, {"wait": 800}]}
  ]
}

用法:
    python capture_screenshots.py --config shoot.json
    python capture_screenshots.py --config shoot.json --verify   # 检查 DPI/尺寸
"""
from __future__ import annotations

import os
import sys
import json
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def get_pw():
    try:
        from playwright.sync_api import sync_playwright
        return sync_playwright
    except ImportError:
        print("[ERR] 未安装 Playwright。请执行：\n"
              "      pip install playwright\n"
              "      playwright install chromium")
        sys.exit(2)


def apply_steps(page, steps, base_url=""):
    for st in steps or []:
        try:
            if "goto" in st:
                page.goto(base_url + st["goto"])
            elif "fill" in st:
                sel, val = st["fill"]
                page.fill(sel, str(val))
            elif "click" in st:
                page.click(st["click"])
            elif "wait_for" in st:
                page.wait_for_selector(st["wait_for"], timeout=st.get("timeout", 15000))
            elif "wait" in st:
                page.wait_for_timeout(int(st["wait"]))
            elif "press" in st:
                sel, key = st["press"]
                page.press(sel, key)
        except Exception as e:
            print(f"      [WARN] 步骤失败 {st}: {e}")


def main():
    ap = argparse.ArgumentParser(description="采集系统截图")
    ap.add_argument("--config", required=True)
    ap.add_argument("--verify", action="store_true", help="校验截图分辨率")
    args = ap.parse_args()

    with open(args.config, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    base_url = cfg.get("base_url", "")
    out_dir = os.path.abspath(cfg.get("output_dir", "screenshots"))
    os.makedirs(out_dir, exist_ok=True)
    vp = cfg.get("viewport", {"width": 1600, "height": 900})
    dsf = float(cfg.get("device_scale_factor", 2))

    sync_playwright = get_pw()
    results = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=cfg.get("headless", True))
        ctx = browser.new_context(viewport=vp, device_scale_factor=dsf,
                                  locale=cfg.get("locale", "zh-CN"))
        page = ctx.new_page()

        login = cfg.get("login")
        if login:
            page.goto(base_url + login.get("url", "/login"))
            apply_steps(page, login.get("steps"), base_url)
            shot = os.path.join(out_dir, login.get("name", "00-login") + ".png")
            page.screenshot(path=shot, full_page=login.get("full_page", False))
            print(f"[OK] 登录页截图: {shot}")
            results.append(shot)

        for item in cfg.get("pages", []):
            try:
                page.goto(base_url + item["url"])
                apply_steps(page, item.get("steps"), base_url)
                if item.get("wait"):
                    page.wait_for_timeout(int(item["wait"]))
                shot = os.path.join(out_dir, item["name"] + ".png")
                page.screenshot(path=shot, full_page=item.get("full_page", False))
                print(f"[OK] 截图: {shot}")
                results.append(shot)
            except Exception as e:
                print(f"[WARN] 页面 {item.get('name')} 截图失败: {e}")

        browser.close()

    if args.verify:
        from PIL import Image
        print("---- 分辨率校验（建议 >=150 DPI @ 15cm 显示宽度）----")
        for p in results:
            try:
                im = Image.open(p)
                dpi = im.width / (15 / 2.54)
                flag = "OK" if dpi >= 150 else "偏低"
                print(f"  {os.path.basename(p)}: {im.width}x{im.height}, 约 {dpi:.0f} DPI [{flag}]")
            except Exception as e:
                print(f"  {p}: 读取失败 {e}")


if __name__ == "__main__":
    main()
