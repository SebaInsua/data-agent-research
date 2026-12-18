"""Development launcher for the Agent API.

psycopg's async connection pool requires a SelectorEventLoop. On Windows:

- uvicorn >= 0.36 forces ProactorEventLoop explicitly (asyncio_loop_factory
  returns it for win32 when use_subprocess is False), bypassing the asyncio
  event-loop policy, which makes the async research pool time out at startup.
- Driving Server.serve() with our own asyncio.run() (no loop_factory) makes
  the selector policy set below apply.
"""

import asyncio
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import uvicorn

if __name__ == "__main__":
    config = uvicorn.Config("app.main:app", host="127.0.0.1", port=8001)
    server = uvicorn.Server(config)
    asyncio.run(server.serve())
