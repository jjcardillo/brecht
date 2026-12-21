// Brecht as a real Mac app (24 Nov 2026). Its own window, Dock icon and menus; inside, Brecht's page in a web view
// (WebKit, the engine Safari uses). It starts Brecht's server on this Mac if it isn't running. Built by scripts/make_brecht_app.sh, which fills in REPO_PATH and UV_PATH.
//
// What the page needs from a real app, handled here: its alerts and questions as Mac dialogs; Import's file picker;
// Export's files saved to Downloads (and shown in Finder); the PDF saved there and opened in Preview; links that leave
// Brecht opened in the usual browser; copy and paste through the Edit menu.

import Cocoa
import WebKit

let REPO = "REPO_PATH"
let UV = "UV_PATH"
let HOST = "http://127.0.0.1:8770"
let START = URL(string: "\(HOST)/")!

func serverAnswers() -> Bool {
    var ok = false
    let done = DispatchSemaphore(value: 0)
    var req = URLRequest(url: URL(string: "\(HOST)/login")!)
    req.timeoutInterval = 1.5
    URLSession.shared.dataTask(with: req) { _, resp, _ in
        ok = (resp as? HTTPURLResponse) != nil
        done.signal()
    }.resume()
    _ = done.wait(timeout: .now() + 2)
    return ok
}

func startServer() {
    let logs = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/brecht.log").path
    let p = Process()
    p.executableURL = URL(fileURLWithPath: "/bin/bash")
    // Brecht's own Python first (works with no internet, on a plane say); uv only if that is missing, told not to go online.
    let run = "if [ -x .venv/bin/uvicorn ]; then exec .venv/bin/uvicorn \"$@\"; else exec \"\(UV)\" run --offline uvicorn \"$@\"; fi"
    p.arguments = ["-c", "cd \"\(REPO)\" && (nohup /bin/bash -c '\(run)' brecht brecht.server:app --host 127.0.0.1 --port 8770 >> \"\(logs)\" 2>&1 &)"]
    try? p.run()
    p.waitUntilExit()
}

class Pane: NSObject, WKUIDelegate, WKNavigationDelegate, WKDownloadDelegate, NSWindowDelegate {
    let window: NSWindow
    let web: WKWebView
    static var open: [Pane] = []

