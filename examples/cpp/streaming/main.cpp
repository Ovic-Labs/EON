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
        "c0d2927b657ab9e50abeb9d774e4958afc67dae63dab9859e5ed65d91320e0be",
        true);
    std::array<double, 256> x{};
    auto v = sdk.analyze({Kind::video, x, 1, 100000});
    sdk.load_model(
        Kind::audio,
        "tests/models/registry/ers-audio-synthetic/0.1.0/weights.eon",
        "19134d33eff1c6ffdaa401047a6619cd9d4f0653484226f990d95f2de5e1479e",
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
