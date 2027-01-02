#include <algorithm>
#include <chrono>
#include <cstddef>
#include <eon_ers/network.hpp>
#include <iomanip>
#include <iostream>
using namespace eon::ers;

// Network validates the side in [12, 32]. Widen before multiplying.
static std::size_t feature_count(const Identity &meta) {
  const auto side = static_cast<std::size_t>(meta.side);
  return side * side;
}

int main(int argc, char **argv) {
  try {
    if (argc == 1) {
      try {
        Network unavailable("missing", "bad", true);
        return 1;
      } catch (const ModelUnavailableError &e) {
        return e.code == "ERS_005" ? 0 : 1;
      }
    }
    if (argc == 3) {
      Network model(argv[1], argv[2], true);
      std::vector<double> x(feature_count(model.metadata()), 0.);
      auto first = model.predict(x, 1.);
      std::fill(x.begin(), x.end(), .95);
      auto second = model.predict(x, 1.);
      if (first.probabilities.size() != 3 ||
          first.probabilities == second.probabilities)
        return 6;
      x.front() = -1;
      try {
        (void)model.predict(x, 1.);
        return 7;
      } catch (const InvalidInputError &e) {
        return e.code == "ERS_001" ? 0 : 8;
      }
    }
    if (argc != 4)
      return 2;
    using Clock = std::chrono::steady_clock;
    auto start = Clock::now();
    Network model(argv[1], argv[2], true);
    auto ms = [](auto t) {
      return std::chrono::duration<double, std::milli>(Clock::now() - t)
          .count();
    };
    auto load = ms(start);
    auto &meta = model.metadata();
    std::vector<double> x(feature_count(meta));
    double q;
    long long stamp;
    if (!(std::cin >> q >> stamp))
      return 3;
    for (auto &v : x)
      if (!(std::cin >> v))
        return 3;
    std::vector<double> times;
    int runs = std::stoi(argv[3]);
    if (runs < 1 || runs > 10000)
      return 4;
    auto r = model.predict(x, q, stamp);
    for (int i = 0; i < runs; i++) {
      auto t = Clock::now();
      r = model.predict(x, q, stamp);
      times.push_back(ms(t));
    }
    std::cout << std::setprecision(17) << "{\"model_id\":\"" << meta.model_id
              << "\",\"model_version\":\"" << meta.model_version
              << "\",\"modality\":\"" << meta.modality << "\",\"status\":\""
              << r.status << "\",\"label\":\"" << r.label_id.value_or("")
              << "\",\"quality\":" << r.input_quality
              << ",\"timestamp\":" << r.timestamp_us
              << ",\"entropy\":" << r.entropy.value_or(-1)
              << ",\"confidence\":" << r.confidence.value_or(-1)
              << ",\"load\":" << load;
    auto dump = [](const auto &arr) {
      bool comma = false;
      std::cout << "[";
      for (auto v : arr) {
        if (comma)
          std::cout << ",";
        std::cout << v;
        comma = true;
      }
      std::cout << "]";
    };
    std::cout << ",\"probabilities\":";
    dump(r.probabilities);
    std::cout << ",\"times\":";
    dump(times);
    std::cout << "}\n";
  } catch (const ERSError &e) {
    std::cerr << e.code;
    return 5;
  }
}
