def test_run() -> None:
    """Test run backend app"""
    import threading
    import time
    import logging

    def force_shutdown() -> None:
        logging.info('Force shutdown after 10 seconds...')
        time.sleep(10)
        UV_APP.shutdown()

    # Use a thread to start automatic shutdown
    shutdown_thread = threading.Thread(target=force_shutdown, daemon=True)
    shutdown_thread.start()

    logging.info('Test run...')

    try:
        UV_APP.run()
    finally:
        # Ensure the thread is correctly cleaned up
        if shutdown_thread.is_alive():
            shutdown_thread.join(timeout=1)


if __name__ == '__main__':
    import sys
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument('--mode', type=str, default='normal')
    args = parser.parse_args()

    sys.path.append('.')

    from uvapi import UV_APP

    UV_APP.load_apis()
    if args.mode == 'test_run':
        test_run()
    else:
        UV_APP.run()