    init(url: URL, config: WKWebViewConfiguration? = nil, frameName: String = "BrechtMain", title: String = "Brecht") {
        let cfg = config ?? {
            let c = WKWebViewConfiguration()
            c.websiteDataStore = .default()
            c.preferences.javaScriptCanOpenWindowsAutomatically = true
            return c
        }()
        web = WKWebView(frame: .zero, configuration: cfg)
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1440, height: 900),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
                          backing: .buffered, defer: false)
        super.init()
        window.title = title
        window.contentView = web
        window.delegate = self
        window.isReleasedWhenClosed = false
        window.setFrameAutosaveName(frameName)
        if window.frame.width < 400 { window.center() }
        web.uiDelegate = self
        web.navigationDelegate = self
        web.allowsMagnification = true
        if config == nil { web.load(URLRequest(url: url)) }
        window.makeKeyAndOrderFront(nil)
        Pane.open.append(self)
    }

    func windowWillClose(_ notification: Notification) { Pane.open.removeAll { $0 === self } }

    // Keep the window's title in step with the page's ("Brecht").
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if let t = webView.title, !t.isEmpty { window.title = t }
    }

    // ----- the page's own dialogs -----
    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let a = NSAlert(); a.messageText = message; a.addButton(withTitle: "OK")
        a.beginSheetModal(for: window) { _ in completionHandler() }
    }
    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let a = NSAlert(); a.messageText = message; a.addButton(withTitle: "OK"); a.addButton(withTitle: "Cancel")
        a.beginSheetModal(for: window) { r in completionHandler(r == .alertFirstButtonReturn) }
    }
    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String, defaultText: String?, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (String?) -> Void) {
        let a = NSAlert(); a.messageText = prompt; a.addButton(withTitle: "OK"); a.addButton(withTitle: "Cancel")
        let f = NSTextField(frame: NSRect(x: 0, y: 0, width: 300, height: 24)); f.stringValue = defaultText ?? ""; a.accessoryView = f
        a.beginSheetModal(for: window) { r in completionHandler(r == .alertFirstButtonReturn ? f.stringValue : nil) }
    }
    // Import's file picker.
    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        let p = NSOpenPanel(); p.allowsMultipleSelection = parameters.allowsMultipleSelection; p.canChooseDirectories = false
        p.beginSheetModal(for: window) { r in completionHandler(r == .OK ? p.urls : nil) }
    }

    // ----- new windows: the PDF in a Brecht window; anything outside Brecht in the usual browser -----
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration, for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        guard let url = navigationAction.request.url else { return nil }
        if url.path.contains("/script/export") {
            // An export (the PDF opens this way): saved to Downloads, then opened in Preview to read, print or send.
            webView.startDownload(using: URLRequest(url: url)) { d in d.delegate = self; self.openWhenDone = true }
            return nil
        }
        NSWorkspace.shared.open(url)
        return nil
    }

    // Links that leave Brecht go to the usual browser; files to download become downloads.
    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if navigationAction.shouldPerformDownload { decisionHandler(.download); return }
        if let url = navigationAction.request.url, url.host == "127.0.0.1", navigationAction.targetFrame?.isMainFrame == true,
           !(url.path == "/" || ["/login", "/api", "/static", "/invite"].contains(where: { url.path.hasPrefix($0) })) {
            NSWorkspace.shared.open(url); decisionHandler(.cancel); return
        }
        if let url = navigationAction.request.url, url.host != "127.0.0.1", url.scheme?.hasPrefix("http") == true {
            NSWorkspace.shared.open(url); decisionHandler(.cancel); return
        }
        decisionHandler(.allow)
    }
    func webView(_ webView: WKWebView, decidePolicyFor navigationResponse: WKNavigationResponse, decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        let disp = (navigationResponse.response as? HTTPURLResponse)?.value(forHTTPHeaderField: "Content-Disposition") ?? ""
        if disp.lowercased().hasPrefix("attachment") || !navigationResponse.canShowMIMEType { decisionHandler(.download) } else { decisionHandler(.allow) }
    }
    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) { download.delegate = self }
    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) { download.delegate = self }

    // ----- downloads: into Downloads, never over a file already there -----
    var saved: URL?
    var openWhenDone = false
    func webViewDidClose(_ webView: WKWebView) { window.close() }
    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
        let dir = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask)[0]
        let base = (suggestedFilename as NSString).deletingPathExtension, ext = (suggestedFilename as NSString).pathExtension
        var url = dir.appendingPathComponent(suggestedFilename), n = 2
        while FileManager.default.fileExists(atPath: url.path) {
            url = dir.appendingPathComponent("\(base) \(n)" + (ext.isEmpty ? "" : ".\(ext)")); n += 1
        }
        saved = url
        completionHandler(url)
    }
    func downloadDidFinish(_ download: WKDownload) {
        guard let u = saved else { return }
        if openWhenDone { NSWorkspace.shared.open(u); openWhenDone = false } else { NSWorkspace.shared.activateFileViewerSelecting([u]) }
    }
}

