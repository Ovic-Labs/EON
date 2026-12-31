#include <eon_ers/multimodal.hpp>
#include <iomanip>
#include <iostream>
using namespace eon::ers;
using namespace eon::ers::multimodal;
int main(int argc, char **argv) {
  if (argc == 1) {
    Session s;
    s.cancel();
    try {
      s.submit({});
      return 1;
    } catch (const RuntimeError &) {
    }
    Options bad;
    bad.frames = 0;
    try {
      Session invalid(bad);
      return 2;
    } catch (const ConfigurationError &) {
    }
    return analyze({}).status == "FAILED" ? 0 : 3;
  }
  if (argc != 6)
    return 4;
  Network vision(argv[1], argv[2], true), audio(argv[3], argv[4], true);
  Options o;
  o.strategy = argv[5];
  std::vector<Observation> rows;
  int k;
  double q;
  std::int64_t t;
  Session session(o);
  while (std::cin >> k >> q >> t) {
    std::array<double, 256> x{};
    for (auto &v : x)
      if (!(std::cin >> v))
        return 5;
    auto &net = k == 1 ? audio : vision;
    rows.push_back(
        {static_cast<Kind>(k), net.metadata(), net.predict(x, q, t)});
    session.submit(rows.back());
    if (!session.next())
      return 6;
  }
  auto e = analyze(rows, o);
  std::cout << std::setprecision(17) << "[\"" << e.status << "\",\""
            << e.category << "\",\"" << e.conflict << "\"";
  for (double w : e.weights)
    std::cout << "," << w;
  if (e.scores)
    for (double x : *e.scores)
      std::cout << "," << x;
  std::cout << "]";
}
