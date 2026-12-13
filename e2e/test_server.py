"""Run an isolated Uvicorn server until the parent closes its input pipe."""

import asyncio
import sys
from threading import Thread

import uvicorn


async def main() -> None:
    config = uvicorn.Config("backend.main:app", host="127.0.0.1", port=0)
    server = uvicorn.Server(config)
    with config.bind_socket() as socket:
        port = socket.getsockname()[1]
        loop = asyncio.get_running_loop()

        def watch_parent() -> None:
            sys.stdin.buffer.read()
            loop.call_soon_threadsafe(setattr, server, "should_exit", True)

        Thread(target=watch_parent, daemon=True).start()
        task = asyncio.create_task(server.serve(sockets=[socket]))
        while not server.started and not task.done():
            await asyncio.sleep(0.025)
        if server.started:
            print(port, flush=True)
        await task


if __name__ == "__main__":
    asyncio.run(main())
