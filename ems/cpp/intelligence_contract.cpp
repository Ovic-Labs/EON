#include <eon_ems/intelligence.hpp>
#include <iostream>
#include <iomanip>
#include <type_traits>
using namespace eon::ems::intelligence;
int main(){
  try { rank(101);return 1; } catch(const std::invalid_argument&) {}
  if (wire(Operation::history)!="history") return 2;
  std::cout << '{';
  bool first=true;
  rank(2).fields([&](const char* key,const auto& value){
    if(!first) std::cout << ',';
    first=false;
    std::cout << std::quoted(key) << ':';
    if constexpr (std::is_same_v<std::decay_t<decltype(value)>,std::string>) std::cout<<std::quoted(value);
    else {
      std::cout << '{';
      bool begin=true;
      for(const auto& [k,v]:value) {
        if(!begin) std::cout << ',';
        begin=false;
        std::cout << std::quoted(k) << ':' << std::get<int>(v);
      }
      std::cout << '}';
    }
  });
  std::cout << "}\n";
}
