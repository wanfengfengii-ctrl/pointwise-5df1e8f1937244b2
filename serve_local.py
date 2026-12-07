import argparse

from session.http import LiveRequestHandler, make_server


class RuntimeHandler(LiveRequestHandler):
    def do_GET(self):
        if self.path == "/readyz":
            self._send_result(200, {"status": "ready"})
        else:
            self._send_result(404, {"error": "unknown_route"})


def main():
    parser = argparse.ArgumentParser(description="青禾社区议事直播 HTTP 服务")
    parser.add_argument("--host", required=True, choices=("127.0.0.1",))
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--control-db", default="control.sqlite3")
    parser.add_argument("--air-db", default="air.sqlite3")
    args = parser.parse_args()
    with make_server(args.control_db, args.air_db, port=args.port) as server:
        server.RequestHandlerClass = RuntimeHandler
        server.serve_forever()


if __name__ == "__main__":
    main()
