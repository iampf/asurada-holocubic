#!/usr/bin/env python3
"""從金屬阿斯拉頭照片產生裝置底圖（可重跑）。

輸入: 使用者提供的照片（預設 ~/workspace/user/media_library/image/image-fc1d467c.png）
輸出:
  device-app/base_head.png                    320x240 底圖（鏡頭內圈塗暗、背景純黑、無灰邊）
  device-app/package/ui/asurada_base.rgb565   little-endian RGB565 原始像素
  device-app/package/ui/asurada_base.lua      base64 內嵌同一份 rgb565 + 解碼函式
                                              （GitHub 批次推送不支援二進位檔，repo 以文字交付）

去灰邊做法（在原始解析度做，最後才縮小）:
  1. flood-fill 從四邊往內吃掉中性灰背景（低飽和、藍紅差小），
     深藍金屬頭與銀環因色偏/被深色描邊包住而不會被吃掉。
  2. 背景遮罩往主體侵蝕數像素，吃掉照片邊緣的灰色光暈；
     邊界再做羽化漸暗，避免硬切邊。
  3. 背景壓到近黑，鏡頭內圈塗暗（保留銀環），綠燈由 Lua 即時繪製。
"""
import base64
import struct
import sys
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance

HERE = Path(__file__).resolve().parent
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else (
    Path.home() / "workspace/user/media_library/image/image-fc1d467c.png")
W, H = 320, 240
LENS_CX, LENS_CY, LENS_R = 160, 119, 47   # 320x240 座標的鏡頭內圈


def flood_bg(a: np.ndarray) -> np.ndarray:
    """回傳背景遮罩：從邊界連通的中性灰像素。"""
    h, w, _ = a.shape
    r, g, b = a[..., 0].astype(int), a[..., 1].astype(int), a[..., 2].astype(int)
    sat = a.max(2).astype(int) - a.min(2).astype(int)
    # 背景是中性灰：飽和低、藍不比紅多（金屬頭偏藍 b>r，明顯分開）
    cand = (sat < 38) & ((b - r) < 24) & (a.max(2) > 28)
    # 主體保護區（原始解析度座標）：flood 不得進入，避免吃掉金屬高光
    yy, xx = np.mgrid[0:h, 0:w]
    protect = (((xx - 443) / 232) ** 2 + ((yy - 330) / 232) ** 2 < 1) \
        | ((yy > 258) & (yy < 408) & (((xx > 25) & (xx < 295)) | ((xx > 591) & (xx < 861)))) \
        | ((yy > 460) & (yy < 645) & (xx > 305) & (xx < 581))
    cand &= ~protect
    bg = np.zeros((h, w), bool)
    q = deque()
    for x in range(w):
        q += [(x, 0), (x, h - 1)]
    for y in range(h):
        q += [(0, y), (w - 1, y)]
    while q:
        x, y = q.popleft()
        if bg[y, x] or not cand[y, x]:
            continue
        bg[y, x] = True
        if x > 0: q.append((x - 1, y))
        if x < w - 1: q.append((x + 1, y))
        if y > 0: q.append((x, y - 1))
        if y < h - 1: q.append((x, y + 1))
    return bg


def dilate(mask: np.ndarray, iters: int) -> np.ndarray:
    m = mask.copy()
    for _ in range(iters):
        m = m | np.roll(m, 1, 0) | np.roll(m, -1, 0) | np.roll(m, 1, 1) | np.roll(m, -1, 1)
    return m


