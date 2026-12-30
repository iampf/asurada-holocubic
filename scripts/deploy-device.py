#!/usr/bin/env python3
"""把 App package 上傳到 HoloCubic（韌體檔案 API，無認證，僅限可信任內網）。

用法: python3 deploy-device.py <裝置IP> [package目錄] [app-id]
預設 package 目錄 device-app/package，app-id asurada。
上傳後請回裝置 Launcher 重新掃描 App。
"""
import sys
import urllib.parse
import urllib.request
from pathlib import Path


def call(ip: str, method: str, path: str, data: bytes | None = None) -> bytes:
    url = f"http://{ip}{path}"
    req = urllib.request.Request(url, data=data, method=method)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    ip = sys.argv[1]
    pkg = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("device-app/package")
    app_id = sys.argv[3] if len(sys.argv) > 3 else "asurada"
    if not pkg.is_dir():
        print(f"package 目錄不存在: {pkg}")
        return 1

    base = f"/sd/apps/{app_id}"
    dirs = sorted({base} | {f"{base}/{p.parent.relative_to(pkg)}"
                             for p in pkg.rglob("*") if p.is_file()
                             and str(p.parent.relative_to(pkg)) != "."})
    for d in dirs:
        q = urllib.parse.quote(d, safe="/")
        try:
            call(ip, "POST", f"/api/system/fs/mkdir?path={q}", b"")
        except Exception as e:  # 目錄已存在時韌體可能回錯誤，忽略
            print(f"mkdir {d}: {e}")

    count = 0
    for p in sorted(pkg.rglob("*")):
        if not p.is_file():
            continue
        remote = f"{base}/{p.relative_to(pkg)}"
        q = urllib.parse.quote(remote, safe="/")
        call(ip, "PUT", f"/api/system/fs/upload?path={q}", p.read_bytes())
        print(f"uploaded {remote} ({p.stat().st_size} bytes)")
        count += 1
    print(f"完成 {count} 個檔案。請回裝置 Launcher 重新掃描 App。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
