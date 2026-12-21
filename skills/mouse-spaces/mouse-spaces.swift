// 「用鼠标切桌面」—— 触控板三指左右滑的鼠标版。安装 / 状态见 mouse-spaces.sh。
//
// 同一个二进制几种身份，逻辑只有一份：
//   mouse-spaces left | right     → 立刻切到左/右边那个桌面
//   mouse-spaces notify           → 把通知中心拉出来（已经开着就收回去）
//   mouse-spaces selftest         → 真切一格再切回来，对着桌面编号验「到底切没切动」
//   mouse-spaces daemon [配置]    → 常驻，听手势（app 包里跑的就是这个）
//
// 手势：
//   ① 按住中键（滚轮按下去）左右甩一下 → 切桌面。方向跟三指滑一致：往左甩 = 去右边那个。
//   ② 鼠标顶到屏幕最上沿，拨一格滚轮 → 切桌面。滚轮往前 = 去左边那个。
//   ③ 配置里的 buttons 表：某个键按一下直接 = left / right（切桌面）/ notify（通知中心）。
//      这个键要是还绑在别的 app（听写、鼠标驱动）上，先去那边解绑，不然两边一起触发。
//
// 切桌面本身不碰私有 API：就是替用户按一下系统的「向左/右移动一个空间」快捷键（⌃← / ⌃→）。
// 通知中心没有出厂快捷键，走辅助功能去按菜单栏的时钟（见「通知中心」一节）。
//
// 🚨 吞键必须成对。只吞 mouseUp 不吞 mouseDown，系统会以为按键永久卡在
// 按下，哪儿都拖不动。所以这里的规矩是：按下吞了，松开才吞；按下放行了，松开
// 一定放行。中键没甩够距离就松手 = 普通点击，松手那一刻原样补发一对 down/up。
//
// 手感全在配置文件里，2 秒内自动重读。别为了调手感改这份源码——重编 = cdhash 变 =
// 辅助功能授权失效。
import AppKit
import ApplicationServices

enum Dir: String { case left, right }
enum Act: String { case left, right, notify }   // buttons 表里一个键能干的事

// MARK: - 配置

struct Config {
  var middleDrag = true             // 手势①
  var dragDistance = 60.0           // 甩多远才算（点）。误触就调大，嫌费劲就调小
  var invertDrag = false            // true = 往左甩去左边
  var edgeScroll = true             // 手势②
  var invertScroll = false          // true = 滚轮往前去右边
  var buttons: [Int64: Act] = [:]   // 手势③。键是 macOS 内部编号（= 鼠标标注的号 − 1）
  var exclude: [String] = []        // 这些 app 在前台时所有手势让路：bundle id 或 app 名的一段

  init() {}

  init?(path: String) {
    guard let data = FileManager.default.contents(atPath: path),
          let d = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
    else { return nil }
    if let v = d["middleDrag"] as? Bool { middleDrag = v }
    if let v = d["dragDistance"] as? Double, v > 0 { dragDistance = v }
    if let v = d["invertDrag"] as? Bool { invertDrag = v }
    if let v = d["edgeScroll"] as? Bool { edgeScroll = v }
    if let v = d["invertScroll"] as? Bool { invertScroll = v }
    if let v = d["exclude"] as? [String] { exclude = v }
    for (k, s) in d["buttons"] as? [String: String] ?? [:] {
      // 0 / 1 是左右键，绑了等于把鼠标废掉，不认
      if let b = Int64(k), b >= 2, let act = Act(rawValue: s) { buttons[b] = act }
    }
  }

  var summary: String {
    let b = buttons.sorted { $0.key < $1.key }.map { "\($0.key)=\($0.value.rawValue)" }
    return "中键甩=\(middleDrag ? "开(\(Int(dragDistance))点)" : "关") 顶边滚轮=\(edgeScroll ? "开" : "关")"
      + " buttons=[\(b.joined(separator: " "))] exclude=\(exclude)"
  }
}

var cfg = Config()
var configPath: String?
var configStamp: Date?

