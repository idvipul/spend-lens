import Foundation

// What the API sends back. Amounts come as text, like "4150.00", so no paisa is lost.

struct Detail: Decodable {
    let detail: String
}

struct Sent: Decodable {}

struct Deleted: Decodable {
    let deleted: Int
}

struct Session: Decodable {
    let token: String
    let user: String
}

struct Me: Decodable {
    let user: String
    let email: String?
}

struct Budget: Decodable {
    let month: String
    let spent: String
    let monthly: String?
    let left: String?
    let overBy: String?
    let percent: Int?
    let state: String?

    enum CodingKeys: String, CodingKey {
        case month, spent, monthly, left, percent, state
        case overBy = "over_by"
    }
}

struct Month: Decodable, Identifiable {
    let month: String
    let orders: Int
    let total: String
    let fees: String

    var id: String { month }
}

struct Months: Decodable {
    let months: [Month]
}


/// One kind of spend in one month, like "Grocery apps, January 2027".
struct Kind: Decodable, Identifiable {
    let month: String
    let kind: String
    let orders: Int
    let total: String

    var id: String { month + kind }
    var name: String { Kinds.name(of: kind) }
}

struct Kinds: Decodable {
    let kinds: [Kind]

    /// The same names as on the web.
    static func name(of kind: String) -> String {
        switch kind {
        case "grocery_app": "Grocery apps"
        case "food_delivery": "Food delivery"
        case "online_shopping": "Online shopping"
        case "store": "Shops"
        case "bill": "Bills"
        case "subscription": "Subscriptions"
        case "restaurant": "Eating out"
        case "other": "Other"
        default: kind
        }
    }
}

struct Receipt: Decodable, Identifiable {
    let receiptId: String
    let merchant: String
    let channel: String
    let date: String
    let total: String

    var id: String { receiptId }
    var kindName: String { Kinds.name(of: channel) }

    enum CodingKeys: String, CodingKey {
        case merchant, channel, date, total
        case receiptId = "receipt_id"
    }
}

struct Receipts: Decodable {
    let receipts: [Receipt]
}

struct Usage: Decodable {
    let used: Int
    let limit: Int
    let left: Int
}

struct UploadResult: Decodable {
    let status: String
    let receipt: Receipt
}

@MainActor
enum Money {
    static let formatter: NumberFormatter = {
        let formatter = NumberFormatter()
        formatter.numberStyle = .currency
        formatter.currencyCode = "INR"
        formatter.locale = Locale(identifier: "en_IN")
        return formatter
    }()

    /// "4150.00" -> "₹4,150.00"
    static func text(_ value: String?) -> String {
        guard let value, let number = Decimal(string: value) else { return "-" }
        return formatter.string(from: number as NSDecimalNumber) ?? value
    }
}

@MainActor
enum Dates {
    /// "2027-01" -> "January 2027"
    static func monthName(_ month: String) -> String {
        let parser = DateFormatter()
        parser.locale = Locale(identifier: "en_US_POSIX")
        parser.dateFormat = "yyyy-MM"
        guard let date = parser.date(from: month) else { return month }
        return date.formatted(.dateTime.month(.wide).year())
    }
}
