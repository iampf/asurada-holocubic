-- Asurada Eyes UI style for the XiaoZhi background service (320x240).
--
-- Original work for the asurada-holocubic project. It plugs into the
-- service's pluggable UI-style mechanism: drop this file into
-- /sd/apps/xiaozhi-service/ui/asurada.lua and pick "asurada" as the
-- floating UI style (settings page or ui_type in the shared config).
-- No upstream code is modified; wake word, audio, settings page and
-- protocol all stay exactly as the official service provides them.
--
-- Visual: four green lights orbiting a centre hub, red side lights.
--   idle      slow orbit, gentle breathing, reds dim
--   listening faster orbit, radius pulses, reds bright
--   thinking  fastest orbit
--   speaking  orbit + brightness/radius bounce with the voice
-- Chat text is shown as a subtitle line at the bottom.

local M = {}

local W, H = 320, 240
local CX, CY = 160, 104          -- eye centre
local ORBIT = 46                 -- green orbit radius
local BG = 0x05080C
local GREEN = { 0x2BFF6A }
local RED = 0xFF2A2A
local WHITE = 0xEAF2FA
local MUTED = 0x7E93A8

local function clip(text, max_chars)
  text = tostring(text or ""):gsub("[%c]+", " ")
  local pos, count, last = 1, 0, 0
  while pos <= #text and count < max_chars do
    local byte = text:byte(pos)
    local width = byte < 0x80 and 1 or (byte < 0xE0 and 2 or (byte < 0xF0 and 3 or 4))
    if pos + width - 1 > #text then break end
    last = pos + width - 1
    pos = pos + width
    count = count + 1
  end
  if last >= #text then return text end
  return text:sub(1, last) .. "..."
end

-- Scale an 0xRRGGBB colour by factor 0..1.
local function dim(color, f)
  local r = math.floor(math.floor(color / 65536) % 256 * f)
  local g = math.floor(math.floor(color / 256) % 256 * f)
  local b = math.floor(color % 256 * f)
  return r * 65536 + g * 256 + b
end

