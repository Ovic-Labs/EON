# OVIC EON ERS Python 0.6.1

Install with pip install . for lifecycle or pip install ".[media]" for analysis and versioned profiles. Run eon-ers --help and eon-ers doctor. Use ERS.load() for optional local configuration. Pin local models independently and supply experimental=True. Batch jobs run through process_batch and async sessions support async with. No artifacts ship in the package. Redistribution requires owner approval.

Use ERS as a context manager. Install the media extra for analyze_multimodal and create_stream_session. After loading authorized networks, call analyze_image, analyze_audio, analyze_batch or analyze_video. Without a network these calls raise ModelUnavailableError. The legacy recognize method is unsupported.
