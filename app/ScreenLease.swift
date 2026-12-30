// Menu bar button for ScreenLease. All state lives in screenlease.py; this only shows it.
import AppKit

struct Lease: Decodable {
    let id: String
    let agent: String
    let task: String
    let started: Double
}

struct Status: Decodable {
    let user: String
    let locked: Bool
    let leases: [Lease]
    let finished: [Lease]
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    private let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    private var last: Status?
    private var keepAwake: NSObjectProtocol?

    // The app is built into <project>/build/, so the tool is two levels up.
    private let cli = Bundle.main.bundleURL
        .deletingLastPathComponent()
        .deletingLastPathComponent()
        .appendingPathComponent("screenlease.py")

    func applicationDidFinishLaunching(_ notification: Notification) {
        refresh()
        let timer = Timer(timeInterval: 2, repeats: true) { [weak self] _ in self?.refresh() }
        RunLoop.main.add(timer, forMode: .common)
    }

    @discardableResult
    private func tool(_ arguments: [String]) -> Data {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        process.arguments = [cli.path] + arguments
        let pipe = Pipe()
        process.standardOutput = pipe
        do { try process.run() } catch { return Data() }
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        return data
    }

    private func refresh() {
        guard let status = try? JSONDecoder().decode(Status.self, from: tool(["status", "--json"])) else {
            item.button?.title = "⚠️ ScreenLease error"
            item.menu = menu(for: nil)
            return
        }
        let previous = last
        last = status

        let away = status.user == "away"
        let busy = !status.leases.isEmpty
        item.button?.title = away ? (busy ? "🤖 Testing" : "🟢 Away")
                                  : (busy ? "⚠️ Test running" : "🖥 Here")
        item.menu = menu(for: status)
        stayAwake(away)

        if previous?.user == "away" && !away && busy {
            alertStillRunning(status.leases)
        } else if let previous, previous.user == "here", !away, !previous.leases.isEmpty, !busy {
            notify("All tests are finished. The screen is yours.")
        }
    }

    private func menu(for status: Status?) -> NSMenu {
        let menu = NSMenu()
        func info(_ text: String) {
            menu.addItem(NSMenuItem(title: text, action: nil, keyEquivalent: ""))
        }
        func button(_ text: String, _ action: Selector) {
            let entry = NSMenuItem(title: text, action: action, keyEquivalent: "")
            entry.target = self
            menu.addItem(entry)
        }

        if let status {
            let away = status.user == "away"
            button(away ? "I'm back" : "I'm leaving (agents may use the screen)", #selector(toggle))
            menu.addItem(.separator())
            for lease in status.leases {
                info("Running: " + describe(lease))
            }
            if status.leases.isEmpty { info("No tests running") }
            if !status.finished.isEmpty { info("Tests finished since you left: \(status.finished.count)") }
            if away && status.locked { info("Screen is locked, so agents cannot test") }
        } else {
            info("Cannot read status from \(cli.path)")
        }
        menu.addItem(.separator())
        button("Quit", #selector(quit))
        return menu
    }

    private func describe(_ lease: Lease) -> String {
        let minutes = Int((Date().timeIntervalSince1970 - lease.started) / 60)
        return "\(lease.agent): \(lease.task) (\(minutes) min)"
    }

    /// While the user is away, stop the display and the Mac from sleeping.
    private func stayAwake(_ on: Bool) {
        if on, keepAwake == nil {
            keepAwake = ProcessInfo.processInfo.beginActivity(
                options: [.idleDisplaySleepDisabled, .idleSystemSleepDisabled],
                reason: "Agents may be testing on the screen")
        } else if !on, let activity = keepAwake {
            ProcessInfo.processInfo.endActivity(activity)
            keepAwake = nil
        }
    }

    private func alertStillRunning(_ leases: [Lease]) {
        let alert = NSAlert()
        alert.alertStyle = .warning
        alert.messageText = "Tests are still running"
        alert.informativeText = "Started while you were away:\n\n"
            + leases.map { "• " + describe($0) }.joined(separator: "\n")
            + "\n\nThey may finish. No new tests can start."
        NSApp.activate(ignoringOtherApps: true)
        alert.runModal()
    }

    private func notify(_ text: String) {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
        process.arguments = ["-e", "display notification \"\(text)\" with title \"ScreenLease\" sound name \"Glass\""]
        try? process.run()
    }

    @objc private func toggle() {
        tool([last?.user == "away" ? "back" : "away"])
        refresh()
    }

    @objc private func quit() {
        // Whoever clicks Quit is at the machine.
        tool(["back"])
        NSApp.terminate(nil)
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
