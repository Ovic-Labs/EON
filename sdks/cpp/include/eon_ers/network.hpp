#pragma once
#include "ers.hpp"
#include <cmath>
#include <cstdint>
#include <fstream>
#include <optional>
#include <span>
#include <sstream>
#include <vector>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>

#include <bcrypt.h>
#else
#include <openssl/sha.h>
#endif
namespace eon::ers {
namespace detail {
inline std::string digest(std::string &bytes) {
  std::array<unsigned char, 32> hash{};
#ifdef _WIN32
  BCRYPT_ALG_HANDLE provider{};
  if (BCryptOpenAlgorithmProvider(&provider, BCRYPT_SHA256_ALGORITHM, nullptr,
                                  0) != 0)
    throw ModelUnavailableError("SHA-256 unavailable");
  BCRYPT_HASH_HANDLE h{};
  auto status = BCryptCreateHash(provider, &h, nullptr, 0, nullptr, 0, 0);
  if (status == 0) {
    status = BCryptHashData(h, reinterpret_cast<PUCHAR>(bytes.data()),
                            static_cast<ULONG>(bytes.size()), 0);
    if (status == 0)
      status = BCryptFinishHash(h, hash.data(), 32, 0);
    BCryptDestroyHash(h);
  }
  BCryptCloseAlgorithmProvider(provider, 0);
  if (status != 0)
    throw ModelUnavailableError("SHA-256 failed");
#else
  if (!SHA256(reinterpret_cast<const unsigned char *>(bytes.data()),
              bytes.size(), hash.data()))
    throw ModelUnavailableError("SHA-256 failed");
#endif
  std::string result;
  for (auto v : hash) {
    result += "0123456789abcdef"[v / 16];
    result += "0123456789abcdef"[v % 16];
  }
  return result;
}
} // namespace detail
struct Classification {
  std::string status;
  std::optional<std::string> label_id;
  std::optional<double> confidence, entropy;
  std::vector<double> probabilities;
  double input_quality;
  std::int64_t timestamp_us;
};
struct Identity {
  std::string modality, model_id, model_version, scope, sha256;
  std::vector<std::string> labels;
  int side{};
};
class Network {
  Identity info_;
  std::vector<double> data_;
  double temperature{}, minimum{}, margin{}, radius{}, quality{};
  static void require(bool ok) {
    if (!ok)
      throw ModelUnavailableError("Invalid or untrusted EON3 model");
  }

public:
  explicit Network(const std::string &path, const std::string &pin,
                   bool experimental = false) {
    require(experimental);
    std::ifstream f(path, std::ios::binary | std::ios::ate);
    auto n = f.tellg();
    require(n > 0 && n <= 2000000);
    std::string blob(static_cast<size_t>(n), '\0');
    f.seekg(0);
    require(bool(f.read(blob.data(), n)));
    require(detail::digest(blob) == pin);
    info_.sha256 = pin;
    std::istringstream in(blob);
    in.imbue(std::locale::classic());
    std::string magic;
    int k = 0;
    in >> magic >> info_.modality >> info_.model_id >> info_.model_version >>
        info_.scope >> info_.side >> k;
    auto id = [](const auto &s) {
      return !s.empty() && s.size() <= 128 && detail::valid_name(s, false);
    };
    require(in && magic == "EON3" && id(info_.model_id) &&
            (info_.modality == "vision" || info_.modality == "audio") &&
            (info_.scope == "synthetic" || info_.scope == "research") &&
            info_.side >= 12 && info_.side <= 32 && k >= 2 && k <= 32);
    auto &v = info_.model_version;
    require(v.size() <= 32 && v.front() != '.' && v.back() != '.' &&
            v.find("..") == std::string::npos &&
            v.find_first_not_of("0123456789.") == std::string::npos &&
            std::count(v.begin(), v.end(), '.') == 2);
    for (int i = 0; i < k; i++) {
      std::string label;
      in >> label;
      require(id(label) && std::find(info_.labels.begin(), info_.labels.end(),
                                     label) == info_.labels.end());
      info_.labels.push_back(label);
    }
    in >> temperature >> minimum >> margin >> radius >> quality;
    require(in && temperature >= .25 && temperature <= 8);
    for (double x : {minimum, margin, radius, quality})
      require(x >= 0 && x <= 1);
    data_.resize(info_.side * info_.side * (k + 32) + 32 + 32 * 16 + 16 +
                 17 * k);
    for (auto &x : data_)
      require((in >> x) && std::abs(x) <= 100);
    std::string tail;
    require(!(in >> tail));
  }
  const Identity &metadata() const noexcept { return info_; }
  Classification predict(std::span<const double> features, double q,
                         std::int64_t stamp = 0) const {
    if (features.size() != static_cast<size_t>(info_.side * info_.side) ||
        !(q >= 0 && q <= 1) || stamp < 0 || stamp > 9007199254740991LL ||
        !std::all_of(features.begin(), features.end(),
                     [](double x) { return x >= 0 && x <= 1; }))
      throw InvalidInputError("Check tensor, quality and timestamp");
    if (q < quality || q == 0)
      return {"insufficient_evidence", {}, {}, {}, {}, q, stamp};
    auto p = data_.begin();
    double dist = 1e9;
    for (size_t j = 0; j < info_.labels.size(); ++j) {
      double sum = 0;
      for (double x : features) {
        double delta = x - *p++;
        sum += delta * delta;
      }
      dist = std::min(dist, std::sqrt(sum / features.size()));
    }
    auto layer = [&](std::span<const double> x, size_t count, bool relu) {
      std::vector<double> y(count);
      for (double a : x)
        for (auto &b : y)
          b += a * (*p++);
      for (auto &b : y) {
        b += *p++;
        if (relu)
          b = std::max(0., b);
      }
      return y;
    };
    auto a = layer(features, 32, true);
    auto b = layer(a, 16, true);
    auto probs = layer(b, info_.labels.size(), false);
    auto top = std::max_element(probs.begin(), probs.end());
    double max = *top, total = 0, entropy = 0, second = 0;
    for (auto &v : probs) {
      v = std::exp((v - max) / temperature);
      total += v;
    }
    for (auto &v : probs) {
      v /= total;
      if (v > 0)
        entropy -= v * std::log(v);
      if (&v != &*top)
        second = std::max(second, v);
    }
    std::string state = dist > radius            ? "unknown"
                        : *top - second < margin ? "ambiguous"
                        : *top < minimum         ? "unknown"
                                                 : "accepted";
    std::optional<std::string> label;
    if (state == "accepted")
      label = info_.labels[top - probs.begin()];
    double normalized = std::clamp(entropy / std::log(probs.size()), 0., 1.);
    return {state, label, *top, normalized, std::move(probs), q, stamp};
  }
};
} // namespace eon::ers
