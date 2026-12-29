import AppKit
import ApplicationServices

let home = FileManager.default.homeDirectoryForCurrentUser
let command = home.appendingPathComponent(".local/bin/dev-switch")
func ready() -> Bool {
    guard let s = CGSessionCopyCurrentDictionary() as? [String:Any] else { return false }
    return s["kCGSSessionOnConsoleKey"] as? Bool == true
        && s["kCGSessionLoginDoneKey"] as? Bool == true
        && s["CGSSessionScreenIsLocked"] as? Bool != true
        && s["kCGSSessionUserIDKey"] as? Int == Int(getuid())
}

func attr(_ item: AXUIElement, _ name: String) -> CFTypeRef? {
    var value: CFTypeRef?
    guard AXUIElementCopyAttributeValue(item, name as CFString, &value) == .success else { return nil }
    return value
}
func children(_ item: AXUIElement) -> [AXUIElement] {
    attr(item, "AXChildren") as? [AXUIElement] ?? []
}
func descendants(_ element: AXUIElement, depth: Int) -> [AXUIElement] {
    if depth == 0 { return [] }
    return children(element).prefix(32).flatMap { [$0] + descendants($0, depth: depth - 1) }
}
func userMenu() -> AXUIElement? {
    guard AXIsProcessTrusted() else { return nil }
    for app in NSWorkspace.shared.runningApplications where ["com.apple.controlcenter","com.apple.MenuBarAgent"].contains(app.bundleIdentifier ?? "") {
        let root = AXUIElementCreateApplication(app.processIdentifier)
        AXUIElementSetMessagingTimeout(root, 1)
        guard let bar = attr(root, "AXExtrasMenuBar"), CFGetTypeID(bar) == AXUIElementGetTypeID() else { continue }
        for item in descendants(bar as! AXUIElement, depth: 3) {
            let id = (attr(item,"AXIdentifier") as? String ?? "").lowercased()
            let desc = (attr(item,"AXDescription") as? String ?? "").lowercased()
            if id == "com.apple.menuextra.user" || id.contains("userswitch") ||
                desc == "fast user switching" || desc == "user switching" { return item }
        }
    }
    return nil
}

// Match one explicit local account only. Never type, select by position or handle authentication.
func request(_ uid: uid_t) -> Bool {
    guard ready(), uid >= 501, uid != getuid(), let button = userMenu(),
          let entry = getpwuid(uid) else { return false }
    let names = [String(cString: entry.pointee.pw_name),
                 String(cString: entry.pointee.pw_gecos).components(separatedBy:",")[0]].filter { !$0.isEmpty }
    guard AXUIElementPerformAction(button, kAXPressAction as CFString) == .success else { return false }
    for _ in 0..<18 {
        usleep(80000)
        guard ready() else { return false }
        var items = descendants(button, depth: 3)
        for app in NSRunningApplication.runningApplications(withBundleIdentifier:"com.apple.controlcenter") {
            let root = AXUIElementCreateApplication(app.processIdentifier)
            AXUIElementSetMessagingTimeout(root, 1)
            for window in attr(root,"AXWindows") as? [AXUIElement] ?? [] {
                items += descendants(window, depth: 7)
            }
        }
        let matches = items.filter { item in
            guard let role = attr(item,"AXRole") as? String,
                  ["AXMenuItem","AXButton","AXRadioButton","AXCheckBox"].contains(role) else { return false }
            return ["AXTitle","AXDescription"].contains { field in
                guard let title = attr(item,field) as? String else { return false }
                return names.contains(title)
            }
        }
        if matches.count == 1 {
            return AXUIElementPerformAction(matches[0], kAXPressAction as CFString) == .success
        }
    }
    return false
}

final class Monitor {
    var active = false
    var pending: Timer?
    var observers: [NSObjectProtocol] = []
    var current: Process?
    var checks = 0

    func pause() {
        active = false
        pending?.invalidate()
        pending = nil
    }
    func resume() {
        pending?.invalidate()
        active = true
        checks = 0
        pending = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] timer in
            guard let self = self, self.active else { timer.invalidate(); return }
            if !ready() { self.checks = 0; return }
            self.checks += 1
            guard self.checks >= 5 else { return }
            timer.invalidate()
            if self.current?.isRunning == true { return }
            let p = Process()
            p.executableURL = command
            p.arguments = ["_resume"]
            self.current = p
            try? p.run()
        }
    }
    func run() {
        let center = NSWorkspace.shared.notificationCenter
        observers.append(center.addObserver(forName:NSWorkspace.sessionDidResignActiveNotification,
            object:nil,queue:.main) { [weak self] _ in self?.pause() })
        observers.append(center.addObserver(forName:NSWorkspace.sessionDidBecomeActiveNotification,
            object:nil,queue:.main) { [weak self] _ in self?.resume() })
        // A new login can start this agent before its first activation notification.
        // Installation while already signed in should not change a live layout.
        let marker = home.appendingPathComponent(".local/state/dev-switch/initial")
        if FileManager.default.fileExists(atPath: marker.path) {
            try? FileManager.default.removeItem(at: marker)
        } else {
            resume()
        }
        RunLoop.main.run()
    }
}
switch CommandLine.arguments.dropFirst().first {
case "watch":
    let monitor = Monitor()
    withExtendedLifetime(monitor) { monitor.run() }
case "ready": exit(ready() ? 0 : 1)
case "menu": print(!AXIsProcessTrusted() ? "permission unavailable" : userMenu() == nil ? "menu unavailable" : "menu found")
case "request":
    guard CommandLine.arguments.count == 3, let uid = uid_t(CommandLine.arguments[2]) else { exit(2) }
    exit(request(uid) ? 0 : 1)
default: exit(2)
}
