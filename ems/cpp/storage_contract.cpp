#include <eon_ems/storage.hpp>
#include <iostream>
#include <iomanip>
#include <type_traits>
using namespace eon::ems::storage;
int main() {
  static_assert(std::is_abstract_v<Client>);
  Outcome<Page> failed=Failure{"INVALID_REQUEST"};
  if (!std::holds_alternative<Failure>(failed)) return 1;
  try { Query{101}.fields([](auto,auto){}); return 2; }
  catch(const std::invalid_argument&) {}
  try { Reference<Action::get>{"bad"}.fields([](auto,auto){}); return 3; }
  catch(const std::invalid_argument&) {}
  bool first=true;
  std::cout << '{';
  Query{2}.fields([&](auto key,const auto& value){
    if (!first) std::cout << ',';
    first=false;
    std::cout << std::quoted(key) << ':';
    using T=std::decay_t<decltype(value)>;
    if constexpr(std::is_same_v<T,Text>) {
      if (value) std::cout << std::quoted(*value); else std::cout << "null";
    } else if constexpr(std::is_same_v<T,int>) std::cout << value;
    else std::cout << std::quoted(value);
  });
  std::cout << "}\n";
}