// Testing (for Claude, only while ~/Library/Application Support/Brecht/testing exists): a notification
// "com.bluesheepfilms.brecht.test" with userInfo {"js": "...", "out": "/path"} runs the JavaScript in the front window
// (if any) and then saves a picture of that window, and the script's result, at "out" (.png and .txt).
func testingOn() -> Bool {
    FileManager.default.fileExists(atPath: FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/Brecht/testing").path)
}
func listenForTests() {
    DistributedNotificationCenter.default().addObserver(forName: Notification.Name("com.bluesheepfilms.brecht.test"), object: nil, queue: .main) { n in
        guard testingOn(), let pane = Pane.open.last, let out = n.userInfo?["out"] as? String else { return }
        let snap = {
            pane.web.takeSnapshot(with: nil) { img, _ in
                if let img = img, let tiff = img.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff), let png = rep.representation(using: .png, properties: [:]) {
                    try? png.write(to: URL(fileURLWithPath: out + ".png"))
                }
            }
        }
        if let js = n.userInfo?["js"] as? String, !js.isEmpty {
            pane.web.callAsyncJavaScript(js, arguments: [:], in: nil, in: .page) { r in
                let text: String
                switch r { case .success(let v): text = "\(v)"; case .failure(let e): text = "ERROR \(e)" }
                try? text.write(toFile: out + ".txt", atomically: true, encoding: .utf8)
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.4, execute: snap)
            }
        } else { snap() }
    }
}

class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationDidFinishLaunching(_ n: Notification) {
        buildMenus()
        listenForTests()
        if !serverAnswers() {
            startServer()
            for _ in 0..<40 { if serverAnswers() { break }; Thread.sleep(forTimeInterval: 0.5) }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) {
            if Pane.open.isEmpty { _ = Pane(url: START) }
            NSApp.activate(ignoringOtherApps: true)
        }
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ s: NSApplication) -> Bool { true }
    // brecht://p/3: that script, in the Brecht window.
    func application(_ application: NSApplication, open urls: [URL]) {
        for u in urls where u.scheme == "brecht" {
            let parts = ([u.host ?? ""] + u.pathComponents).filter { !$0.isEmpty && $0 != "/" }
            let target = parts.count >= 2 && parts[0] == "p" && Int(parts[1]) != nil ? URL(string: "\(HOST)/#/p/\(parts[1])/script")! : START
            if let pane = Pane.open.first(where: { $0.web.url?.host == "127.0.0.1" }) {
                pane.web.load(URLRequest(url: target)); pane.window.makeKeyAndOrderFront(nil)
            } else { _ = Pane(url: target) }
            NSApp.activate(ignoringOtherApps: true)
        }
    }
    func applicationShouldHandleReopen(_ s: NSApplication, hasVisibleWindows: Bool) -> Bool {
        if !hasVisibleWindows { _ = Pane(url: START) }
        return true
    }

    func buildMenus() {
        let main = NSMenu()
        func menu(_ title: String, _ items: [NSMenuItem]) {
            let top = NSMenuItem(); let m = NSMenu(title: title); items.forEach { m.addItem($0) }; top.submenu = m; main.addItem(top)
        }
        func item(_ t: String, _ a: Selector?, _ k: String, _ mods: NSEvent.ModifierFlags = .command) -> NSMenuItem {
            let i = NSMenuItem(title: t, action: a, keyEquivalent: k); i.keyEquivalentModifierMask = mods; return i
        }
        menu("Brecht", [item("About Brecht", #selector(NSApplication.orderFrontStandardAboutPanel(_:)), ""), .separator(),
                        item("Hide Brecht", #selector(NSApplication.hide(_:)), "h"), item("Hide Others", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option]),
                        .separator(), item("Quit Brecht", #selector(NSApplication.terminate(_:)), "q")])
        // Undo and redo (⌘Z, ⇧⌘Z) are the script page's own, so they aren't in this menu.
        menu("Edit", [item("Cut", #selector(NSText.cut(_:)), "x"), item("Copy", #selector(NSText.copy(_:)), "c"),
                      item("Paste", #selector(NSText.paste(_:)), "v"), item("Select All", #selector(NSText.selectAll(_:)), "a")])
        menu("View", [item("Reload", #selector(WKWebView.reload(_:)), "r"), item("Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)), "f", [.command, .control])])
        menu("Window", [item("Minimise", #selector(NSWindow.performMiniaturize(_:)), "m"), item("Close", #selector(NSWindow.performClose(_:)), "w")])
        NSApp.mainMenu = main
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
