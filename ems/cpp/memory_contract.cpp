#include <eon_ems/memory.hpp>
#include <iomanip>
#include <iostream>
using namespace eon::ems::memory;
int main(int argc, char** argv) {
  try { Get{"bad"}.fields([](auto,auto){}); return 1; }
  catch(const std::invalid_argument&) {}
  if(argc==1) return 0;
  Get request{argv[1]};
  bool first=true;
  std::cout << '{';
  request.fields([&](auto name,const auto& value) {
    if(!first) std::cout << ',';
    std::cout << std::quoted(name) << ':' << std::quoted(value);
    first=false;
  });
  std::cout << "}\n";
}
