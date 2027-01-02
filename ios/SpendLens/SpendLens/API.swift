import Foundation

/// The SpendLens server: the same one as the web app, so one account sees the same
/// receipts and budget on the web and on the iPhone.
enum Server {
    static let base = URL(string: "https://ca-spendlens-web.redriver-dc81d23f.centralindia.azurecontainerapps.io")!
}

struct APIError: LocalizedError, Equatable {
    let message: String
    var errorDescription: String? { message }

    static let signedOut = APIError(message: "Please sign in again.")
}

/// Calls to the SpendLens API. After signing in, every call sends the session token,
/// the same way the web page does.
@MainActor
final class API {
    var token: String?

    init(token: String?) {
        self.token = token
    }

    /// A JSON call, like GET /budget or POST /auth/email/start with {"email": ...}.
    func call<T: Decodable>(_ path: String, method: String = "GET", json: [String: String]? = nil) async throws -> T {
        var request = request(path, method: method)
        if let json {
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONEncoder().encode(json)
        }
        return try await send(request)
    }

    /// POST /receipts with one JPEG photo. Reading a receipt can take up to a minute.
    func upload(jpeg: Data) async throws -> UploadResult {
        var request = request("/receipts", method: "POST")
        let boundary = "SpendLens-\(UUID().uuidString)"
        request.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        var body = Data()
        body.append(Data("--\(boundary)\r\n".utf8))
        body.append(Data("Content-Disposition: form-data; name=\"file\"; filename=\"receipt.jpg\"\r\n".utf8))
        body.append(Data("Content-Type: image/jpeg\r\n\r\n".utf8))
        body.append(jpeg)
        body.append(Data("\r\n--\(boundary)--\r\n".utf8))
        request.httpBody = body
        request.timeoutInterval = 120
        return try await send(request)
    }

    /// A call with nothing to read in its answer, like DELETE /receipts/{id}.
    func perform(_ path: String, method: String) async throws {
        _ = try await data(for: request(path, method: method))
    }

    /// The answer as it comes, like the receipts CSV.
    func download(_ path: String) async throws -> Data {
        try await data(for: request(path, method: "GET"))
    }

    private func request(_ path: String, method: String) -> URLRequest {
        var request = URLRequest(url: Server.base.appending(path: path))
        request.httpMethod = method
        if let token {
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        }
        return request
    }

    private func send<T: Decodable>(_ request: URLRequest) async throws -> T {
        try JSONDecoder().decode(T.self, from: try await data(for: request))
    }

    private func data(for request: URLRequest) async throws -> Data {
        let (data, response) = try await URLSession.shared.data(for: request)
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(status) else {
            if status == 401 {
                throw APIError.signedOut
            }
            // The server explains what went wrong in "detail", like "the file is empty".
            let detail = (try? JSONDecoder().decode(Detail.self, from: data))?.detail
            throw APIError(message: detail ?? "Something went wrong (\(status)).")
        }
        return data
    }
}
