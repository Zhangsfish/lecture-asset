// Narrow ASC certificate transport. JWT/private key/raw responses stay private.
import CryptoKit
import Foundation

struct CertificateAPIError: Error { let code: String }
func check(_ value: Bool, _ code: String) throws {
    if !value { throw CertificateAPIError(code: code) }
}
func b64url(_ data: Data) -> String {
    data.base64EncodedString().replacingOccurrences(of: "+", with: "-")
        .replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
}
func jwt(_ key: P256.Signing.PrivateKey, _ keyID: String, _ issuer: String) throws -> String {
    let now = Int(Date().timeIntervalSince1970)
    let header = b64url(try JSONSerialization.data(withJSONObject: ["alg": "ES256", "kid": keyID, "typ": "JWT"]))
    let claims = b64url(try JSONSerialization.data(withJSONObject:
        ["iss": issuer, "iat": now, "exp": now + 300, "aud": "appstoreconnect-v1"]))
    let signing = header + "." + claims
    return signing + "." + b64url(try key.signature(for: Data(signing.utf8)).rawRepresentation)
}
func endpoint(_ action: String, _ input: [String: Any]) throws -> (String, String) {
    switch action {
    case "list":
        return ("GET", "https://api.appstoreconnect.apple.com/v1/certificates?filter%5BcertificateType%5D=DISTRIBUTION&limit=200")
    case "issue":
        guard let data = input["data"] as? [String: Any], data["type"] as? String == "certificates",
              let attributes = data["attributes"] as? [String: Any], Set(attributes.keys) == ["certificateType", "csrContent"],
              attributes["certificateType"] as? String == "DISTRIBUTION",
              let csr = attributes["csrContent"] as? String, csr.hasPrefix("-----BEGIN CERTIFICATE REQUEST-----\n"),
              csr.utf8.count <= 32768 else { throw CertificateAPIError(code: "ISSUE_PAYLOAD_REJECTED") }
        return ("POST", "https://api.appstoreconnect.apple.com/v1/certificates")
    case "read":
        guard let id = input["id"] as? String,
              id.range(of: #"^[A-Za-z0-9-]{1,128}$"#, options: .regularExpression) != nil else {
            throw CertificateAPIError(code: "CERTIFICATE_ID_REJECTED")
        }
        return ("GET", "https://api.appstoreconnect.apple.com/v1/certificates/" + id)
    default: throw CertificateAPIError(code: "ACTION_REJECTED")
    }
}
final class NoRedirect: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) { completionHandler(nil) }
}
final class ResultBox: @unchecked Sendable {
    var data: Data?
    var response: URLResponse?
    var error: Error?
}
func request(_ action: String, _ input: [String: Any], _ token: String) throws -> [String: Any] {
    let (method, url) = try endpoint(action, input)
    var req = URLRequest(url: URL(string: url)!)
    req.httpMethod = method
    req.timeoutInterval = 30
    req.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
    if method == "POST" {
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try JSONSerialization.data(withJSONObject: input)
    }
    let done = DispatchSemaphore(value: 0)
    let result = ResultBox()
    let session = URLSession(configuration: .ephemeral, delegate: NoRedirect(), delegateQueue: nil)
    defer { session.invalidateAndCancel() }
    session.dataTask(with: req) { data, response, error in
        result.data = data; result.response = response; result.error = error; done.signal()
    }.resume()
    guard done.wait(timeout: .now() + 35) == .success, result.error == nil,
          let response = result.response as? HTTPURLResponse else {
        return ["transport_error": "NETWORK_OR_TIMEOUT", "http_status": 0]
    }
    try check(response.url?.host == "api.appstoreconnect.apple.com", "RESPONSE_HOST_REJECTED")
    guard let bytes = result.data, bytes.count <= 1024 * 1024,
          let body = try JSONSerialization.jsonObject(with: bytes) as? [String: Any] else {
        throw CertificateAPIError(code: "RESPONSE_SHAPE")
    }
    // This result is written only to the mode0700 runner scratch directory.
    return ["http_status": response.statusCode, "body": body]
}
func selfTest() throws {
    try check(try endpoint("list", [:]).0 == "GET", "SELF_TEST_LIST")
    let payload: [String: Any] = ["data": ["type": "certificates", "attributes":
        ["certificateType": "DISTRIBUTION", "csrContent": "-----BEGIN CERTIFICATE REQUEST-----\nsynthetic\n"]]]
    try check(try endpoint("issue", payload).0 == "POST", "SELF_TEST_ISSUE")
    var rejected = 0
    for action in ["delete", "revoke", "upload"] {
        do { _ = try endpoint(action, [:]) } catch { rejected += 1 }
    }
    do { _ = try endpoint("read", ["id": "../other"]) } catch { rejected += 1 }
    do { _ = try endpoint("issue", ["data": ["type": "certificates", "attributes":
        ["certificateType": "DEVELOPMENT", "csrContent": "synthetic"]]]) } catch { rejected += 1 }
    try check(rejected == 5, "SELF_TEST_REJECTION")
    print("EBOOK_CERTIFICATE_API_SELF_TEST_PASS synthetic_only=true negative_cases=5")
}
do {
    let args = CommandLine.arguments
    if args.count == 2 && args[1] == "--self-test" { try selfTest(); exit(0) }
    try check(args.count == 5, "ARGUMENTS")
    let env = ProcessInfo.processInfo.environment
    guard let keyID = env["APP_STORE_CONNECT_KEY_ID"], let issuer = env["APP_STORE_CONNECT_ISSUER_ID"],
          keyID.range(of: #"^[A-Z0-9]{10}$"#, options: .regularExpression) != nil,
          UUID(uuidString: issuer) != nil else { throw CertificateAPIError(code: "API_CONFIGURATION") }
    let key = try P256.Signing.PrivateKey(pemRepresentation: String(contentsOfFile: args[1], encoding: .utf8))
    let input = try JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: args[3]))) as? [String: Any] ?? [:]
    let response = try request(args[2], input, jwt(key, keyID, issuer))
    try JSONSerialization.data(withJSONObject: response, options: [.sortedKeys])
        .write(to: URL(fileURLWithPath: args[4]), options: .atomic)
} catch let error as CertificateAPIError {
    print("EBOOK_CERTIFICATE_API_FAILED " + error.code); exit(2)
} catch {
    print("EBOOK_CERTIFICATE_API_FAILED PRIVATE_DETAIL_SUPPRESSED"); exit(2)
}