func reloadConfig() {
  guard let p = configPath else { return }
  let stamp = (try? FileManager.default.attributesOfItem(atPath: p))?[.modificationDate] as? Date
  guard stamp != configStamp else { return }
  configStamp = stamp
  if stamp == nil {
    cfg = Config()
    logLine("配置文件不在（\(p)），按默认值跑: \(cfg.summary)")
  } else if let c = Config(path: p) {
    cfg = c
    logLine("配置: \(cfg.summary)")
  } else {
    logLine("⚠️ 配置读不懂（JSON 写坏了？），沿用上一版")
  }
  frontCache = (0, false)
}

// MARK: - 日志

let LOG = ("~/Library/Logs/mouse-spaces.log" as NSString).expandingTildeInPath

func logLine(_ s: String) {
  let f = DateFormatter()
  f.dateFormat = "yyyy-MM-dd HH:mm:ss"
  let line = "\(f.string(from: Date())) \(s)\n"
  if let h = FileHandle(forWritingAtPath: LOG) {
    h.seekToEndOfFile(); h.write(line.data(using: .utf8)!); h.closeFile()
  } else {
    try? line.write(toFile: LOG, atomically: true, encoding: .utf8)
  }
  print(s)
}

// MARK: - 切桌面

// 系统「向左/右移动一个空间」= symbolic hotkey 79 / 81。照系统设置里实际绑的键发；
// 表里没有这一项 = 从没改过 = 出厂的 ⌃← / ⌃→。被关掉了返回 nil。
func hotkey(_ dir: Dir) -> (key: CGKeyCode, flags: CGEventFlags)? {
  var key: CGKeyCode = dir == .left ? 123 : 124
  var mods = CGEventFlags.maskControl.rawValue
  let table = UserDefaults(suiteName: "com.apple.symbolichotkeys")?
    .dictionary(forKey: "AppleSymbolicHotKeys")
  if let hk = table?[dir == .left ? "79" : "81"] as? [String: Any] {
    if (hk["enabled"] as? Bool) == false { return nil }
    if let p = (hk["value"] as? [String: Any])?["parameters"] as? [Int], p.count == 3 {
      key = CGKeyCode(p[1]); mods = UInt64(p[2])
    }
  }
  // 真实的方向键事件自带 fn + 小键盘两个标志位，合成的也带上才对得上
  if (123...126).contains(key) {
    mods |= CGEventFlags.maskSecondaryFn.rawValue | CGEventFlags.maskNumericPad.rawValue
  }
  return (key, CGEventFlags(rawValue: mods))
}

@discardableResult
func switchSpace(_ dir: Dir) -> Bool {
  guard let hk = hotkey(dir) else { return false }
  let src = CGEventSource(stateID: .hidSystemState)
  for down in [true, false] {
    guard let e = CGEvent(keyboardEventSource: src, virtualKey: hk.key, keyDown: down)
    else { return false }
    e.flags = hk.flags
    e.post(tap: .cghidEventTap)
  }
  return true
}

// 当前桌面的编号。私有 API，只有 selftest 拿它对答案；符号哪天没了就返回 nil，不连累别的。
func activeSpace() -> UInt64? {
  typealias Conn = @convention(c) () -> Int32
  typealias Active = @convention(c) (Int32) -> UInt64
  guard let h = dlopen(nil, RTLD_NOW),
        let conn = dlsym(h, "CGSMainConnectionID"),
        let active = dlsym(h, "CGSGetActiveSpace") else { return nil }
  return unsafeBitCast(active, to: Active.self)(unsafeBitCast(conn, to: Conn.self)())
}

func waitFor(_ cond: () -> Bool, upTo seconds: Double) -> Bool {
  let deadline = Date().addingTimeInterval(seconds)
  while !cond() && Date() < deadline { usleep(50_000) }
  return cond()
}

