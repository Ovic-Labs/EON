#include <eon_ers/media.hpp>
#include <iomanip>
#include <iostream>
using namespace eon::ers;
int main(int argc, char **argv) {
  std::array<std::int16_t, 4> samples = {-32768, 0, 16384, 32767};
  try {
    (void)measure_pcm(samples, 1, 1);
    return 1;
  } catch (const InvalidInputError &e) {
    if (e.code != "ERS_001")
      return 2;
  }
  ERSConfig options;
  options.max_input_bytes = 2;
  try {
    (void)measure_pcm(samples, 16000, 2, "test", 0, options);
    return 3;
  } catch (const ResourceError &e) {
    if (e.code != "ERS_004")
      return 4;
  }
  auto r = measure_pcm(samples, 16000, 2, "test", 123);
  auto q = r.quality;
  if (r.sample_count != 2 || r.duration_us != 125 || q.peak != 1 ||
      q.silence_ratio != .25 || q.clipping_ratio != .5)
    return 5;
  if (argc == 5) {
    r = measure_pcm(samples, std::stoi(argv[1]), std::stoi(argv[2]), argv[3],
                    std::stoll(argv[4]));
    q = r.quality;
  }
  std::cout << std::setprecision(17) << "{\"schema_version\":\""
            << r.schema_version << "\",\"status\":\"" << r.status
            << "\",\"source_id\":\"" << r.source_id
            << "\",\"timestamp_us\":" << r.timestamp_us
            << ",\"sample_rate\":" << r.sample_rate
            << ",\"channels\":" << r.channels
            << ",\"sample_count\":" << r.sample_count
            << ",\"duration_us\":" << r.duration_us
            << ",\"quality\":{\"peak\":" << q.peak << ",\"rms\":" << q.rms
            << ",\"silence_ratio\":" << q.silence_ratio
            << ",\"clipping_ratio\":" << q.clipping_ratio << "}}\n";
}
