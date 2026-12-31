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

    robotics::Adapter worker;
    worker.submit(v);
    if (auto r = worker.poll())
      std::cout << r->capture_us << " " << r->estimate.status;
    worker.cancel();
    sdk.close();
  } catch (const ERSError &e) {
    std::cerr << e.code;
    return 1;
  }
}
