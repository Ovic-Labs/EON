// Isolated wire test. No native inference and no production memory.
#include <eon_ems/ems.hpp>
#include <iomanip>
#include <iostream>
#include <type_traits>
using namespace eon::ems;

template<class T> void emit(const T &v) {
  if constexpr (std::is_same_v<T,std::string>) std::cout << std::quoted(v);
  else if constexpr (std::is_enum_v<T>) std::cout << std::quoted(wire_name(v));
  else if constexpr (std::is_arithmetic_v<T>) std::cout << std::boolalpha << v;
  else if constexpr (requires { v.has_value(); }) {
    if (v) emit(*v); else std::cout << "null";
  } else if constexpr (requires { v.begin(); }) {
    constexpr bool object=requires {typename T::mapped_type;};
    std::cout << (object ? '{' : '[');
    bool first=true;
    for(const auto& item:v){
      if (!first) std::cout << ',';
      first=false;
      if constexpr(object){ emit(item.first); std::cout << ':'; emit(item.second); }
      else emit(item);
    }
    std::cout << (object ? '}' : ']');
  } else {
    std::cout << '{';
    bool first=true;
    v.fields([&](const char* key,const auto &field){
      if(!first) std::cout << ',';
      first=false;
      std::cout << std::quoted(key) << ':';
      emit(field);
    });
    std::cout << '}';
  }
}
int main(){
  static_assert(std::is_abstract_v<ERSAdapter> && std::is_abstract_v<Engine>);
  static_assert(std::is_same_v<decltype(Event::observations),std::vector<Observation>>);
  Health health;
  Config config;
  config.ers_enabled=true;
  config.log_level=Level::WARNING;
  config.duplicate_capacity=1024;
  config.limit_bytes=4194304;
  if(health.storage || health.deletion || health.version!="0.1.0" || config.raw_media) return 1;
  Observation obs;
  obs.modality=Modality::audio;
  obs.status=obs.channel_status="MODEL_UNAVAILABLE";
  obs.disposition=Disposition::MODEL_UNAVAILABLE;
  Result r;
  r.outcome=Outcome::REJECTED;
  r.transitions={State::RECEIVED,State::VALIDATING,State::REJECTED};
  r.error=Error{};
  r.error->code=Code::EMS_MODEL_UNAVAILABLE;
  r.error->message="Model unavailable.";
  if (r.candidate || obs.category || !obs.scores.empty()) return 2;
  std::cout << R"({"Config":)"; emit(config);
  std::cout << R"(,"Health":)"; emit(health);
  std::cout << R"(,"Observation":)"; emit(obs);
  std::cout << R"(,"Result":)"; emit(r);
  std::cout << "}\n";
}
