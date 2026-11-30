// Exact eBOOK build readback and explicit delivery to the existing owner group.
import CryptoKit
import Foundation

struct PublicAPIError: Error { let code: String }

func require(_ condition: Bool, _ code: String) throws {
    if !condition { throw PublicAPIError(code: code) }
}

func base64URL(_ data: Data) -> String {
    data.base64EncodedString().replacingOccurrences(of: "+", with: "-")
        .replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
}

func bearer(_ key: P256.Signing.PrivateKey, _ keyID: String, _ issuer: String) throws -> String {
    let now = Int(Date().timeIntervalSince1970)
    let header: [String: Any] = ["alg": "ES256", "kid": keyID, "typ": "JWT"]
    let claims: [String: Any] = ["iss": issuer, "iat": now, "exp": now + 600, "aud": "appstoreconnect-v1"]
    let text = base64URL(try JSONSerialization.data(withJSONObject: header)) + "." +
        base64URL(try JSONSerialization.data(withJSONObject: claims))
    return text + "." + base64URL(try key.signature(for: Data(text.utf8)).rawRepresentation)
}

func send(_ request: URLRequest, expecting status: Int) throws -> Data? {
    let semaphore = DispatchSemaphore(value: 0)
    var responseData: Data?
    var response: URLResponse?
    var requestError: Error?
    URLSession.shared.dataTask(with: request) { data, result, error in
        responseData = data; response = result; requestError = error; semaphore.signal()
    }.resume()
    guard semaphore.wait(timeout: .now() + 35) == .success, requestError == nil,
          let http = response as? HTTPURLResponse else { throw PublicAPIError(code: "NETWORK_OR_TIMEOUT") }
    guard http.statusCode == status else { throw PublicAPIError(code: "HTTP_" + String(http.statusCode)) }
    return responseData
}

func get(_ path: String, _ queries: [URLQueryItem], _ token: String) throws -> [String: Any] {
    var url = URLComponents(string: "https://api.appstoreconnect.apple.com/v1/" + path)!
    url.queryItems = queries
    var request = URLRequest(url: url.url!)
    request.timeoutInterval = 30
    request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
    guard let data = try send(request, expecting: 200),
          let json = try JSONSerialization.jsonObject(with: data) as? [String: Any] else {
        throw PublicAPIError(code: "RESPONSE_SHAPE")
    }
    return json
}

func existingOwnerGroup(_ response: [String: Any], _ groupID: String) throws {
    let groups = (response["data"] as? [[String: Any]] ?? []).filter { $0["id"] as? String == groupID }
    let settings = groups.first?["attributes"] as? [String: Any]
    try require(groups.count == 1 && groups.first?["type"] as? String == "betaGroups"
        && settings?["name"] as? String == "Owner iPhone"
        && settings?["isInternalGroup"] as? Bool == true
        && settings?["hasAccessToAllBuilds"] as? Bool == false
        && settings?["publicLinkEnabled"] as? Bool != true, "OWNER_GROUP_NOT_VERIFIED")
}

func ownerGroupContainsBuild(_ response: [String: Any], _ buildID: String) throws -> Bool {
    guard let links = response["data"] as? [[String: Any]],
          links.allSatisfy({ $0["type"] as? String == "builds" && $0["id"] as? String != nil }) else {
        throw PublicAPIError(code: "OWNER_GROUP_BUILD_LINKS_UNCONFIRMED")
    }
    if links.contains(where: { $0["id"] as? String == buildID }) { return true }
    try require((response["links"] as? [String: Any])?["next"] as? String == nil, "OWNER_GROUP_BUILD_LINKS_INCOMPLETE")
    return false
}

