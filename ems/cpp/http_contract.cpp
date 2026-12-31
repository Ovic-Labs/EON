#include "eon_ems/client.hpp"
using namespace eon::ems::http;
int main() {
  try {
    Client bad({0, {}});
    return 1;
  } catch (const Error &e) {
    if (std::string(e.what()) != "EMS_CONFIGURATION_ERROR")
      return 2;
  }
  if (names.at(static_cast<size_t>(Op::get_memory)) != "get_memory")
    return 3;
  return 0;
}
