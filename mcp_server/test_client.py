

import asyncio
import json
import os
from getpass import getpass

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


MCP_URL = os.environ.get(
    "TWIGGY_MCP_URL",
    "http://127.0.0.1:8001/mcp"
)


async def main():

    token = getpass("Enter your access token: ")

    headers = {
        "Authorization": f"Bearer {token}"
    }

    async with httpx.AsyncClient(headers=headers) as http_client:
        async with streamable_http_client(
            MCP_URL,
            http_client=http_client
        ) as (read_stream, write_stream, get_session_id):
            async with ClientSession(
                read_stream, write_stream
            ) as session:
                await session.initialize()

                print("\nMCP connection successful!")

                result = await session.call_tool(
                    "search_restaurants",
                    arguments={
                        "city": "Chennai",
                        "cuisine": ""
                    }
                )

                print("\nRestaurant Search Result:")

                if result.isError:
                    print("Search failed:", result)
                    return

                response_data = json.loads(
                    result.content[0].text
                )

                print(json.dumps(
                    response_data,
                    indent=4
                ))

                descriptions_found = any(
                    "description" in restaurant
                    for restaurant in response_data["restaurants"]
                )

                print("\nPrompt Injection Protection:")

                if descriptions_found:
                    print("FAILED: Restaurant descriptions found.")
                else:
                    print("PASSED: Restaurant descriptions excluded.")

                tools = await session.list_tools()

                print("\nAvailable MCP Tools:")

                for tool in tools.tools:
                    print("-", tool.name)

                print("\nTotal MCP Tools:", len(tools.tools))

                token_arguments = [
                    tool.name
                    for tool in tools.tools
                    if "access_token" in tool.inputSchema.get(
                        "properties", {}
                    )
                ]
                if token_arguments:
                    print(
                        "FAILED: bearer token exposed in tool schemas:",
                        ", ".join(token_arguments)
                    )
                else:
                    print(
                        "PASSED: bearer token is supplied only by HTTP header."
                    )


if __name__ == "__main__":
    asyncio.run(main())
