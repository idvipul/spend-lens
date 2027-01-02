import Foundation
import Observation
import UIKit

/// Everything the screens show, and the calls that change it.
@MainActor
@Observable
final class AppModel {
    var signedIn: Bool
    var who = ""
    var budget: Budget?
    var months: [Month] = []
    var kinds: [Kind] = []
    var receipts: [Receipt] = []
    var usage: Usage?
    var busy = false
    var message: String?
    var problem: String?
    var notice: String?

    private let api: API

    init() {
        let token = Keychain.load()
        api = API(token: token)
        signedIn = token != nil
    }

    // Signing in with a 6-digit code sent to an email on the allow-list.

    func sendCode(to email: String) async throws {
        let _: Sent = try await api.call("/auth/email/start", method: "POST", json: ["email": email])
    }

    /// Someone not on the list asks to join: the owner gets an email, as on the web.
    func askToJoin(email: String, name: String) async throws {
        let _: Sent = try await api.call("/auth/join", method: "POST", json: ["email": email, "name": name])
    }

    func verify(email: String, code: String) async throws {
        let session: Session = try await api.call(
            "/auth/email/verify", method: "POST", json: ["email": email, "code": code]
        )
        Keychain.save(session.token)
        api.token = session.token
        signedIn = true
        await refresh()
    }

    /// An access key from the owner, the same as "Use an access key instead" on the web.
    func signIn(key: String) async throws {
        let cleaned = key.trimmingCharacters(in: .whitespacesAndNewlines)
        api.token = cleaned
        do {
            let _: Me = try await api.call("/me")
        } catch {
            api.token = nil
            if let error = error as? APIError, error == .signedOut {
                throw APIError(message: "That access key didn't work. Check it and try again.")
            }
            throw error
        }
        Keychain.save(cleaned)
        signedIn = true
        await refresh()
    }

    func signOut() {
        Keychain.delete()
        api.token = nil
        signedIn = false
        who = ""
        budget = nil
        months = []
        kinds = []
        receipts = []
        usage = nil
        message = nil
        problem = nil
        notice = nil
    }

    // This month's figures, spend by month and the receipts.

    func refresh() async {
        do {
            let me: Me = try await api.call("/me")
            let thisMonth: Budget = try await api.call("/budget")
            let byMonth: Months = try await api.call("/spend/monthly")
            let byKind: Kinds = try await api.call("/spend/by-kind")
            let list: Receipts = try await api.call("/receipts")
            let left: Usage = try await api.call("/usage")
            who = me.email ?? me.user
            budget = thisMonth
            months = byMonth.months
            kinds = byKind.kinds.filter { $0.month == thisMonth.month }
            receipts = list.receipts
            usage = left
        } catch {
            handle(error)
        }
    }

    func setBudget(_ amount: String) async {
        let rupees = amount.trimmingCharacters(in: .whitespaces)
        guard let value = Int(rupees), value > 0 else {
            problem = "Enter a whole amount in rupees, like 5000."
            return
        }
        do {
            budget = try await api.call("/budget", method: "PUT", json: ["monthly": String(value)])
            problem = nil
        } catch {
            handle(error)
        }
    }

    func removeBudget() async {
        do {
            budget = try await api.call("/budget", method: "DELETE")
        } catch {
            handle(error)
        }
    }

    // Deleting a receipt, and the receipts as a CSV file to share.

    func delete(_ receipt: Receipt) async {
        do {
            try await api.perform("/receipts/\(receipt.receiptId)", method: "DELETE")
            problem = nil
            message = "Deleted \(receipt.merchant), \(Money.text(receipt.total))."
            await refresh()
        } catch {
            handle(error)
        }
    }

    func receiptsFile() async -> URL? {
        do {
            let data = try await api.download("/receipts.csv")
            let file = FileManager.default.temporaryDirectory.appending(path: "spendlens-receipts.csv")
            try data.write(to: file, options: .atomic)
            return file
        } catch {
            handle(error)
            return nil
        }
    }

    /// Deletes the account with all its receipts, photos and budget, on the web too.
    func deleteAccount() async {
        do {
            let _: Deleted = try await api.call("/me", method: "DELETE")
            signOut()
            notice = "Your account and all its receipts were deleted."
        } catch {
            handle(error)
        }
    }

    // Adding a receipt: the photo goes up as a JPEG and comes back read and checked.
    func upload(image: UIImage) async {
        guard let jpeg = Photo.jpeg(image) else {
            problem = "That photo couldn't be read."
            return
        }
        busy = true
        problem = nil
        message = "Reading the receipt. This takes up to a minute..."
        defer { busy = false }
        do {
            let result = try await api.upload(jpeg: jpeg)
            let receipt = result.receipt
            message = result.status == "skipped"
                ? "Already saved: \(receipt.merchant), \(Money.text(receipt.total))."
                : "Saved: \(receipt.merchant), \(Money.text(receipt.total))."
            await refresh()
        } catch {
            message = nil
            handle(error)
        }
    }

    private func handle(_ error: Error) {
        if let error = error as? APIError, error == .signedOut {
            signOut()
            problem = error.message
        } else {
            problem = error.localizedDescription
        }
    }
}

enum Photo {
    /// A JPEG at most 2000 pixels on its long side, well under the server's 7.5 MB limit.
    /// iPhone photos are often HEIC, which the server doesn't take, so every photo goes up
    /// as a JPEG.
    static func jpeg(_ image: UIImage) -> Data? {
        let longest = max(image.size.width, image.size.height)
        guard longest > 0 else { return nil }
        let scale = min(1, 2000 / longest)
        let size = CGSize(width: image.size.width * scale, height: image.size.height * scale)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let resized = UIGraphicsImageRenderer(size: size, format: format).image { _ in
            image.draw(in: CGRect(origin: .zero, size: size))
        }
        return resized.jpegData(compressionQuality: 0.8)
    }
}