func deliverToOwner(_ buildID: String, _ appID: String, _ groupID: String, token: () throws -> String) throws {
    try require(UUID(uuidString: buildID) != nil && UUID(uuidString: groupID) != nil, "OWNER_DELIVERY_RESOURCE_ID")
    let page = [URLQueryItem(name: "limit", value: "200")]
    try existingOwnerGroup(get("apps/" + appID + "/betaGroups", page, token()), groupID)
    let path = "betaGroups/" + groupID + "/relationships/builds"
    let linked = try ownerGroupContainsBuild(get(path, page, token()), buildID)
    let stateQuery = [URLQueryItem(name: "filter[build]", value: buildID),
                      URLQueryItem(name: "fields[buildBetaDetails]", value: "internalBuildState"),
                      URLQueryItem(name: "limit", value: "2")]
    func internalState() throws -> String {
        let result = try get("buildBetaDetails", stateQuery, token())
        guard let details = result["data"] as? [[String: Any]], details.count == 1,
              let attr = details.first?["attributes"] as? [String: Any],
              let state = attr["internalBuildState"] as? String else {
            throw PublicAPIError(code: "OWNER_BUILD_STATE_UNCONFIRMED")
        }
        return state
    }
    let before = try internalState()
    try require(["READY_FOR_BETA_TESTING", "IN_BETA_TESTING"].contains(before), "OWNER_BUILD_NOT_READY")
    if !linked {
        var request = URLRequest(url: URL(string: "https://api.appstoreconnect.apple.com/v1/" + path)!)
        request.httpMethod = "POST"
        request.timeoutInterval = 30
        request.setValue("Bearer " + (try token()), forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONSerialization.data(withJSONObject: ["data": [["type": "builds", "id": buildID]]])
        do { _ = try send(request, expecting: 204) }
        catch let error as PublicAPIError where ["HTTP_409", "NETWORK_OR_TIMEOUT"].contains(error.code) {
            guard try ownerGroupContainsBuild(get(path, page, token()), buildID) else { throw error }
        }
    }
    for attempt in 0..<12 {
        if try ownerGroupContainsBuild(get(path, page, token()), buildID),
           try internalState() == "IN_BETA_TESTING" { return }
        if attempt < 11 { Thread.sleep(forTimeInterval: 10) }
    }
    throw PublicAPIError(code: "OWNER_INSTALLABILITY_NOT_VERIFIED")
}

func publicBuildContract(_ response: [String: Any], _ buildNumber: String) throws -> Bool {
    guard let builds = response["data"] as? [[String: Any]], builds.count <= 1 else {
        throw PublicAPIError(code: "EXACT_BUILD_NOT_UNIQUE")
    }
    guard let build = builds.first else { return false }
    guard let attributes = build["attributes"] as? [String: Any] else {
        throw PublicAPIError(code: "BUILD_ATTRIBUTES_MISSING")
    }
    try require(attributes["version"] as? String == buildNumber, "BUILD_NUMBER_MISMATCH")
    let state = attributes["processingState"] as? String ?? "UNCONFIRMED"
    let audience = attributes["buildAudienceType"] as? String ?? "UNCONFIRMED"
    try require(!["FAILED", "INVALID"].contains(state), "PROCESSING_REJECTED")
    try require(audience != "INTERNAL_ONLY", "INTERNAL_ONLY_NOT_PUBLIC")
    if state != "VALID" || audience != "APP_STORE_ELIGIBLE" { return false }
    let relationships = build["relationships"] as? [String: Any]
    let preRelease = relationships?["preReleaseVersion"] as? [String: Any]
    let versionID = (preRelease?["data"] as? [String: Any])?["id"] as? String
    let included = response["included"] as? [[String: Any]] ?? []
    let versions = included.filter { $0["type"] as? String == "preReleaseVersions" && $0["id"] as? String == versionID }
    try require(versionID != nil && versions.count == 1, "MARKETING_VERSION_RELATIONSHIP_MISSING")
    let version = versions.first?["attributes"] as? [String: Any]
    try require(version?["version"] as? String == "1.0" && version?["platform"] as? String == "IOS",
                "MARKETING_VERSION_OR_PLATFORM_MISMATCH")
    try require(attributes["expired"] as? Bool == false, "BUILD_EXPIRED_OR_UNCONFIRMED")
    try require(attributes["minOsVersion"] as? String == "17.0", "MIN_OS_MISMATCH")
    try require(attributes["usesNonExemptEncryption"] as? Bool == false, "ENCRYPTION_UNCONFIRMED")
    return true
}

func selfTest() throws {
    let attributes: [String: Any] = ["version": "1.1", "processingState": "VALID",
        "buildAudienceType": "APP_STORE_ELIGIBLE", "expired": false,
        "minOsVersion": "17.0", "usesNonExemptEncryption": false]
    let relation: [String: Any] = ["preReleaseVersion": ["data": ["id": "synthetic-version"]]]
    let version: [String: Any] = ["type": "preReleaseVersions", "id": "synthetic-version",
        "attributes": ["version": "1.0", "platform": "IOS"]]
    func envelope(_ a: [String: Any], _ v: [String: Any]) -> [String: Any] {
        ["data": [["attributes": a, "relationships": relation]], "included": [v]]
    }
    let valid = try publicBuildContract(envelope(attributes, version), "1.1")
    let absent = try publicBuildContract(["data": [[String: Any]]()], "1.1")
    try require(valid, "SELF_TEST_VALID_REJECTED")
    try require(!absent, "SELF_TEST_ABSENT_ACCEPTED")
    var rejected = 0
    for (key, value) in [("buildAudienceType", "INTERNAL_ONLY" as Any),
                         ("version", "2.1" as Any), ("expired", true as Any),
                         ("minOsVersion", "18.0" as Any), ("usesNonExemptEncryption", true as Any),
                         ("processingState", "INVALID" as Any)] {
        var invalid = attributes; invalid[key] = value
        do { _ = try publicBuildContract(envelope(invalid, version), "1.1") }
        catch { rejected += 1 }
    }
    var wrongVersion = version; wrongVersion["attributes"] = ["version": "0.1.0", "platform": "IOS"]
    do { _ = try publicBuildContract(envelope(attributes, wrongVersion), "1.1") }
    catch { rejected += 1 }
    do { _ = try publicBuildContract(["data": [["attributes": attributes]]], "1.1") }
    catch { rejected += 1 }
    try require(rejected == 8, "SELF_TEST_INVALID_ACCEPTED")
    var groupSettings: [String: Any] = ["name": "Owner iPhone", "isInternalGroup": true,
        "hasAccessToAllBuilds": false, "publicLinkEnabled": false]
    func groupEnvelope() -> [String: Any] {
        ["data": [["type": "betaGroups", "id": "synthetic-owner", "attributes": groupSettings]]]
    }
    try existingOwnerGroup(groupEnvelope(), "synthetic-owner")
    groupSettings["isInternalGroup"] = false
    do {
        try existingOwnerGroup(groupEnvelope(), "synthetic-owner")
        throw PublicAPIError(code: "SELF_TEST_EXTERNAL_GROUP_ACCEPTED")
    } catch let error as PublicAPIError where error.code == "OWNER_GROUP_NOT_VERIFIED" { }
    let linkage = ["data": [["type": "builds", "id": "synthetic-build"]]]
    let linked = try ownerGroupContainsBuild(linkage, "synthetic-build")
    let wrongLink = try ownerGroupContainsBuild(linkage, "other-build")
    try require(linked && !wrongLink, "SELF_TEST_BUILD_LINK_MISMATCH")
    print("EBOOK_PUBLIC_STATUS_SELF_TEST_PASS negative_cases=8 synthetic_only=true owner_group_contract=true")
}

let args = CommandLine.arguments
do {
    if args.count == 2 && args[1] == "--self-test" { try selfTest(); exit(0) }
    guard args.count == 4, ["preflight", "once", "poll", "owner-poll"].contains(args[3]),
          args[2].range(of: #"^[1-9][0-9]*\.[1-9][0-9]*$"#, options: .regularExpression) != nil,
          let keyID = ProcessInfo.processInfo.environment["APP_STORE_CONNECT_KEY_ID"],
          let issuer = ProcessInfo.processInfo.environment["APP_STORE_CONNECT_ISSUER_ID"] else {
        throw PublicAPIError(code: "CONFIGURATION")
    }
    let key = try P256.Signing.PrivateKey(pemRepresentation: String(contentsOfFile: args[1], encoding: .utf8))
    let apps = try get("apps", [URLQueryItem(name: "filter[bundleId]", value: "com.zhangsfish.ebook"),
                               URLQueryItem(name: "limit", value: "2")], try bearer(key, keyID, issuer))
    guard let items = apps["data"] as? [[String: Any]], items.count == 1,
          let appID = items[0]["id"] as? String else { throw PublicAPIError(code: "APP_NOT_UNIQUE") }
    let ownerDelivery = args[3] == "owner-poll"
    let attempts = ["poll", "owner-poll"].contains(args[3]) ? 40 : 1
    for attempt in 0..<attempts {
        let response = try get("builds", [URLQueryItem(name: "filter[app]", value: appID),
            URLQueryItem(name: "filter[version]", value: args[2]),
            URLQueryItem(name: "fields[builds]", value: "version,processingState,buildAudienceType,expired,minOsVersion,usesNonExemptEncryption,preReleaseVersion"),
            URLQueryItem(name: "include", value: "preReleaseVersion"),
            URLQueryItem(name: "fields[preReleaseVersions]", value: "version,platform"),
            URLQueryItem(name: "limit", value: "2")], try bearer(key, keyID, issuer))
        if args[3] == "preflight" {
            try require((response["data"] as? [[String: Any]])?.isEmpty == true, "BUILD_ALREADY_EXISTS_NO_UPLOAD")
            print("EBOOK_PUBLIC_BUILD_UNUSED build=" + args[2]); exit(0)
        }
        if try publicBuildContract(response, args[2]) {
            print("EBOOK_PUBLIC_ASC_VALID_APP_STORE_ELIGIBLE version=1.0 build=" + args[2]
                + " queryDate=" + ISO8601DateFormatter().string(from: Date())
                + " appReview=NOT_SUBMITTED_BY_THIS_WORKFLOW")
            if ownerDelivery {
                guard let build = (response["data"] as? [[String: Any]])?.first,
                      let buildID = build["id"] as? String,
                      let groupID = ProcessInfo.processInfo.environment["EBOOK_OWNER_GROUP_ID"] else {
                    throw PublicAPIError(code: "OWNER_DELIVERY_CONFIGURATION")
                }
                try deliverToOwner(buildID, appID, groupID, token: { try bearer(key, keyID, issuer) })
                print("EBOOK_OWNER_TESTFLIGHT_AVAILABLE version=1.0 build=" + args[2]
                    + " group_association=verified internal_state=IN_BETA_TESTING queryDate="
                    + ISO8601DateFormatter().string(from: Date()))
            }
            exit(0)
        }
        if attempt + 1 < attempts { Thread.sleep(forTimeInterval: 30) }
    }
    print("EBOOK_PUBLIC_ASC_PENDING_OR_NOT_VISIBLE build=" + args[2]); exit(3)
} catch let error as PublicAPIError {
    print("EBOOK_PUBLIC_ASC_UNCONFIRMED " + error.code); exit(2)
} catch {
    print("EBOOK_PUBLIC_ASC_UNCONFIRMED PRIVATE_DETAIL_SUPPRESSED"); exit(2)
}