func selftest() -> Int32 {
  guard AXIsProcessTrusted() else {
    print("❌ 本进程没有辅助功能权限，按键发不出去")
    return 1
  }
  guard let home = activeSpace() else {
    print("⚠️ 读不到当前桌面编号，没法对答案（切换本身可能是好的，手动试 left / right）")
    return 3
  }
  // 在最右边那个桌面上「往右」是切不动的，所以两个方向都试
  for (go, back) in [(Dir.right, Dir.left), (Dir.left, Dir.right)] {
    guard switchSpace(go) else {
      print("❌ 系统快捷键「向\(go == .left ? "左" : "右")移动一个空间」被关了")
      return 1
    }
    guard waitFor({ activeSpace() != home }, upTo: 1.5) else { continue }
    usleep(700_000)   // 等切换动画走完，动画中途再按会被吃掉
    switchSpace(back)
    let returned = waitFor({ activeSpace() == home }, upTo: 1.5)
    print("✅ 切得动（往\(go == .left ? "左" : "右")一格" + (returned ? "，已切回原桌面）" : "）⚠️ 但没切回来，手动切一下"))
    return 0
  }
  print("❌ 按键发出去了，桌面没动（只有一个桌面？）")
  return 1
}

// MARK: - 通知中心

// 触控板「两指从右边缘往里滑」的鼠标版。系统没给它配快捷键，但菜单栏的时钟就是它的开关：
// 按一下拉出来，再按一下收回去。用辅助功能去按，不挪光标。
@discardableResult
func toggleNotifications() -> Bool {
  guard let cc = NSRunningApplication
    .runningApplications(withBundleIdentifier: "com.apple.controlcenter").first else { return false }
  let app = AXUIElementCreateApplication(cc.processIdentifier)
  AXUIElementSetMessagingTimeout(app, 1)   // 对面卡住时别陪它等满默认的 6 秒
  var bar: CFTypeRef?, items: CFTypeRef?
  guard AXUIElementCopyAttributeValue(app, "AXExtrasMenuBar" as CFString, &bar) == .success,
        let bar, CFGetTypeID(bar) == AXUIElementGetTypeID(),
        AXUIElementCopyAttributeValue(bar as! AXUIElement, kAXChildrenAttribute as CFString, &items) == .success
  else { return false }
  for item in items as? [AXUIElement] ?? [] {
    var id: CFTypeRef?
    AXUIElementCopyAttributeValue(item, kAXIdentifierAttribute as CFString, &id)
    if id as? String == "com.apple.menuextra.clock" {
      return AXUIElementPerformAction(item, kAXPressAction as CFString) == .success
    }
  }
  return false
}

// MARK: - 让路

// 游戏里中键是转视角 / 拖地图、滚轮是换武器，不能抢。Steam 的和分类标成游戏的自动认，
// 其余写进配置的 exclude。读 Info.plist 要碰磁盘，所以按 pid 记一下，前台没换就不重查。
var frontCache: (pid: pid_t, skip: Bool) = (0, false)

func frontExcluded() -> Bool {
  guard let app = NSWorkspace.shared.frontmostApplication else { return false }
  if app.processIdentifier == frontCache.pid { return frontCache.skip }
  let id = app.bundleIdentifier ?? "", name = app.localizedName ?? ""
  let paths = [app.bundleURL?.path, app.executableURL?.path].compactMap { $0 }
  let category = app.bundleURL.flatMap { Bundle(url: $0) }?
    .object(forInfoDictionaryKey: "LSApplicationCategoryType") as? String ?? ""
  let skip = paths.contains { $0.contains("/steamapps/") }
    || category.contains("games")
    || cfg.exclude.contains {
      id.localizedCaseInsensitiveContains($0) || name.localizedCaseInsensitiveContains($0)
    }
  frontCache = (app.processIdentifier, skip)
  return skip
}

// MARK: - 手势

let MIDDLE: Int64 = 2
let MAGIC: Int64 = 0x6D73_7061   // 自己补发的事件打个记号，回调里认出来直接放行

enum Middle {
  case idle
  case held(at: CGPoint, flags: CGEventFlags, x: Int64, y: Int64)   // 按下已吞，还在看甩不甩
  case done                                                          // 这一下已经切过了，等松手
}

