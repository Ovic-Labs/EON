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
