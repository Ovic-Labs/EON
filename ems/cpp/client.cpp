#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "eon_ems/client.hpp"
#include <array>
#include <memory>
#include <windows.h>
#include <winhttp.h>

namespace eon::ems::http {
namespace {
using Handle = std::unique_ptr<void, decltype(&WinHttpCloseHandle)>;
void check(bool ok) {
  if (!ok)
    throw Error(GetLastError() == ERROR_WINHTTP_TIMEOUT
                    ? "EMS_REQUEST_TIMEOUT"
                    : "EMS_SERVICE_UNAVAILABLE");
}
bool id(const std::string &s) {
  return s.size() == 32 &&
         s.find_first_not_of("0123456789abcdef") == std::string::npos;
}
} // namespace
Client::Client(Config cfg) : config(std::move(cfg)) {
  const auto &k = config.token;
  if (config.port <= 0 || config.port > 65535 || config.timeout_ms < 1 ||
      config.timeout_ms > 60000 || k.size() < 32 || k.size() > 128 ||
      k.find_first_not_of(
          "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-") !=
          std::string::npos)
    throw Error("EMS_CONFIGURATION_ERROR");
}
Reply Client::call(Op op, const Json &args) const {
  const auto i = static_cast<size_t>(op);
  if (i >= names.size() || !args.is_object() || (gets[i] && !args.empty()))
    throw Error("EMS_INVALID_REQUEST");
  std::string body;
  try {
    if (!gets[i])
      body = args.dump();
  } catch (const Json::exception &) {
    throw Error("EMS_INVALID_REQUEST");
  }
  if (body.size() > (op == Op::create_memory ? 6291456 : 32768))
    throw Error("EMS_REQUEST_TOO_LARGE");
  Handle session(WinHttpOpen(L"EonEMS/0.1", WINHTTP_ACCESS_TYPE_NO_PROXY,
                             WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0),
                 WinHttpCloseHandle);
  const auto t = config.timeout_ms;
  check(session && WinHttpSetTimeouts(session.get(), t, t, t, t));
  Handle conn(WinHttpConnect(session.get(), L"127.0.0.1",
                             static_cast<INTERNET_PORT>(config.port), 0),
              WinHttpCloseHandle);
  check(bool(conn));
  auto path = L"/api/v1/ems/" + std::wstring(names[i].begin(), names[i].end());
  Handle req(WinHttpOpenRequest(conn.get(), gets[i] ? L"GET" : L"POST",
                                path.c_str(), nullptr, WINHTTP_NO_REFERER,
                                WINHTTP_DEFAULT_ACCEPT_TYPES,
                                config.tls ? WINHTTP_FLAG_SECURE : 0),
             WinHttpCloseHandle);
  DWORD disable = WINHTTP_DISABLE_REDIRECTS | WINHTTP_DISABLE_COOKIES;
  check(req && WinHttpSetOption(req.get(), WINHTTP_OPTION_DISABLE_FEATURE,
                                &disable, sizeof(disable)));
  std::wstring headers = L"Content-Type: application/json\r\nX-EMS-Schema: "
                         L"1.0.0\r\nAuthorization: Bearer ";
  headers.append(config.token.begin(), config.token.end());
  headers += L"\r\n";
  auto size = static_cast<DWORD>(body.size());
  check(WinHttpSendRequest(req.get(), headers.c_str(), -1,
                           size ? body.data() : nullptr, size, size, 0) &&
        WinHttpReceiveResponse(req.get(), nullptr));
  DWORD status = 0, len = sizeof(status);
  check(WinHttpQueryHeaders(
      req.get(), WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
      WINHTTP_HEADER_NAME_BY_INDEX, &status, &len, WINHTTP_NO_HEADER_INDEX));
  std::array<char, 16384> buf;
  std::string bytes;
  DWORD n;
  do {
    check(WinHttpReadData(req.get(), buf.data(), buf.size(), &n));
    if (bytes.size() + n > 16777216)
      throw Error("EMS_INVALID_RESPONSE");
    bytes.append(buf.data(), n);
  } while (n);
  try {
    auto r = Json::parse(bytes);
    auto key = r.at("request_id").get<std::string>();
    if (!id(key) || r.at("schema_version") != "1.0.0" ||
        r.at("success") != (status == 200))
      throw Error("EMS_INVALID_RESPONSE");
    if (status != 200) {
      auto code = r.at("error").get<std::string>();
      if (!code.starts_with("EMS_") || code.size() > 80 ||
          code.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ_0123456789") !=
              std::string::npos)
        throw Error("EMS_INVALID_RESPONSE");
      throw Error(code, status, key);
    }
    if (!r.at("data").is_object() || !r.at("error").is_null())
      throw Error("EMS_INVALID_RESPONSE");
    return {key, r.at("timestamp").get<std::string>(),
            r.at("elapsed_ms").get<double>(), std::move(r.at("data"))};
  } catch (const Json::exception &) {
    throw Error("EMS_INVALID_RESPONSE");
  }
}
Memory Client::get_memory(const std::string &key) const {
  if (!id(key))
    throw Error("EMS_INVALID_REQUEST");
  auto x = call(Op::get_memory, {{"memory_id", key}}).data;
  try {
    if (x.at("memory_id") != key || x.at("memory_schema_version") != "1.0.0" ||
        !x.at("evidence").is_object())
      throw Error("EMS_INVALID_RESPONSE");
    return {key,
            x.at("source_event_id"),
            x.at("observation_category"),
            x.at("memory_status"),
            x.at("version"),
            std::move(x)};
  } catch (const Json::exception &) {
    throw Error("EMS_INVALID_RESPONSE");
  }
}
Reply Client::list(const Query &q) const {
  if (q.limit < 1 || q.limit > 100)
    throw Error("EMS_INVALID_REQUEST");
  Json p = {{"limit", q.limit}};
  if (q.cursor)
    p["cursor"] = *q.cursor;
  return call(Op::list_memories, p);
}
} // namespace eon::ems::http
