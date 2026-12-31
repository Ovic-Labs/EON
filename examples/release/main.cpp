#include <eon_ers/sdk.hpp>
#include <iostream>
using namespace eon::ers;
int main(int argc, char **argv) {
  if (argc != 2)
    return 2;
  try {
    Client sdk;
    const std::string root = argv[1];
    sdk.load_model(
        Kind::vision, root + "/ers-vision-synthetic/0.1.0/weights.eon",
        "ff4d93723e592826dc54e8f8291fe39ee4a052a5b8403cc0617f7aa0ced1982e",
        true);
    sdk.load_model(
        Kind::audio, root + "/ers-audio-synthetic/0.1.0/weights.eon",
        "f3bcea263647cb00a3ba3b291d5e25180a4ef5ed6d96d54757b82357d86dbdf4",
        true);
    // Generated normalized image and acoustic feature grids, never raw media.
    std::array<double, 256> x{}, y{};
    for (size_t i = 0; i < x.size(); ++i) {
      x[i] = (i % 16) / 16.;
      y[i] = (i / 16) / 16.;
    }
    try {
      sdk.analyze({Kind::vision, x, -1, 0});
      return 3;
    } catch (const InvalidInputError &) {
    }
    std::array rows = {sdk.analyze({Kind::vision, x, 1, 0}),
                       sdk.analyze({Kind::audio, y, 1, 0})};
    auto result = sdk.analyze_multimodal(rows);
    std::cout << version << " " << result.status << " " << result.category
              << "\n";
    auto queue = sdk.create_stream_session();
    queue.submit(rows[0]);
    if (!queue.next())
      return 4;
    queue.cancel();
    sdk.close();
    return result.status == "FAILED" ? 5 : 0;
  } catch (const ERSError &e) {
    std::cerr << e.code << "\n";
    return 1;
  }
}
