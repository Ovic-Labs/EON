#include <eon_ers/json.hpp>
#include <eon_ers/robotics.hpp>
#include <iostream>
#include <thread>
using namespace eon::ers;
int main(int argc, char **argv) {
  Client sdk;
  std::cout << sdk.health_json() << "\n";
  if (argc != 3)
    return 1;
  sdk.load_model(Kind::vision, argv[1], argv[2], true);
  std::array<double, 256> x{};
  std::array<Grid, 2> rows = {Grid{Kind::audio, x, 1, 0},
                              Grid{Kind::vision, x, 1, 1}};
  auto results = sdk.batch(rows);
  if (results[0].error != "ERS_005" || !results[1].value)
    return 2;
  auto stream = sdk.create_stream_session();
  stream.submit(*results[1].value);
  if (!stream.next())
    return 3;
  std::stop_source stop;
  stop.request_stop();
  try {
    sdk.batch(rows, stop.get_token());
    return 4;
  } catch (const ResourceError &) {
  }
  if (!sdk.inference_ready(Kind::video) || sdk.inference_ready(Kind::audio))
    return 8;
  multimodal::Options limits;
  limits.capacity = 1;
  auto queue = sdk.create_stream_session(limits);
  auto event = *results[1].value;
  queue.submit(event);
  try {
    queue.submit(event);
    return 9;
  } catch (const ResourceError &) {
  }
  if (queue.queue_depth() != 1 || !queue.next())
    return 10;
  std::atomic<bool> done = false;
  std::thread producer([&] {
    for (int i = 2; i <= 501;) {
      event.result.timestamp_us = i;
      try {
        queue.submit(event);
        ++i;
      } catch (const ResourceError &) {
        std::this_thread::yield();
      }
    }
    done = true;
  });
  int received = 0;
  while (!done || queue.queue_depth()) {
    if (queue.next())
      ++received;
    else
      std::this_thread::yield();
  }
  producer.join();
  if (received != 500)
    return 11;
  sdk.unload_model(Kind::vision);
  if (!sdk.loaded_models().empty())
    return 5;
  robotics::Adapter adapter;
  adapter.submit(*results[1].value);
  auto reading = adapter.poll();
  if (!reading || reading->capture_us != 1 ||
      reading->estimate.modalities[0].evidence.empty())
    return 6;
  std::cout << to_json(reading->estimate) << "\n";
  adapter.cancel();
  if (adapter.active())
    return 7;
  sdk.close();
  return 0;
}
