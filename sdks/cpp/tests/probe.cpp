#include <eon_ers/ers.hpp>
#include <iostream>
using namespace eon::ers;
int main() {
  try {
    ERS sdk;
    const auto &c = sdk.config();
    // All emitted strings are restricted to safe ASCII by resolve().
    std::cout << std::boolalpha << "{\"version\":\"" << version
              << "\",\"schema\":\"" << schema_version << "\",\"config\":{"
              << "\"device\":\"" << c.device << "\""
              << ",\"processing_mode\":\"" << c.processing_mode << "\""
              << ",\"model_id\":\"" << c.model_id << "\""
              << ",\"model_directory\":\"" << c.model_directory << "\""
              << ",\"log_level\":\"" << c.log_level << "\""
              << ",\"thread_count\":" << c.thread_count
              << ",\"memory_limit_mb\":" << c.memory_limit_mb
              << ",\"timeout_ms\":" << c.timeout_ms
              << ",\"max_input_bytes\":" << c.max_input_bytes
              << ",\"retain_inputs\":" << c.retain_inputs
              << ",\"api_enabled\":" << c.api_enabled << "},\"errors\":["
              << "\"" << InvalidInputError("").code << "\""
              << ",\"" << ConfigurationError("").code << "\""
              << ",\"" << InitializationError("").code << "\""
              << ",\"" << ResourceError("").code << "\""
              << ",\"" << ModelUnavailableError("").code << "\""
              << ",\"" << UnsupportedOperationError("").code << "\""
              << ",\"" << RuntimeError("").code << "\""
              << ",\"" << InternalError("").code << "\""
              << "]}\n";
  } catch (const ConfigurationError &e) {
    std::cout << "{\"error\":\"" << e.code << "\"}\n";
  }
}
