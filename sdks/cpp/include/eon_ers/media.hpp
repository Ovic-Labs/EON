#pragma once
#include "ers.hpp"
#include <cmath>
#include <cstdint>
#include <span>

namespace eon::ers {
struct PCMQuality {
  double peak, rms, clipping_ratio, silence_ratio;
};
struct PCMReport {
  std::string_view schema_version, status;
  std::string source_id;
  std::int64_t timestamp_us;
  int sample_rate, channels;
  std::int64_t sample_count, duration_us;
  PCMQuality quality;
};
// Borrow interleaved signed samples for this call. No allocation proportional
// to input.
inline PCMReport measure_pcm(std::span<const std::int16_t> samples,
                             int sample_rate, int channels,
                             std::string_view source_id = "audio",
                             std::int64_t timestamp_us = 0,
                             const ERSConfig &options = {}) {
  const auto limits = resolve(options);
  if (samples.size() > static_cast<std::size_t>(limits.max_input_bytes) / 2)
    throw ResourceError("Reduce encoded input size");
  if (samples.empty() || channels < 1 || channels > 8 || sample_rate < 8000 ||
      sample_rate > 192000 || samples.size() % channels != 0 ||
      timestamp_us < 0 || timestamp_us > 9007199254740991LL ||
      source_id.empty() || source_id.size() > 128 ||
      !detail::valid_name(std::string(source_id), false))
    throw InvalidInputError("Check PCM metadata");
  const auto count = static_cast<std::int64_t>(samples.size() / channels);
  if (count > 600LL * sample_rate)
    throw InvalidInputError("Reduce PCM duration");
  double peak = 0, energy = 0, clipped = 0, silent = 0;
  for (auto value : samples) {
    double a = std::abs(static_cast<double>(value)) / 32768;
    peak = std::max(a, peak);
    energy += a * a;
    clipped += a >= 32767.0 / 32768;
    silent += a < .001;
  }
  const auto n = static_cast<double>(samples.size());
  return {schema_version,
          "processed",
          std::string(source_id),
          timestamp_us,
          sample_rate,
          channels,
          count,
          count * 1000000 / sample_rate,
          {peak, std::sqrt(energy / n), clipped / n, silent / n}};
}
} // namespace eon::ers
