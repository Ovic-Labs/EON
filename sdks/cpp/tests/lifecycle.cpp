#include <eon_ers/ers.hpp>
#include <type_traits>
using namespace eon::ers;
static_assert(!std::is_copy_constructible_v<ERS>);
static_assert(std::is_nothrow_destructible_v<ERS>);
int main() {
  ERSConfig config;
  config.thread_count = 0;
  try {
    ERS invalid(config);
    return 1;
  } catch (const ConfigurationError &e) {
    if (e.code != "ERS_002")
      return 2;
  }
  config.thread_count = 4;
  for (int i = 0; i < 1000; ++i) {
    ERS runtime(config, false);
    if (runtime.state() != State::UNINITIALIZED ||
        runtime.config().thread_count != 4)
      return 3;
    runtime.initialize();
    if (runtime.state() != State::READY)
      return 4;
    try {
      runtime.recognize("secret");
      return 5;
    } catch (const UnsupportedOperationError &e) {
      if (e.code != "ERS_006")
        return 6;
    }
    if (i % 2 == 0)
      continue;
    runtime.close();
    runtime.close();
    if (runtime.state() != State::STOPPED)
      return 7;
    try {
      runtime.initialize();
      return 8;
    } catch (const RuntimeError &e) {
      if (e.code != "ERS_007")
        return 9;
    }
  }
  return 0;
}