var tap: CFMachPort?
var middle = Middle.idle
var swallowed = Set<Int64>()   // buttons 表里按下时吞掉的键，等松开配对
var lastFire = Date.distantPast

func fire(_ dir: Dir, _ why: String) {
  // 拨一下滚轮是一串事件，只认第一下；也挡住动画没走完时的连发
  let now = Date()
  guard now.timeIntervalSince(lastFire) > 0.3 else { return }
  lastFire = now
  // 别在 tap 回调里干活：回调一慢，系统会把 tap 停掉，停摆期间整台机器的鼠标都跟着卡
  DispatchQueue.main.async {
    let arrow = dir == .left ? "←" : "→"
    if switchSpace(dir) {
      logLine("\(why) \(arrow)")
    } else {
      logLine("⚠️ \(why) \(arrow) 没切成：系统快捷键被关了。"
        + "去 系统设置 → 键盘 → 键盘快捷键 → 调度中心，把「向左/右移动一个空间」打开")
    }
  }
}

func fireNotify(_ why: String) {
  // 辅助功能调用是跨进程同步的，放后台跑：主线程要留给 tap 回调
  DispatchQueue.global(qos: .userInteractive).async {
    let ok = toggleNotifications()
    DispatchQueue.main.async {
      logLine(ok ? "\(why) 通知中心" : "⚠️ \(why) 通知中心没叫出来：菜单栏里按不到时钟")
    }
  }
}

func postMiddle(_ type: CGEventType, at p: CGPoint, flags: CGEventFlags) {
  guard let e = CGEvent(mouseEventSource: nil, mouseType: type,
                        mouseCursorPosition: p, mouseButton: .center) else { return }
  e.setIntegerValueField(.mouseEventButtonNumber, value: MIDDLE)
  e.setIntegerValueField(.mouseEventClickState, value: 1)
  e.setIntegerValueField(.eventSourceUserData, value: MAGIC)
  e.flags = flags
  e.post(tap: .cgSessionEventTap)
}

func atTopEdge(_ p: CGPoint) -> Bool {
  var display = CGDirectDisplayID(0)
  var n: UInt32 = 0
  guard CGGetDisplaysWithPoint(p, 1, &display, &n) == .success, n > 0 else { return false }
  return p.y <= CGDisplayBounds(display).minY + 2
}

// 返回 true = 吞掉这个事件
func handle(_ type: CGEventType, _ e: CGEvent) -> Bool {
  if type == .tapDisabledByTimeout || type == .tapDisabledByUserInput {
    // 停摆期间的 down / up 没看见，手里的状态不可信，清零重来
    middle = .idle
    swallowed.removeAll()
    if let t = tap { CGEvent.tapEnable(tap: t, enable: true) }
    return false
  }
  if e.getIntegerValueField(.eventSourceUserData) == MAGIC { return false }
  let b = e.getIntegerValueField(.mouseEventButtonNumber)

  switch type {
  case .otherMouseDown:
    if frontExcluded() { return false }
    if let act = cfg.buttons[b] {
      swallowed.insert(b)
      switch act {
      case .left: fire(.left, "键\(b)")
      case .right: fire(.right, "键\(b)")
      case .notify: fireNotify("键\(b)")
      }
      return true
    }
    if b == MIDDLE && cfg.middleDrag {
      middle = .held(at: e.location, flags: e.flags, x: 0, y: 0)
      return true
    }

  case .otherMouseDragged:
    switch middle {
    case .idle:
      return false
    case .held(let at, let flags, var x, var y):
      // 用位移增量而不是光标坐标：光标顶在屏幕边上时坐标不动，增量照样有
      x += e.getIntegerValueField(.mouseEventDeltaX)
      y += e.getIntegerValueField(.mouseEventDeltaY)
      if Double(abs(x)) >= cfg.dragDistance && abs(x) > abs(y) {
        middle = .done   // 按一次只切一格
        fire((x < 0) != cfg.invertDrag ? .right : .left, "中键甩")
      } else {
        middle = .held(at: at, flags: flags, x: x, y: y)
      }
    case .done:
      break
    }
    // 按下那一下 app 没收到，「拖动」也别让它看见，当普通移动放行
    e.type = .mouseMoved

  case .otherMouseUp:
    if swallowed.remove(b) != nil { return true }
    guard b == MIDDLE else { return false }
    switch middle {
    case .idle:
      return false
    case .held(let at, let flags, _, _):
      // 没甩够 = 只是想点一下中键，原样补一对
      middle = .idle
      postMiddle(.otherMouseDown, at: at, flags: flags)
      postMiddle(.otherMouseUp, at: e.location, flags: e.flags)
      return true
    case .done:
      middle = .idle
      return true
    }

  case .scrollWheel:
    // IsContinuous = 触控板 / 妙控鼠标，那边有三指滑，不归这里管
    guard cfg.edgeScroll, e.getIntegerValueField(.scrollWheelEventIsContinuous) == 0
    else { return false }
    let d = e.getIntegerValueField(.scrollWheelEventDeltaAxis1)
    if d != 0 && atTopEdge(e.location) && !frontExcluded() {
      fire((d > 0) != cfg.invertScroll ? .left : .right, "顶边滚轮")
    }

  default:
    break
  }
  return false
}

