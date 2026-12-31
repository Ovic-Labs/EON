#include <eon_ers/ers.hpp>
#include <eon_ers/robotics.hpp>
int main(int argc, char **argv) {
  eon::ers::ERSConfig config;
  config.device = "cpu";
  eon::ers::ERS sdk(config);
  eon::ers::Client client;
  if (client.health_json().empty())
    return 2;
  if (argc != 2)
    return 3;
  client.load_model(
      eon::ers::Kind::vision, argv[1],
      "c0d2927b657ab9e50abeb9d774e4958afc67dae63dab9859e5ed65d91320e0be", true);
  std::array<double, 256> x{};
  auto row = client.analyze({eon::ers::Kind::vision, x, 1, 0});
  if (row.result.timestamp_us != 0)
    return 4;
  client.close();
  return sdk.state() == eon::ers::State::READY ? 0 : 1;
}