def main() -> int:
    im = Image.open(SRC).convert("RGB")
    print("source", SRC, im.size)
    im = im.crop((0, 40, 886, 704))          # 4:3 裁切（頭+底座置中）
    a = np.asarray(im).astype(np.float32)
    bg = flood_bg(np.asarray(im))
    print(f"background px: {bg.sum()} / {bg.size}")

    # 侵蝕：背景往主體吃 4px（原始解析度）去除灰暈；再羽化 5px 漸暗
    eaten = dilate(bg, 4)
    feather = dilate(eaten, 5) & ~eaten
    dist = np.zeros(bg.shape, np.float32)
    cur = eaten.copy()
    for i in range(1, 6):
        nxt = dilate(cur, 1)
        dist[nxt & ~cur] = i
        cur = nxt
    alpha = np.ones(bg.shape, np.float32)
    alpha[eaten] = 0.0
    alpha[feather] = np.clip(dist[feather] / 5.0, 0, 1) ** 1.5
    # 背景壓近黑（保留極微弱的地面反光感），主體不動
    out = a * alpha[..., None] + (a * 0.05) * (1 - alpha[..., None])

    img = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))
    img = img.resize((W, H), Image.LANCZOS)
    img = ImageEnhance.Brightness(img).enhance(1.08)
    img = ImageEnhance.Contrast(img).enhance(1.04)

    # 二次去暈（縮小後邊緣仍可能帶灰）：近黑背景區的低飽和像素壓黑
    a2 = np.asarray(img).astype(int)
    sat = a2.max(2) - a2.min(2)
    lum = a2.max(2)
    grayish = (sat < 30) & (lum > 16) & (lum < 155)
    # 只處理不屬於主體輪廓內部的：用 flood 從邊界再吃一次
    bg2 = flood_bg(np.asarray(img))
    yy2, xx2 = np.mgrid[0:H, 0:W]
    sil = (((xx2 - 160) / 80) ** 2 + ((yy2 - 112) / 80) ** 2 < 1) \
        | ((yy2 > 90) & (yy2 < 150) & (((xx2 > 8) & (xx2 < 106)) | ((xx2 > 214) & (xx2 < 312)))) \
        | ((yy2 > 166) & (yy2 < 234) & (xx2 > 110) & (xx2 < 210))
    kill = grayish & ~sil
    a2[kill] = (a2[kill] * 0.08).astype(int)
    # 頭部下緣兩側的灰藍反光壓暗，避免看起來像灰邊（鏡頭與紅翼不動）
    side = sil & (yy2 > 138) & (sat < 38) & (lum > 62) \
        & (((xx2 - LENS_CX) ** 2 + (yy2 - LENS_CY) ** 2) > 52 ** 2)
    a2[side] = (a2[side] * 0.42).astype(int)
    # 最終強制：剪影外一律近黑，杜絕任何灰邊/灰暈殘留
    sil2 = (((xx2 - 160) / 81) ** 2 + ((yy2 - 112) / 81) ** 2 < 1) \
        | ((yy2 > 92) & (yy2 < 148) & (((xx2 > 10) & (xx2 < 104)) | ((xx2 > 216) & (xx2 < 310)))) \
        | ((yy2 > 166) & (yy2 < 234) & (xx2 > 112) & (xx2 < 208))
    a2[~sil2] = (a2[~sil2] * 0.05).astype(int)
    # 側翼下緣的灰色金屬面壓暗（紅色面板不動）
    wing_low = (yy2 > 130) & (yy2 < 150) & ((xx2 < 108) | (xx2 > 212)) & (sat < 60)
    a2[wing_low] = (a2[wing_low] * 0.30).astype(int)
    img = Image.fromarray(a2.astype(np.uint8))

    # 鏡頭內圈塗暗（保留銀環），綠燈由 Lua 畫
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([LENS_CX - LENS_R, LENS_CY - LENS_R,
               LENS_CX + LENS_R, LENS_CY + LENS_R], fill=(3, 12, 8, 255))
    d.ellipse([LENS_CX - LENS_R, LENS_CY - LENS_R,
               LENS_CX + LENS_R, LENS_CY + LENS_R],
              outline=(26, 84, 50, 255), width=2)

    img.save(HERE / "base_head.png")

    # RGB565 little-endian
    px = np.asarray(img).astype(np.uint16)
    v = ((px[..., 0] >> 3) << 11) | ((px[..., 1] >> 2) << 5) | (px[..., 2] >> 3)
    raw = v.astype("<u2").tobytes()
    assert len(raw) == W * H * 2
    ui = HERE / "package" / "ui"
    ui.mkdir(parents=True, exist_ok=True)
    (ui / "asurada_base.rgb565").write_bytes(raw)

    b64 = base64.b64encode(raw).decode()
    lines = ",\n".join(f'  "{b64[i:i+96]}"' for i in range(0, len(b64), 96))
    lua = f'''-- Asurada metallic head base image, 320x240 little-endian RGB565,
-- embedded as base64 so the repo can ship it as a text file.
-- Generated by device-app/make_base.py; do not edit by hand.
-- Usage: local data = require("asurada_base").decode()  -- or dofile
-- asurada.lua prefers asurada_base.rgb565 on disk and falls back to this.

local M = {{ width = {W}, height = {H} }}

local B64 = table.concat({{
{lines}
}})

local REV = {{}}
do
  local chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
  for i = 1, #chars do REV[chars:sub(i, i)] = i - 1 end
end

function M.decode()
  local out, buf, bits = {{}}, 0, 0
  for i = 1, #B64 do
    local c = B64:sub(i, i)
    if c ~= "=" then
      buf = buf * 64 + (REV[c] or 0)
      bits = bits + 6
      if bits >= 8 then
        bits = bits - 8
        local byte = math.floor(buf / (2 ^ bits)) % 256
        out[#out + 1] = string.char(byte)
        buf = buf % (2 ^ bits)
      end
    end
  end
  return table.concat(out)
end

return M
'''
    (ui / "asurada_base.lua").write_text(lua)
    print("wrote base_head.png, asurada_base.rgb565", len(raw),
          "bytes, asurada_base.lua", len(lua), "bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
