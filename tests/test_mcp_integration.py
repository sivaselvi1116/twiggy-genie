import asyncio
import json
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.server.fastmcp import FastMCP

import backend.auth as auth
import backend.main as backend
import mcp_server.server as mcp_server
from backend.cart import carts
from backend.orders import confirmations, dishes, restaurant_lookup


@asynccontextmanager
async def running_server(application):
    config = uvicorn.Config(
        application,
        host="127.0.0.1",
        port=0,
        log_level="critical"
    )
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())

    try:
        for _ in range(500):
            if server.started and server.servers:
                port = server.servers[0].sockets[0].getsockname()[1]
                yield f"http://127.0.0.1:{port}"
                return
            if task.done():
                task.result()
                raise RuntimeError("Test HTTP server stopped during startup")
            await asyncio.sleep(0.01)
        raise TimeoutError("Test HTTP server did not start")
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, timeout=10)


def create_user(email, budget):
    with auth.get_db() as connection:
        cursor = connection.execute(
            """
            INSERT INTO users
                (name, email, password_hash, budget, city, diet)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                email,
                email,
                auth.hash_password("mcp-test-password"),
                budget,
                "Bengaluru",
                "veg"
            )
        )
    return cursor.lastrowid


def decode_tool_result(result):
    assert not result.isError, result.content
    assert result.content
    return json.loads(result.content[0].text)


def new_mcp_app():
    test_mcp = FastMCP(
        "Twiggy Genie isolated search test",
        host="127.0.0.1",
        port=0,
        streamable_http_path="/mcp",
        transport_security=mcp_server.transport_security
    )
    for name in (
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "update_cart_quantity",
        "remove_from_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order"
    ):
        test_mcp.tool()(getattr(mcp_server, name))
    return mcp_server.BearerAuthMiddleware(test_mcp.streamable_http_app())


async def assert_mcp_request_rejected(url, headers):
    request_headers = {
        "Content-Type": "application/json",
        **headers
    }
    async with httpx.AsyncClient() as client:
        response = await client.post(
            url,
            headers=request_headers,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {
                        "name": "twiggy-stage4-test",
                        "version": "1.0"
                    }
                }
            }
        )
    assert response.status_code == 401


async def exercise_mcp_tools(
    api_url,
    mcp_url,
    monkeypatch,
    tokens,
    dish,
    owner_id
):
    monkeypatch.setattr(
        mcp_server,
        "BACKEND_API_URL",
        f"{api_url}/api"
    )
    owner_token, other_token, expired_token, revoked_token = tokens
    dish_city = restaurant_lookup[dish["restaurant_id"]]["city"]

    await assert_mcp_request_rejected(mcp_url, {})
    await assert_mcp_request_rejected(
        mcp_url,
        {"Authorization": f"Bearer {expired_token}"}
    )

    async with httpx.AsyncClient() as client:
        logout = await client.post(
            f"{api_url}/api/auth/logout",
            headers={"Authorization": f"Bearer {revoked_token}"}
        )
    assert logout.status_code == 200
    await assert_mcp_request_rejected(
        mcp_url,
        {"Authorization": f"Bearer {revoked_token}"}
    )

    headers = {"Authorization": f"Bearer {owner_token}"}
    async with httpx.AsyncClient(headers=headers) as http_client:
        async with streamable_http_client(
            mcp_url,
            http_client=http_client
        ) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                listed_tools = await session.list_tools()
                tool_map = {tool.name: tool for tool in listed_tools.tools}

                expected_tools = {
                    "search_restaurants",
                    "get_menu",
                    "add_to_cart",
                    "update_cart_quantity",
                    "remove_from_cart",
                    "view_cart",
                    "preview_order",
                    "place_order",
                    "track_order",
                    "cancel_order"
                }
                assert set(tool_map) == expected_tools
                assert "veg_only" in tool_map[
                    "search_restaurants"
                ].inputSchema["properties"]
                for tool in listed_tools.tools:
                    assert "access_token" not in tool.inputSchema.get(
                        "properties", {}
                    )
                    assert "context" not in tool.inputSchema.get(
                        "properties", {}
                    )

                search = decode_tool_result(await session.call_tool(
                    "search_restaurants",
                    arguments={"city": dish_city, "cuisine": ""}
                ))
                assert search["count"] > 0
                assert all(
                    "description" not in restaurant
                    for restaurant in search["restaurants"]
                )

                vegetarian_search = decode_tool_result(
                    await session.call_tool(
                        "search_restaurants",
                        arguments={
                            "city": dish_city,
                            "cuisine": "",
                            "veg_only": True
                        }
                    )
                )
                vegetarian_restaurant_ids = {
                    item["restaurant_id"]
                    for item in dishes
                    if item.get("veg_type", "").lower() == "veg"
                }
                assert vegetarian_search["count"] > 0
                assert all(
                    restaurant["city"].casefold() == dish_city.casefold()
                    for restaurant in vegetarian_search["restaurants"]
                )
                assert all(
                    restaurant["id"] in vegetarian_restaurant_ids
                    for restaurant in vegetarian_search["restaurants"]
                )

                menu = decode_tool_result(await session.call_tool(
                    "get_menu",
                    arguments={"restaurant_id": dish["restaurant_id"]}
                ))
                assert dish["id"] in {item["id"] for item in menu["menu"]}

                added = decode_tool_result(await session.call_tool(
                    "add_to_cart",
                    arguments={"dish_id": dish["id"], "quantity": 1}
                ))
                assert added["cart"] == {dish["id"]: 1}

                updated = decode_tool_result(await session.call_tool(
                    "update_cart_quantity",
                    arguments={"dish_id": dish["id"], "quantity": 2}
                ))
                assert updated["cart"] == {dish["id"]: 2}

                removed = decode_tool_result(await session.call_tool(
                    "remove_from_cart",
                    arguments={"dish_id": dish["id"]}
                ))
                assert removed["cart"] == {}

                added = decode_tool_result(await session.call_tool(
                    "add_to_cart",
                    arguments={"dish_id": dish["id"], "quantity": 1}
                ))
                assert added["cart"] == {dish["id"]: 1}

                cart = decode_tool_result(await session.call_tool(
                    "view_cart",
                    arguments={}
                ))
                assert cart["cart"] == {dish["id"]: 1}

                preview = decode_tool_result(await session.call_tool(
                    "preview_order",
                    arguments={}
                ))
                assert preview["total"] == dish["price"]

                placed = decode_tool_result(await session.call_tool(
                    "place_order",
                    arguments={
                        "confirmation_id": preview["confirmation_id"],
                        "confirm_high_value": False
                    }
                ))
                assert placed["status"] == "PLACED"

                tracked = decode_tool_result(await session.call_tool(
                    "track_order",
                    arguments={"order_id": placed["order_id"]}
                ))
                assert tracked["order_id"] == placed["order_id"]
                assert tracked["status"] == "PLACED"

                cancelled = decode_tool_result(await session.call_tool(
                    "cancel_order",
                    arguments={"order_id": placed["order_id"]}
                ))
                assert cancelled["order"]["status"] == "CANCELLED"

    other_headers = {"Authorization": f"Bearer {other_token}"}
    async with httpx.AsyncClient(headers=other_headers) as http_client:
        async with streamable_http_client(
            mcp_url,
            http_client=http_client
        ) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                other_cart = decode_tool_result(await session.call_tool(
                    "view_cart",
                    arguments={}
                ))
                assert other_cart["cart"] == {}

                foreign_track = decode_tool_result(await session.call_tool(
                    "track_order",
                    arguments={"order_id": placed["order_id"]}
                ))
                assert foreign_track["error"]["status_code"] == 404

                foreign_cancel = decode_tool_result(await session.call_tool(
                    "cancel_order",
                    arguments={"order_id": placed["order_id"]}
                ))
                assert foreign_cancel["error"]["status_code"] == 404

    with auth.get_db() as connection:
        saved_order = connection.execute(
            "SELECT status, user_id FROM orders WHERE order_id = ?",
            (placed["order_id"],)
        ).fetchone()
    assert saved_order["status"] == "CANCELLED"
    assert saved_order["user_id"] == owner_id


def test_all_mcp_tools_use_real_client_and_isolated_backend(
    tmp_path, monkeypatch
):
    database = tmp_path / "isolated-mcp.sqlite3"
    production_database = Path(auth.__file__).parent / "twiggy.db"
    assert database.resolve() != production_database.resolve()
    monkeypatch.setattr(auth, "DB_PATH", database)
    auth.initialize_database()
    carts.clear()
    confirmations.clear()

    dish = next(
        item for item in dishes
        if item["veg_type"] == "veg"
        and not item.get("allergens")
        and item["price"] <= 500
        and restaurant_lookup[item["restaurant_id"]].get("is_open") is True
    )
    owner_id = create_user("mcp-owner@example.test", dish["price"])
    other_id = create_user("mcp-other@example.test", dish["price"])
    expired_id = create_user("mcp-expired@example.test", 500)
    revoked_id = create_user("mcp-revoked@example.test", 500)
    owner_token = auth.create_token(owner_id)
    other_token = auth.create_token(other_id)
    expired_token = auth.create_token(expired_id)
    revoked_token = auth.create_token(revoked_id)

    with auth.get_db() as connection:
        connection.execute(
            "UPDATE tokens SET expires_at = ? WHERE token_hash = ?",
            (
                (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(),
                auth.hash_token(expired_token)
            )
        )
    try:
        async def run_services():
            async with running_server(backend.app) as api_url:
                async with running_server(new_mcp_app()) as mcp_base_url:
                    mcp_url = f"{mcp_base_url}/mcp"
                    await exercise_mcp_tools(
                        api_url,
                        mcp_url,
                        monkeypatch,
                        (
                            owner_token,
                            other_token,
                            expired_token,
                            revoked_token
                        ),
                        dish,
                        owner_id
                    )

        asyncio.run(run_services())
    finally:
        carts.clear()
        confirmations.clear()

    assert database.exists()


def test_mcp_vegetarian_search_filters_chennai_in_isolated_database(
    tmp_path,
    monkeypatch
):
    database = tmp_path / "isolated-chennai-vegetarian.sqlite3"
    production_database = Path(auth.__file__).parent / "twiggy.db"
    assert database.resolve() != production_database.resolve()
    monkeypatch.setattr(auth, "DB_PATH", database)
    auth.initialize_database()
    carts.clear()
    confirmations.clear()

    user_id = create_user("mcp-chennai-vegetarian@example.test", 1000)
    token = auth.create_token(user_id)
    vegetarian_restaurant_ids = {
        dish["restaurant_id"]
        for dish in dishes
        if dish.get("veg_type", "").lower() == "veg"
    }

    async def search():
        async with running_server(backend.app) as api_url:
            monkeypatch.setattr(
                mcp_server,
                "BACKEND_API_URL",
                f"{api_url}/api"
            )
            async with running_server(new_mcp_app()) as mcp_base_url:
                headers = {"Authorization": f"Bearer {token}"}
                async with httpx.AsyncClient(headers=headers) as http_client:
                    async with streamable_http_client(
                        f"{mcp_base_url}/mcp",
                        http_client=http_client
                    ) as (read_stream, write_stream, _):
                        async with ClientSession(
                            read_stream,
                            write_stream
                        ) as session:
                            await session.initialize()
                            tools = await session.list_tools()
                            search_tool = next(
                                tool for tool in tools.tools
                                if tool.name == "search_restaurants"
                            )
                            assert "veg_only" in search_tool.inputSchema[
                                "properties"
                            ]
                            return decode_tool_result(
                                await session.call_tool(
                                    "search_restaurants",
                                    arguments={
                                        "city": "Chennai",
                                        "cuisine": "",
                                        "veg_only": True
                                    }
                                )
                            )

    try:
        results = asyncio.run(search())
    finally:
        carts.clear()
        confirmations.clear()

    assert results["count"] > 0
    assert all(
        restaurant["city"].casefold() == "chennai"
        for restaurant in results["restaurants"]
    )
    assert all(
        restaurant["id"] in vegetarian_restaurant_ids
        for restaurant in results["restaurants"]
    )
    with auth.get_db() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM orders"
        ).fetchone()[0] == 0


def test_mcp_nonvegetarian_and_general_search_keep_mixed_menus(
    tmp_path,
    monkeypatch
):
    database = tmp_path / "isolated-bengaluru-dietary.sqlite3"
    production_database = Path(auth.__file__).parent / "twiggy.db"
    assert database.resolve() != production_database.resolve()
    monkeypatch.setattr(auth, "DB_PATH", database)
    auth.initialize_database()
    carts.clear()
    confirmations.clear()

    user_id = create_user("mcp-bengaluru-dietary@example.test", 1000)
    token = auth.create_token(user_id)

    async def search():
        async with running_server(backend.app) as api_url:
            monkeypatch.setattr(
                mcp_server,
                "BACKEND_API_URL",
                f"{api_url}/api"
            )
            async with running_server(new_mcp_app()) as mcp_base_url:
                headers = {"Authorization": f"Bearer {token}"}
                async with httpx.AsyncClient(headers=headers) as http_client:
                    async with streamable_http_client(
                        f"{mcp_base_url}/mcp",
                        http_client=http_client
                    ) as (read_stream, write_stream, _):
                        async with ClientSession(
                            read_stream,
                            write_stream
                        ) as session:
                            await session.initialize()
                            nonvegetarian_search = decode_tool_result(
                                await session.call_tool(
                                    "search_restaurants",
                                    arguments={
                                        "city": "Bengaluru",
                                        "cuisine": "",
                                        "veg_only": False
                                    }
                                )
                            )
                            general_search = decode_tool_result(
                                await session.call_tool(
                                    "search_restaurants",
                                    arguments={
                                        "city": "Bengaluru",
                                        "cuisine": ""
                                    }
                                )
                            )
                            visible_types = set()
                            for restaurant in general_search["restaurants"]:
                                if restaurant.get("is_open") is not True:
                                    continue
                                menu = decode_tool_result(
                                    await session.call_tool(
                                        "get_menu",
                                        arguments={
                                            "restaurant_id": restaurant["id"]
                                        }
                                    )
                                )
                                visible_types.update(
                                    dish.get("veg_type", "").lower()
                                    for dish in menu["menu"]
                                )
                            return (
                                nonvegetarian_search,
                                general_search,
                                visible_types
                            )

    try:
        (
            nonvegetarian_search,
            general_search,
            visible_types
        ) = asyncio.run(search())
    finally:
        carts.clear()
        confirmations.clear()

    for result in (nonvegetarian_search, general_search):
        assert result["count"] > 0
        assert all(
            restaurant["city"].casefold() == "bengaluru"
            for restaurant in result["restaurants"]
        )
    assert {
        restaurant["id"] for restaurant in nonvegetarian_search["restaurants"]
    } == {
        restaurant["id"] for restaurant in general_search["restaurants"]
    }
    assert {"veg", "nonveg"}.issubset(visible_types)
    with auth.get_db() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM orders"
        ).fetchone()[0] == 0