function M.new(cfg)
  local self = {
    canvas = nil,
    state = "idle",
    emotion = "neutral",
    status = "",
    text = "",
    notice = "",
    tick = 0,
    angle = 0,
    timer = nil,
    stopped = false,
    native_font = nil,
    lvgl = nil,        -- foreground LVGL objects when no service_ui
    last_line = nil,
  }

  local function mode()
    if self.state == "speaking" then return "speaking" end
    if self.state == "listening" then return "listening" end
    if self.state == "connecting" or self.emotion == "thinking" then
      return "thinking"
    end
    if self.state == "fatal_error" then return "error" end
    return "idle"
  end

  local function rect(x, y, w, h, color, radius, opa)
    if not self.canvas or not lv_canvas_draw_rect then return end
    pcall(lv_canvas_draw_rect, self.canvas, x, y, w, h, {
      bg_color = color, bg_opa = opa or 255, radius = radius or 0,
      border_width = 0,
    })
  end

  -- Filled circle with a soft glow halo (layered translucent discs).
  local function light(cx, cy, r, color, brightness)
    local c = dim(color, brightness)
    rect(cx - r * 2, cy - r * 2, r * 4, r * 4, c, r * 2, 36)
    rect(cx - r - 4, cy - r - 4, (r + 4) * 2, (r + 4) * 2, c, r + 4, 80)
    rect(cx - r, cy - r, r * 2, r * 2, c, r, 255)
    rect(cx - 2, cy - 2, 4, 4, 0xFFFFFF, 2, 200)
  end

  local function draw_text(x, y, w, value, color, size, align)
    if not lv_canvas_draw_text then return end
    pcall(lv_canvas_draw_text, self.canvas, x, y, w, tostring(value or ""), {
      color = color, opa = 255,
      align = align or LV_TEXT_ALIGN_CENTER,
      font_size = size or 16,
      font_handle = self.native_font,
    })
  end


  -- Foreground app (xiaozhi) has no service_ui canvas; it draws with
  -- LVGL objects on the active screen instead. Same eye, other backend.
  local SEL = (rawget(_G, "LV_PART_MAIN") or 0)
  local function lv_circle(parent, r, color, opa)
    local id = lv_obj_create(parent)
    lv_obj_set_size(id, r * 2, r * 2)
    if lv_obj_set_style_radius then lv_obj_set_style_radius(id, r, SEL) end
    if lv_obj_set_style_bg_color then lv_obj_set_style_bg_color(id, color, SEL) end
    if lv_obj_set_style_bg_opa then lv_obj_set_style_bg_opa(id, opa or 255, SEL) end
    if lv_obj_set_style_border_width then lv_obj_set_style_border_width(id, 0, SEL) end
    if lv_obj_clear_flag and (rawget(_G, "LV_OBJ_FLAG_SCROLLABLE") or 0) ~= 0 then
      pcall(lv_obj_clear_flag, id, LV_OBJ_FLAG_SCROLLABLE)
    end
    return id
  end

  local function lv_label(parent, x, y, w, text, color)
    local id = lv_label_create(parent)
    lv_obj_set_pos(id, x, y)
    lv_obj_set_size(id, w, 24)
    if lv_label_set_text then lv_label_set_text(id, text) end
    if lv_obj_set_style_text_color then lv_obj_set_style_text_color(id, color, SEL) end
    if lv_obj_set_style_text_align then
      lv_obj_set_style_text_align(id, rawget(_G, "LV_TEXT_ALIGN_CENTER") or 1, SEL)
    end
    if self.native_font and lv_obj_set_style_text_font then
      pcall(lv_obj_set_style_text_font, id, self.native_font, SEL)
    end
    return id
  end

  local function lv_setup()
    if self.lvgl then return true end
    if not lv_scr_act or not lv_obj_create or not lv_label_create then
      print("[asurada] no service_ui and no LVGL; cannot draw")
      return false
    end
    local root = lv_scr_act()
    if lv_obj_clean then pcall(lv_obj_clean, root) end
    if lv_obj_set_style_bg_color then lv_obj_set_style_bg_color(root, BG, SEL) end
    if lv_obj_set_style_bg_opa then lv_obj_set_style_bg_opa(root, 255, SEL) end
    local g = { root = root, greens = {}, green_glows = {} }
    g.red_l_glow = lv_circle(root, 22, RED, 40)
    g.red_r_glow = lv_circle(root, 22, RED, 40)
    g.red_l = lv_circle(root, 11, RED, 255)
    g.red_r = lv_circle(root, 11, RED, 255)
    for i = 1, 4 do
      g.green_glows[i] = lv_circle(root, 18, GREEN[1], 40)
      g.greens[i] = lv_circle(root, 9, GREEN[1], 255)
    end
    g.hub = lv_circle(root, 6, 0x9FFFC0, 255)
    g.title = lv_label(root, 0, 10, W, "ASURADA", MUTED)
    g.line = lv_label(root, 10, 196, W - 20, "", WHITE)
    self.lvgl = g
    return true
  end

  local function lv_place(id, cx, cy, r)
    if id and lv_obj_set_pos then
      lv_obj_set_pos(id, math.floor(cx - r + 0.5), math.floor(cy - r + 0.5))
    end
  end

  local function lv_color(id, color)
    if id and lv_obj_set_style_bg_color then
      lv_obj_set_style_bg_color(id, color, SEL)
    end
  end

  local function ensure_canvas()
    if self.canvas then return true end
    if not service_ui or not service_ui.acquire then return false end
    local id, err = service_ui.acquire(0, 0, W, H)
    if not id then
      print("[asurada] canvas acquire failed", tostring(err or ""))
      return false
    end
    self.canvas = id
    return true
  end

  local SPEED = { idle = 0.05, listening = 0.16, thinking = 0.34,
                  speaking = 0.11, error = 0.0 }

  local function render()
    if self.stopped then return end
    if not (service_ui and service_ui.acquire) then
      if not lv_setup() then return end
      self.tick = self.tick + 1
      local m = mode()
      self.angle = self.angle + (SPEED[m] or 0.05)
      local tt = self.tick
      local breathe = 0.72 + 0.28 * ((math.sin(tt * 0.11) + 1) / 2)
      local green_b, red_b, orbit = breathe, 0.45 + 0.2 * breathe, ORBIT
      if m == "listening" then
        green_b, red_b = 1.0, 0.95
        orbit = ORBIT + math.sin(tt * 0.35) * 5
      elseif m == "thinking" then
        green_b, red_b = 0.9, 0.7
      elseif m == "speaking" then
        local bounce = (math.sin(tt * 0.9) + 1) / 2
        green_b = 0.75 + 0.25 * bounce
        red_b = 0.65 + 0.35 * bounce
        orbit = ORBIT + bounce * 6 - 3
      elseif m == "error" then
        green_b = 0.15
        red_b = ((tt % 10) < 5) and 1.0 or 0.25
      end
      local g = self.lvgl
      lv_place(g.red_l, 38, CY, 11); lv_place(g.red_l_glow, 38, CY, 22)
      lv_place(g.red_r, W - 38, CY, 11); lv_place(g.red_r_glow, W - 38, CY, 22)
      lv_color(g.red_l, dim(RED, red_b)); lv_color(g.red_r, dim(RED, red_b))
      for i = 1, 4 do
        local a = self.angle + (i - 1) * (math.pi / 2)
        local x = CX + math.cos(a) * orbit
        local y = CY + math.sin(a) * orbit * 0.78
        lv_place(g.green_glows[i], x, y, 18)
        lv_place(g.greens[i], x, y, 9)
        lv_color(g.greens[i], dim(GREEN[1], green_b))
      end
      lv_place(g.hub, CX, CY, 6)
      lv_color(g.hub, dim(0x9FFFC0, green_b))
      local line = self.text ~= "" and self.text or self.notice
      if line == "" then line = self.status end
      line = clip(line, 24)
      if line ~= self.last_line then
        self.last_line = line
        if lv_label_set_text then pcall(lv_label_set_text, g.line, line) end
      end
      return
    end
    if not ensure_canvas() then return end
    self.tick = self.tick + 1
    local m = mode()
    self.angle = self.angle + (SPEED[m] or 0.05)
    local t = self.tick

    if lv_canvas_frame_begin then pcall(lv_canvas_frame_begin, self.canvas) end
    rect(0, 0, W, H, BG, 0)

    -- Orbit ring
    if lv_canvas_draw_arc then
      pcall(lv_canvas_draw_arc, self.canvas, CX, CY, ORBIT + 14, 0, 360,
        { color = 0x123524, opa = 255, width = 2 })
    end

    -- Brightness / radius behaviour per mode
    local breathe = 0.72 + 0.28 * ((math.sin(t * 0.11) + 1) / 2)
    local green_b, red_b, orbit = breathe, 0.45 + 0.2 * breathe, ORBIT
    if m == "listening" then
      green_b = 1.0
      red_b = 0.95
      orbit = ORBIT + math.sin(t * 0.35) * 5
    elseif m == "thinking" then
      green_b = 0.9
      red_b = 0.7
    elseif m == "speaking" then
      local bounce = (math.sin(t * 0.9) + 1) / 2
      green_b = 0.75 + 0.25 * bounce
      red_b = 0.65 + 0.35 * bounce
      orbit = ORBIT + bounce * 6 - 3
    elseif m == "error" then
      green_b = 0.15
      red_b = ((t % 10) < 5) and 1.0 or 0.25
    end

    -- Red side lights
    light(38, CY, 11, RED, red_b)
    light(W - 38, CY, 11, RED, red_b)

    -- Four orbiting green lights
    for i = 1, 4 do
      local a = self.angle + (i - 1) * (math.pi / 2)
      local x = math.floor(CX + math.cos(a) * orbit + 0.5)
      local y = math.floor(CY + math.sin(a) * orbit * 0.78 + 0.5)
      light(x, y, 9, GREEN[1], green_b)
    end

    -- Centre hub
    light(CX, CY, 6, 0x9FFFC0, green_b)

    -- Title + status + subtitle
    draw_text(0, 10, W, "ASURADA", MUTED, 16)
    local line = self.text ~= "" and self.text or self.notice
    if line ~= "" then
      draw_text(10, 196, W - 20, clip(line, 24), WHITE, 16)
    elseif self.status ~= "" then
      draw_text(10, 200, W - 20, clip(self.status, 24), MUTED, 14)
    end

    if lv_canvas_frame_end then pcall(lv_canvas_frame_end, self.canvas) end
    if service_ui.show then pcall(service_ui.show, self.canvas) end
  end

  local function start_timer()
    if self.timer or not tmr or not tmr.create then return end
    self.timer = tmr.create()
    self.timer:alarm(90, tmr.ALARM_AUTO, render)
  end

  local function stop_timer()
    if self.timer then
      pcall(function() self.timer:stop() end)
      pcall(function() self.timer:unregister() end)
      self.timer = nil
    end
  end

  function self:setup()
    self.stopped = false
    local font_path = (cfg.SERVICE_DIR or cfg.APP_DIR or "/sd/apps/xiaozhi")
      .. "/assets/fonts/xiaozhi_common3500_16.bin"
    if not self.native_font and type(rawget(_G, "lv_font_load")) == "function" then
      local ok, handle = pcall(lv_font_load, font_path)
      if ok and type(handle) == "number" and handle > 0 then
        self.native_font = handle
      end
    end
    render()
    start_timer()
  end

  function self:on_state(state)
    self.state = tostring(state or "idle")
    if self.state == "idle" then self.emotion = "neutral" end
    render()
  end

  function self:set_emotion(value)
    self.emotion = tostring(value or "neutral")
  end

  function self:set_status(value)
    self.status = tostring(value or "")
  end

  function self:show_notification(value)
    self.notice = tostring(value or "")
    render()
  end

  function self:set_chat_message(role, content)
    self.text = tostring(content or "")
    render()
  end

  function self:clear_chat_messages()
    self.text = ""
    self.notice = ""
    render()
  end

  function self:alert(status, message)
    self.state = "fatal_error"
    self.status = tostring(status or "")
    self.text = tostring(message or "")
    render()
  end

  function self:set_view_mode() end
  function self:set_metrics() end
  function self:update_status_bar() end

  function self:diagnostics()
    return { mode = "asurada", state = self.state, emotion = self.emotion }
  end

  function self:stop()
    self.stopped = true
    stop_timer()
    if self.canvas then
      if service_ui.hide then pcall(service_ui.hide, self.canvas) end
      if service_ui.release then pcall(service_ui.release, self.canvas) end
      self.canvas = nil
    end
    if self.lvgl then
      if lv_obj_clean then pcall(lv_obj_clean, self.lvgl.root) end
      self.lvgl = nil
    end
    if self.native_font and type(rawget(_G, "lv_font_free")) == "function" then
      pcall(lv_font_free, self.native_font)
    end
    self.native_font = nil
  end

  return self
end

return M
