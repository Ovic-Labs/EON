#include <eon_ers/json.hpp>
#include <eon_ers/robotics.hpp>
#include <iostream>
using namespace eon::ers;
int main() {
  try {
    Client sdk;

    std::cout << sdk.health_json();
    sdk.close();
  } catch (const ERSError &e) {
    std::cerr << e.code;
    return 1;
  }
}
