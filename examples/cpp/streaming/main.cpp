#include <eon_ers/json.hpp>
#include <eon_ers/robotics.hpp>
#include <iostream>
using namespace eon::ers;
int main() {
  try {
    Client sdk;
    sdk.load_model(
        Kind::vision,
        "tests/models/registry/ers-vision-synthetic/0.1.0/weights.eon",
        "ff4d93723e592826dc54e8f8291fe39ee4a052a5b8403cc0617f7aa0ced1982e",
        true);
    std::array<double, 256> x{};
    auto v = sdk.analyze({Kind::video, x, 1, 100000});
    sdk.load_model(
        Kind::audio,
        "tests/models/registry/ers-audio-synthetic/0.1.0/weights.eon",
        "f3bcea263647cb00a3ba3b291d5e25180a4ef5ed6d96d54757b82357d86dbdf4",
        true);
    auto a = sdk.analyze({Kind::audio, x, 1, 100000});
    auto s = sdk.create_stream_session();
    s.submit(v);
    s.submit(a);
    while (auto e = s.next())
      std::cout << to_json(*e) << "\n";
    s.cancel();
    sdk.close();
  } catch (const ERSError &e) {
    std::cerr << e.code;
    return 1;
  }
}
