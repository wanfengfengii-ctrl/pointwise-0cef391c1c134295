import argparse
from contextlib import ExitStack
from pathlib import Path

from display.http_screen import LOOPBACK, ScreenClient, running_server, serve_screen
from display.screen_store import ScreenStore
from sessions.console_store import ConsoleStore
from sessions.http_api import ConsoleHandler, serve_console


class PairedConsoleHandler(ConsoleHandler):
    def do_GET(self):
        if self.path == '/ready':
            self.send_json(200, {'status': 'ready'})
            return
        super().do_GET()


def main():
    parser = argparse.ArgumentParser(description='Start the paired reading services on loopback')
    parser.add_argument('--host', choices=(LOOPBACK,), default=LOOPBACK)
    parser.add_argument('--port', type=int, default=8090)
    parser.add_argument('--data-dir', type=Path, default=Path('.reading-runtime'))
    args = parser.parse_args()
    args.data_dir.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        screen = serve_screen(ScreenStore(args.data_dir / 'screen.sqlite3'))
        screen_port = stack.enter_context(running_server(screen))
        console_store = ConsoleStore(args.data_dir / 'console.sqlite3')
        console = stack.enter_context(serve_console(console_store, ScreenClient(screen_port), args.port))
        console.RequestHandlerClass = PairedConsoleHandler
        console.serve_forever()


if __name__ == '__main__':
    main()