// MARK: - 常驻

func daemon(_ path: String?) -> Never {
  // 每切一次记一行；攒过 1MB 就清掉重记
  if let size = (try? FileManager.default.attributesOfItem(atPath: LOG))?[.size] as? Int,
     size > 1_000_000 {
    try? FileManager.default.removeItem(atPath: LOG)
  }

  // 第一次跑会弹一次系统对话框，点「打开系统设置」就能直接跳到辅助功能那一页。
  let trusted = AXIsProcessTrustedWithOptions(
    [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary)
  logLine("启动，辅助功能权限: \(trusted ? "有 ✅" : "无 ❌（勾上之后会自己接上）")")
  if !trusted {
    while !AXIsProcessTrusted() { sleep(2) }
    // 半路拿到的权限在本进程里不一定算数，退出让 launchd（KeepAlive）拉个新的
    logLine("拿到权限了，重启自己让它生效")
    exit(0)
  }

  configPath = path
  reloadConfig()
  Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { _ in reloadConfig() }

  let types: [CGEventType] = [.otherMouseDown, .otherMouseUp, .otherMouseDragged, .scrollWheel]
  let mask = types.reduce(CGEventMask(0)) { $0 | (CGEventMask(1) << CGEventMask($1.rawValue)) }
  guard let t = CGEvent.tapCreate(
    tap: .cgSessionEventTap, place: .headInsertEventTap, options: .defaultTap,
    eventsOfInterest: mask,
    callback: { _, type, e, _ in handle(type, e) ? nil : Unmanaged.passUnretained(e) },
    userInfo: nil)
  else {
    logLine("❌ event tap 建不起来，退出让 launchd 重拉")
    exit(1)
  }
  tap = t
  CFRunLoopAddSource(CFRunLoopGetMain(), CFMachPortCreateRunLoopSource(nil, t, 0), .commonModes)
  CGEvent.tapEnable(tap: t, enable: true)
  logLine("就绪")

  // 要 NSApplication 的 run loop：光 CFRunLoop 的话 NSWorkspace 的前台 app 不更新
  NSApplication.shared.setActivationPolicy(.accessory)
  NSApplication.shared.run()
  exit(0)
}

// MARK: -

let args = Array(CommandLine.arguments.dropFirst())
switch args.first {
case "left", "right":
  if !AXIsProcessTrusted() {
    FileHandle.standardError.write("⚠️ 本进程没有辅助功能权限，按键多半发不出去\n".data(using: .utf8)!)
  }
  exit(switchSpace(Dir(rawValue: args[0])!) ? 0 : 1)
case "notify":
  exit(toggleNotifications() ? 0 : 1)
case "selftest":
  exit(selftest())
case "daemon":
  daemon(args.count > 1 ? args[1] : nil)
default:
  FileHandle.standardError.write(
    "用法: mouse-spaces left | right | notify | selftest | daemon [配置文件]\n".data(using: .utf8)!)
  exit(2)
}
