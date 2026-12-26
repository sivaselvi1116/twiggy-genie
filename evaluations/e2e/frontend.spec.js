const { test, expect } = require("@playwright/test");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const projectRoot = path.resolve(__dirname, "..", "..");
const frontendUrl = pathToFileURL(
    path.join(projectRoot, "frontend", "index.html")
).href;
const apiUrl = "http://127.0.0.1:8012/api";

test("signup through checkout, order actions, and revoked-session handling", async ({
    page
}) => {
    const email = `stage7-${Date.now()}@example.test`;
    const password = "synthetic-browser-test-password";

    await page.addInitScript(api => {
        window.TWIGGY_API_URL = api;
    }, apiUrl);
    await page.goto(frontendUrl);

    await page.getByRole("button", { name: "Create an account" }).click();
    await page.locator("#signup-name").fill("Stage 7 Browser User");
    await page.locator("#signup-email").fill(email);
    await page.locator("#signup-password").fill(password);
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.locator("#login-message")).toContainText(
        "Account created"
    );

    await page.locator("#login-identifier").fill(email);
    await page.locator("#login-password").fill(password);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page.locator("#chat-section")).toBeVisible();

    await page.locator("#profile-panel summary").click();
    await page.locator("#profile-city").fill("Bengaluru");
    await page.locator("#profile-address").fill("10 Synthetic Test Street");
    await page.locator("#profile-diet").selectOption("veg");
    await page.locator("#profile-allergens").fill("");
    await page.locator("#profile-budget").fill("5000");
    await page.getByRole("button", { name: "Save preferences" }).click();
    await expect(page.locator("#profile-message")).toContainText(
        "Preferences saved"
    );

    const token = await page.evaluate(
        () => sessionStorage.getItem("twiggy_token")
    );
    expect(token).toBeTruthy();
    const headers = { Authorization: `Bearer ${token}` };
    const search = await page.request.get(
        `${apiUrl}/restaurants?city=Bengaluru&open_only=true`,
        { headers }
    );
    expect(search.ok()).toBeTruthy();
    const restaurants = (await search.json()).restaurants;
    let selection = null;
    for (const restaurant of restaurants) {
        const response = await page.request.get(
            `${apiUrl}/restaurants/${encodeURIComponent(restaurant.id)}/menu`,
            { headers }
        );
        if (!response.ok()) continue;
        const menu = await response.json();
        const dish = menu.slice(0, 10).find(item =>
            item.veg_type === "veg"
            && (!item.allergens || item.allergens.length === 0)
            && Number(item.price) <= 5000
        );
        if (dish) {
            selection = { restaurant, dish };
            break;
        }
    }
    expect(selection, "a safe open vegetarian menu item should exist").toBeTruthy();

    await page.locator("#search-city").fill("Bengaluru");
    await page.locator("#search-open-only").check();
    await page.getByRole("button", { name: "Search restaurants" }).click();
    const restaurantCard = page.locator(".restaurant-card").filter({
        hasText: selection.restaurant.name
    });
    await expect(restaurantCard).toBeVisible();
    await restaurantCard.getByRole("button", { name: "View menu" }).click();

    const dishCard = page.locator(".dish-card").filter({
        hasText: selection.dish.name
    });
    await expect(dishCard).toBeVisible();
    await dishCard.getByRole("button", { name: "Add to Cart" }).click();
    await expect(page.locator("#cart-box")).toContainText(selection.dish.name);

    await page.getByRole("button", { name: "Preview order" }).click();
    await expect(page.locator("#order-preview")).toContainText(
        "Your Order Summary"
    );
    page.once("dialog", dialog => dialog.accept());
    await page.getByRole("button", {
        name: "✅ Confirm & Place Order"
    }).click();
    await expect(page.locator("#order-preview")).toContainText(
        "Order Placed Successfully"
    );
    await expect(page.locator("#cart-box")).toContainText(
        "Your cart is empty"
    );

    const orderText = await page.locator("#order-preview").innerText();
    const orderId = orderText.match(/Order ID:\s*([0-9a-f-]+)/i)?.[1];
    expect(orderId).toBeTruthy();
    await expect(page.locator("#order-history")).toContainText(orderId);
    await expect(page.locator("#order-history")).toContainText("PLACED");

    const orderEntry = page.locator(".order-entry").filter({
        hasText: orderId
    });
    page.once("dialog", dialog => dialog.accept());
    await orderEntry.getByRole("button", { name: "Cancel Order" }).click();
    await expect(page.locator("#order-history-message")).toContainText(
        "cancelled"
    );
    await expect(orderEntry).toContainText("CANCELLED");

    await page.locator("#track-order-id").fill(orderId);
    await page.getByRole("button", { name: "Track order" }).click();
    await expect(page.locator("#tracked-order")).toContainText(orderId);
    await expect(page.locator("#tracked-order")).toContainText(
        "Status: CANCELLED"
    );

    await page.locator("#user-input").fill("Find dinner");
    await page.getByRole("button", { name: "Send" }).click();
    await expect(
        page.locator("#chat-box .message.bot").last()
    ).toContainText("Genie is not configured");

    const logout = await page.request.post(`${apiUrl}/auth/logout`, {
        headers
    });
    expect(logout.ok()).toBeTruthy();
    await page.getByRole("button", { name: "Refresh cart" }).click();
    await expect(page.locator("#login-section")).toBeVisible();
    await expect(page.locator("#login-message")).toContainText(
        "session has expired"
    );
});
